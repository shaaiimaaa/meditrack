# Conteneur et déploiement Kubernetes (M2)

## 1. Objectif

Cette partie couvre la conteneurisation de l'application et son déploiement sur un
cluster Kubernetes local. Elle répond aux exigences suivantes :

- image construite en plusieurs étapes, à partir d'une base minimale et versionnée ;
- exécution sans privilèges (utilisateur non-root, système de fichiers en lecture seule) ;
- manifests pour l'application, la base de données et les Services ;
- `ServiceAccount` dédié et RBAC minimal, aucun secret en clair dans les YAML ;
- `NetworkPolicies` en refus par défaut, puis ouverture des seuls flux nécessaires ;
- Kyverno en mode `Enforce` pour refuser les pods non durcis ;
- preuve qu'un pod non conforme est rejeté par Kyverno.

La faille étudiée dans cette partie est une **mauvaise configuration** : un conteneur
qui s'exécute en root (ou avec des privilèges excessifs, sans limites de ressources,
ou avec le tag `latest`). La démarche suivie est : la reproduire, montrer qu'elle est
refusée par la politique, puis déployer la version corrigée.

## 2. Image conteneur

### 2.1 Dockerfile multi-étapes

Le `Dockerfile` est à la racine du dépôt, car c'est le chemin attendu par le job
`image-trivy` du pipeline. Il comporte deux étapes :

| Étape | Rôle | Contenu |
|---|---|---|
| `builder` | installer les dépendances | `python:3.12-slim`, virtualenv `/opt/venv`, `pip install` |
| `runtime` | exécuter l'application | `python:3.12-slim`, venv copié, code applicatif, utilisateur 10001 |

Choix justifiés :

- **Base minimale et versionnée** : `python:3.12-slim`, jamais `latest`. L'image
  finale ne contient ni compilateur, ni cache pip, ni outils de build.
- **Utilisateur non-root** : création d'un groupe et d'un utilisateur fixes
  (`uid=10001`, `gid=10001`), sans répertoire personnel et sans shell de connexion,
  puis `USER 10001`. L'identifiant fixe permet de le retrouver tel quel dans le
  `securityContext` Kubernetes.
- **Mises à jour de sécurité** : la couche runtime applique `apt-get upgrade` au
  moment du build, puis supprime les listes de paquets. Cela corrige les CVE
  corrigeables de la base Debian (le scan Trivy de l'image est propre en
  HIGH/CRITICAL avec `--ignore-unfixed`).
- **`HEALTHCHECK`** : l'image vérifie elle-même `/health` (utilisé aussi par les
  sondes Kubernetes).
- **Pas d'écriture sur le disque** : `PYTHONDONTWRITEBYTECODE=1` et
  `PYTHONUNBUFFERED=1`, ce qui permet d'activer
  `readOnlyRootFilesystem: true` dans le cluster (seul `/tmp` est monté en
  `emptyDir`).

### 2.2 `.dockerignore`

Le fichier exclut au minimum `.git`, `.env`, `node_modules`, `__pycache__`,
`*.md`, les tests, ainsi que les manifests, la documentation et les preuves. Le
contexte de build reste donc petit et aucun secret local ne peut être copié dans
l'image par erreur.

### 2.3 Construction et vérifications

```powershell
docker build -t monapp:0.1.0 .
docker run --rm monapp:0.1.0 id
docker run --rm -d -p 8000:8000 monapp:0.1.0
```

Résultats obtenus :

```text
uid=10001(appuser) gid=10001(appgroup) groups=10001(appgroup)
{"status":"ok"}
```

L'utilisateur n'est donc pas `uid=0` et l'application répond sur `/health`.

### 2.4 Analyse Trivy

```powershell
trivy image monapp:0.1.0
trivy config .
```

- `trivy config .` : 0 erreur HIGH/CRITICAL. Le contrôle `DS-0026` (absence de
  `HEALTHCHECK`) remonté lors du premier essai a été corrigé. Le scan complet
  signale seulement 2 LOW sur PostgreSQL (`runAsUser`/`runAsGroup` à 999, imposés
  par l'image officielle, donc inférieurs au seuil de 10000 de la règle KSV-0020/21).
- `trivy image` : le scan complet de la base Debian remonte des CVE (dont des HIGH
  sans correctif disponible) ; avec la politique du pipeline
  (`--severity HIGH,CRITICAL --ignore-unfixed`), le résultat est **0
  vulnérabilité** et le job passe. Les dépendances Python (FastAPI, Starlette,
  Uvicorn) ont été mises à jour vers des versions corrigées.

## 3. Cluster local

Le cluster est lancé avec minikube et le CNI Calico :

```powershell
minikube start --driver=docker --cni=calico --cpus=4 --memory=7g
kubectl get nodes
kubectl get pods -A
```

Calico est indispensable : sans lui, les `NetworkPolicies` sont acceptées par l'API
mais **jamais appliquées**, sans aucune erreur visible.

Versions utilisées : minikube 1.39.0, Kubernetes 1.37.0, Docker 29.10.2,
Calico (pods `calico-node-*` et `calico-kube-controllers-*` en `Running`).

## 4. Manifests Kubernetes

Les manifests sont dans `k8s/` :

| Fichier | Objet |
|---|---|
| `namespace.yaml` | namespaces `app` et `staging` (M3) |
| `serviceaccount.yaml` | `monapp-sa`, token non monté |
| `app-deployment.yaml` | Deployment `monapp` (1 réplica) |
| `app-service.yaml` | Service `monapp` (ClusterIP, port 8000) |
| `postgres-pvc.yaml` | PVC 1 Gi pour PostgreSQL |
| `postgres-statefulset.yaml` | StatefulSet PostgreSQL 16.4 |
| `postgres-service.yaml` | Service `postgres` (ClusterIP, port 5432) |
| `networkpolicy-*.yaml` | 5 NetworkPolicies (voir section 6) |
| `../kyverno/*.yaml` | 4 politiques Kyverno `ValidatingPolicy` |
| `../tests/kyverno/bad-pods.yaml.tpl` | pods volontairement non conformes |

### 4.1 Application

Le Deployment utilise l'image `monapp:0.1.0` chargée dans le cluster
(`minikube image load`), avec `imagePullPolicy: IfNotPresent`. Les variables
d'environnement non sensibles sont en clair (`APP_ENV`, hôte et nom de la base).
Le mot de passe de la base et la clé JWT proviennent d'un Secret Kubernetes
(`monapp-secrets`), créé à l'exécution et **jamais versionné**.

### 4.2 Base de données

PostgreSQL tourne en StatefulSet avec un PVC de 1 Gi. Le mot de passe est lui aussi
lu depuis le Secret. Le conteneur utilise l'utilisateur `999` de l'image officielle,
un système de fichiers en lecture seule, et des volumes `emptyDir` pour
`/var/run/postgresql` et `/tmp`.

## 5. Durcissement des pods et RBAC

### 5.1 `securityContext`

Le pod applicatif et le conteneur appliquent :

```yaml
runAsNonRoot: true
runAsUser: 10001
runAsGroup: 10001
fsGroup: 10001
seccompProfile:
  type: RuntimeDefault
readOnlyRootFilesystem: true
allowPrivilegeEscalation: false
privileged: false
capabilities:
  drop: ["ALL"]
```

Des requests/limits CPU et mémoire sont définis pour tous les conteneurs, ainsi
que des sondes `readiness`/`liveness` sur `/health` (et `pg_isready` pour
PostgreSQL). Un volume `emptyDir` limité à 64 Mi est monté sur `/tmp` pour les
écritures temporaires.

### 5.2 ServiceAccount et RBAC minimal

Le pod utilise `monapp-sa`, avec `automountServiceAccountToken: false`. Aucun
`Role` ni `RoleBinding` ne lui est accordé : le compte n'a donc **aucun droit sur
les ressources de l'API Kubernetes** (secrets, configmaps, pods, etc.). Les seules
entrées visibles dans `auth can-i --list` sont les autorisations de découverte
accordées par défaut à tout utilisateur authentifié (`/api`, `/version`, etc.).
C'est le RBAC minimal possible ; il n'y a pas de jeton d'API monté dans le
conteneur.

Vérification :

```powershell
kubectl auth can-i --list --as=system:serviceaccount:app:monapp-sa -n app
kubectl exec -n app deploy/monapp -- ls /var/run/secrets/kubernetes.io/serviceaccount
```

Le compte ne peut lister aucune ressource métier, et le répertoire du jeton
n'existe pas dans le conteneur (`No such file or directory`).

### 5.3 Secrets

Les valeurs ne figurent dans aucun fichier du dépôt. Le Secret est créé au
déploiement :

```powershell
kubectl create secret generic monapp-secrets -n app `
  --from-literal=database-password=<mot-de-passe> `
  --from-literal=jwt-secret=<cle-jwt>
```

La gestion et la rotation de ces secrets relèvent de M3 ; la partie M2 garantit
seulement qu'ils sont consommés via `secretKeyRef` et jamais écrits en clair.

## 6. NetworkPolicies

Cinq politiques sont appliquées dans le namespace `app` :

1. `default-deny-all` : refus de tout trafic entrant et sortant pour tous les pods.
2. `allow-ingress-to-app` : autorise l'entrée vers `app=monapp` sur le port 8000.
3. `allow-app-to-db` : autorise la sortie de `app=monapp` vers `app=postgres` sur 5432.
4. `allow-db-from-app` : autorise l'entrée vers `app=postgres` depuis `app=monapp` sur 5432.
5. `allow-dns-egress` : autorise tous les pods à joindre kube-dns (UDP/TCP 53).

Les règles 3 et 4 sont volontairement symétriques : avec un refus par défaut, il
faut autoriser le flux des deux côtés (départ et arrivée).

Vérifications effectuées :

| Test | Résultat |
|---|---|
| `GET http://monapp.app.svc.cluster.local:8000/health` depuis un pod hors namespace | `{"status":"ok"}` |
| Connexion à `postgres.app.svc.cluster.local:5432` depuis un pod hors namespace | bloquée (timeout) |
| Depuis le pod `monapp` : résolution DNS de `postgres` | OK (`10.104.177.8`) |
| Depuis le pod `monapp` : connexion TCP à `postgres:5432` | OK |
| Depuis le pod `monapp` : connexion à `1.1.1.1:443` | bloquée (timeout) |

L'application reste donc joignable, la base n'est accessible qu'à l'application,
et la sortie Internet est bloquée.

## 7. Kyverno en mode Enforce

Kyverno est installé avec Helm (chart `kyverno/kyverno` 3.10.0, Kyverno 1.20.0,
1 réplica pour le contrôleur d'admission) dans le namespace `kyverno`.

Kyverno 1.20 n'applique plus l'ancienne API `kyverno.io/v1` (`ClusterPolicy`) :
les politiques sont donc écrites avec l'API `policies.kyverno.io/v1`
(`ValidatingPolicy`, expressions CEL). Chaque politique déclare
`validationActions: [Deny]` et `failurePolicy: Fail`, ce qui correspond au mode
`Enforce` : la requête est refusée, pas seulement signalée. Elles s'appliquent
aux Pods (`CREATE` et `UPDATE`) dans tous les namespaces, sauf les namespaces
système (`kube-system`, `kube-public`, `kube-node-lease`, `kyverno`).

| Politique (`ValidatingPolicy`) | Règle |
|---|---|
| `disallow-root-user` | `runAsNonRoot: true` obligatoire au niveau pod et conteneur, `runAsUser` différent de 0 |
| `disallow-privileged-containers` | `allowPrivilegeEscalation: false` obligatoire et `privileged` interdit |
| `require-resource-limits` | `requests` et `limits` CPU/mémoire obligatoires sur chaque conteneur |
| `disallow-latest-tag` | tag d'image explicite obligatoire ; `latest` et les images sans tag sont refusés (un digest `@sha256` est accepté) |

Les politiques portent sur les Pods : un pod créé directement est contrôlé, et un
pod créé par un Deployment, un StatefulSet ou un Job l'est aussi au moment de sa
création par le contrôleur.

### 7.1 Preuve de rejet

Le fichier `tests/kyverno/bad-pods.yaml.tpl` contient quatre pods, chacun violant
une seule règle. Il est appliqué volontairement :

```powershell
kubectl apply -f tests/kyverno/bad-pods.yaml.tpl
```

Les quatre créations sont refusées par le webhook Kyverno, chacune avec le message
de la politique correspondante :

```text
admission webhook "vpol.validate.kyverno.svc-fail-finegrained-disallow-root-user" denied the request:
  Policy disallow-root-user failed: Exécution en root interdite : définir spec.securityContext.runAsNonRoot=true ...

admission webhook "vpol.validate.kyverno.svc-fail-finegrained-disallow-privileged-containers" denied the request:
  Policy disallow-privileged-containers failed: Conteneur privilégié interdit : définir securityContext.privileged=false ...

admission webhook "vpol.validate.kyverno.svc-fail-finegrained-require-resource-limits" denied the request:
  Policy require-resource-limits failed: Limites de ressources obligatoires : définir resources.requests et resources.limits ...

admission webhook "vpol.validate.kyverno.svc-fail-finegrained-disallow-latest-tag" denied the request:
  Policy disallow-latest-tag failed: Tag d'image interdit : utiliser un tag explicite (jamais "latest") ...
```

Aucun pod `bad-*` n'apparaît dans `kubectl get pods -n app` : seuls le pod
applicatif et PostgreSQL sont présents (`preuves/04-kyverno.txt`).

### 7.2 Preuve que le pod durci passe

Après application des politiques, un redéploiement du Deployment applicatif
(`kubectl rollout restart deployment/monapp -n app`) est admis par Kyverno et le
nouveau pod passe en `Running`/`Ready`. Le pod `postgres` reste lui aussi en
`Running`. Le rejet est donc bien lié à la mauvaise configuration, pas à un
blocage général du namespace.

## 8. Faille « mauvaise configuration » : avant / après

**Version vulnérable** (représentée par `tests/kyverno/bad-pods.yaml.tpl`) :

- conteneur en `runAsUser: 0` / `runAsNonRoot: false` ;
- conteneur privilégié avec `allowPrivilegeEscalation: true` ;
- absence de limites de ressources ;
- image `busybox:latest`.

**Impact** : un conteneur root peut modifier le système de fichiers, installer des
outils, lire des secrets montés et, en cas d'évasion, atteindre l'hôte. Un
conteneur privilégié partage les namespaces de l'hôte. Sans limites, un pod peut
épuiser la mémoire du nœud (déni de service). Le tag `latest` rend les
déploiements non reproductibles.

**Correction** : `Dockerfile` avec `USER 10001`, `securityContext` complet dans
`k8s/app-deployment.yaml`, ressources bornées, images taguées, et surtout
**Kyverno en `Enforce`** qui empêche la réintroduction de la mauvaise
configuration, même par un autre manifest.

## 9. Limites de la démonstration

- Le cluster est local (un seul nœud) : les NetworkPolicies sont vérifiées avec
  Calico, mais la haute disponibilité et le comportement multi-nœuds ne sont pas
  testés.
- Kyverno contrôle l'admission : il ne protège pas un pod déjà en cours
  d'exécution ni une image vulnérable autorisée. Il ne remplace pas le scan
  d'image.
- `trivy image --ignore-unfixed` masque volontairement les CVE sans correctif :
  le pipeline est vert, mais ces CVE restent présentes et doivent être suivies.
- Les scans ne prouvent pas l'absence de vulnérabilités applicatives (injections,
  contrôle d'accès) : c'est le rôle de M3 (DAST) et M4 (contrôle d'accès).
- Les secrets sont créés manuellement pour la démonstration ; leur rotation
  automatisée reste à faire avec M3.
- Les politiques Kyverno excluent les namespaces système et ne contrôlent que les
  Pods : les autres types de ressources (Services, Ingress, ConfigMaps) ne sont
  pas couverts par ces quatre règles.

## 10. Preuves

Les sorties brutes des commandes sont dans `preuves/` :

| Fichier | Contenu |
|---|---|
| `01-docker-build.txt` | build de l'image, `id` dans le conteneur (`uid=10001`), réponse de `/health` |
| `02-trivy-image.txt` | scan Trivy complet de l'image `monapp:0.1.0` |
| `03-trivy-config.txt` | scan Trivy de configuration (Dockerfile, manifests, Kyverno) |
| `04-kyverno.txt` | politiques `ValidatingPolicy` prêtes, rejet des 4 pods non conformes, redéploiement du pod durci |
| `05-deployment.txt` | ressources du namespace `app`, `id` et système de fichiers en lecture seule dans le pod |
| `06-networkpolicies.txt` | NetworkPolicies et résultats des tests de connectivité |
| `07-rbac-secrets.txt` | droits du ServiceAccount, absence de jeton monté, Secret sans valeurs |

## 11. Reproduction

```powershell
# 1. image
docker build -t monapp:0.1.0 .
docker run --rm monapp:0.1.0 id

# 2. cluster
minikube start --driver=docker --cni=calico --cpus=4 --memory=7g
minikube image load monapp:0.1.0

# 3. objets de base
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/serviceaccount.yaml
kubectl create secret generic monapp-secrets -n app `
  --from-literal=database-password=<mot-de-passe> `
  --from-literal=jwt-secret=<cle-jwt>
kubectl apply -f k8s/postgres-pvc.yaml
kubectl apply -f k8s/postgres-service.yaml
kubectl apply -f k8s/postgres-statefulset.yaml
kubectl apply -f k8s/app-service.yaml
kubectl apply -f k8s/app-deployment.yaml
kubectl apply -f k8s/networkpolicy-default-deny.yaml
kubectl apply -f k8s/networkpolicy-allow-app-ingress.yaml
kubectl apply -f k8s/networkpolicy-allow-app-to-db.yaml
kubectl apply -f k8s/networkpolicy-allow-db-from-app.yaml
kubectl apply -f k8s/networkpolicy-allow-dns-egress.yaml

# 4. Kyverno
helm repo add kyverno https://kyverno.github.io/kyverno/
helm install kyverno kyverno/kyverno -n kyverno --create-namespace --no-hooks `
  --set admissionController.replicas=1
kubectl apply -f kyverno/
kubectl get validatingpolicy

# 5. preuve de rejet
kubectl apply -f tests/kyverno/bad-pods.yaml.tpl
kubectl get pods -n app
```

Le chargement des images Kyverno dans le cluster (`minikube image load`) n'est pas
nécessaire en temps normal : le kubelet les récupère depuis `reg.kyverno.io`. Il a
été fait manuellement ici car le réseau de la machine de test était très lent et
les téléchargements pilotés par containerd n'aboutissaient pas.
