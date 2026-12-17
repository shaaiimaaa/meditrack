# Conteneur et déploiement Kubernetes (M2)

## 1. Objectif

Cette partie couvre la conteneurisation de l'application **MediTrack** et son déploiement
durci sur Kubernetes. Elle répond aux exigences suivantes :

- image construite en plusieurs étapes, à partir d'une base minimale et sans outil superflus ;
- exécution sans privilèges (utilisateur non-root `65532:65532`, système de fichiers en lecture seule) ;
- manifests pour l'application, la base de données PostgreSQL et les Services ;
- `ServiceAccount` dédiés par composant avec RBAC minimal, aucun secret en clair dans le dépôt ;
- `NetworkPolicies` en refus par défaut, puis ouverture des seuls flux nécessaires ;
- contrôle d'admission combinant Pod Security Admission et Kyverno en mode `Enforce` (`Deny`) ;
- preuves reproductibles en local (`preuves/M2-01` à `M2-08`) et rejouées automatiquement en CI.

La faille étudiée dans cette partie est **F2 — Mauvaise configuration** : configuration
de développement laissée en production (`DEBUG = True`, traces d'erreur exposées, en-tête
CORS ouvert à tous, absence d'en-têtes de sécurité, conteneur sans instruction `USER`
tournant en root).

---

## 2. Image conteneur

### 2.1 Dockerfile multi-étapes (base Chainguard)

Le fichier `Dockerfile` à la racine du dépôt construit l'image en deux étapes pour
servir l'application Flask via `gunicorn` sur le port `8080` (`app/serve.py` →
`app.wsgi:app`, 1 worker et 4 threads avec `--worker-tmp-dir /tmp`) :

| Étape | Image de base | Rôle | Contenu |
|---|---|---|---|
| `build` | `cgr.dev/chainguard/python:latest-dev` | Installer les dépendances | `pip install --no-cache-dir --target /deps -r requirements.txt` |
| finale | `cgr.dev/chainguard/python:latest` | Exécuter l'application | `/deps`, `app/`, `openapi.yaml`, `USER 65532:65532` |

Choix techniques justifiés :

- **Pourquoi Chainguard (`cgr.dev/chainguard/python`) plutôt qu'une base Debian/distroless :**
  la base distroless utilisée initialement contenait **48 CVE HIGH corrigées** dans ses paquets
  système. L'image Chainguard est minimale, mise à jour en continu et ne contient ni
  shell (`/bin/sh`), ni gestionnaire de paquets, ni `pip` dans l'image finale (tout en étant
  hors Docker Hub, ce qui évite les limites de téléchargement 429).
- **Utilisateur non-root fixe (`65532:65532`) :** correspond à l'utilisateur `nonroot`
  de Chainguard et au `securityContext` de `k8s/30-app.yaml`.
- **Variables d'exécution :** `PYTHONPATH=/deps`, `PYTHONDONTWRITEBYTECODE=1` et
  `PYTHONUNBUFFERED=1`. Aucun fichier `.pyc` n'est écrit sur le disque, ce qui permet
  d'activer `readOnlyRootFilesystem: true` dans Kubernetes.

### 2.2 `.dockerignore`

Le fichier `.dockerignore` exclut `.git`, `.github`, `.env`, `.env.*`, `.venv`, `venv`,
`__pycache__`, `*.pyc`, `tests`, `docs`, `k8s`, `kyverno`, `observability`, `scripts`,
`preuves` et `zap`. Le contexte de build est réduit (~24 Ko) et aucun secret local,
test ou manifest d'infrastructure ne peut entrer dans l'image.

### 2.3 Construction et analyse Trivy (`M2-01` à `M2-03`)

```bash
docker build -t meditrack:demo .
docker inspect meditrack:demo --format 'Utilisateur : {{.Config.User}}'
trivy image --scanners vuln,secret --severity HIGH,CRITICAL meditrack:demo
trivy config --severity HIGH,CRITICAL --skip-dirs tests .
```

Résultats observés (`preuves/M2-01-image-non-root.txt` à `preuves/M2-03-trivy-config.txt`) :

- `docker inspect` : `Utilisateur : 65532:65532` (jamais root).
- `trivy image` : **0 vulnérabilité HIGH/CRITICAL** (base `wolfi` et paquets Python dans `/deps`) et **0 secret**.
- `trivy config` : **0 erreur HIGH/CRITICAL** sur `Dockerfile`, `k8s/*.yaml` et `kyverno/politiques.yaml` (`tests/` est exclu car `tests/k8s/pod-non-conforme.yaml` est volontairement non durci).

---

## 3. Cluster local et déploiement Kubernetes

### 3.1 Cluster local avec Calico

```bash
minikube start --cni=calico --memory=4096
minikube image load meditrack:demo
```

Le CNI **Calico** est indispensable sur minikube : sans lui, Kubernetes accepte les
`NetworkPolicy` dans l'API mais les ignore silencieusement. En CI (`.github/workflows/deploy-dast.yml`),
le pipeline déploie sur un cluster `k3s` éphémère qui applique également les `NetworkPolicies`.

### 3.2 Manifests Kubernetes (`k8s/`)

| Fichier | Ressources créées |
|---|---|
| `k8s/00-namespace.yaml` | Namespace `meditrack` avec Pod Security Admission (`enforce: baseline`, `warn`/`audit: restricted`) |
| `k8s/10-serviceaccounts.yaml` | `ServiceAccount` `meditrack-app` et `meditrack-db`, `automountServiceAccountToken: false` |
| `k8s/20-postgres.yaml` | Deployment `postgres` (`postgres:16-alpine`) + Service `postgres` (`ClusterIP`, port `5432`) |
| `k8s/30-app.yaml` | Deployment `meditrack` (`meditrack:dev` remplacé par le tag déployé) + Service `meditrack` (port `80` → `8080`) |
| `k8s/40-networkpolicies.yaml` | 5 `NetworkPolicy` (refus par défaut + flux autorisés) |
| `scripts/create-secrets.sh` | Création du Secret `meditrack-secrets` avec valeurs aléatoires (et rotation JWT via `ROTATE=1`) |

#### Base de données PostgreSQL et amélioration possible

Dans `k8s/20-postgres.yaml`, PostgreSQL 16 (`public.ecr.aws/docker/library/postgres:16-alpine`)
tourne sous un `Deployment` avec un volume `emptyDir` sur `/var/lib/postgresql/data`
(plus `/var/run/postgresql` et `/tmp` en `emptyDir` pour rester compatible avec
`readOnlyRootFilesystem: true`). Les données sont donc éphémères, recréées par
`app/seed.py` au démarrage, ce qui suffit pour les démonstrations et le scan DAST en CI.

**Amélioration possible pour la production :** remplacer ce `Deployment` + `emptyDir` par
un **`StatefulSet` associé à un `PersistentVolumeClaim` (`PVC`)** (conçu lors de la première
itération M2), afin de conserver les données patients entre les redémarrages et d'y
ajouter une stratégie de sauvegarde.

---

## 4. Durcissement des pods, RBAC et secrets

### 4.1 Contexte de sécurité (`M2-05`)

Le pod et le conteneur applicatifs dans `k8s/30-app.yaml` appliquent :

```yaml
# Niveau Pod
runAsNonRoot: true
runAsUser: 65532
runAsGroup: 65532
seccompProfile:
  type: RuntimeDefault

# Niveau Conteneur
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: ["ALL"]
```

Des `requests` (`100m` CPU / `128Mi` RAM) et `limits` (`500m` CPU / `256Mi` RAM) sont
déclarés, un volume `emptyDir` est monté sur `/tmp` (pour Gunicorn `--worker-tmp-dir /tmp`),
et les sondes `readinessProbe` / `livenessProbe` interrogent `/health` sur le port `8080`.
PostgreSQL (`k8s/20-postgres.yaml`) applique les mêmes restrictions avec l'UID/GID `70`
de l'image Alpine.

### 4.2 ServiceAccount, RBAC minimal et Secrets (`M2-06`)

- Chaque composant possède son propre `ServiceAccount` (`meditrack-app` et `meditrack-db`)
  avec `automountServiceAccountToken: false`.
- Aucun `Role` ni `RoleBinding` n'est attaché à `meditrack-app` : `kubectl auth can-i --list`
  montre qu'il n'a aucun droit sur les `pods`, `secrets`, `deployments` ou `configmaps`,
  et aucun jeton d'API n'est monté dans le conteneur.
- Les secrets (`database-url`, `db-user`, `db-password`, `jwt-secret`, `seed-password`)
  sont générés à l'exécution par `scripts/create-secrets.sh` dans le Secret `meditrack-secrets`
  et injectés via `secretKeyRef`, sans jamais figurer dans le dépôt.

---

## 5. Segmentation réseau (`NetworkPolicies`)

`k8s/40-networkpolicies.yaml` déploie cinq politiques dans le namespace `meditrack` :

1. `default-deny-all` : bloque tout trafic entrant et sortant par défaut pour tous les pods.
2. `allow-dns` : autorise les requêtes DNS (UDP/TCP `53`) vers `kube-dns` dans `kube-system`.
3. `app-allow-http` : autorise le trafic entrant TCP `8080` vers `app: meditrack`.
4. `app-egress-to-db` : autorise la sortie de `app: meditrack` uniquement vers `app: postgres` sur le port `5432`.
5. `db-allow-from-app` : autorise l'entrée sur `app: postgres` uniquement depuis `app: meditrack` sur le port `5432`.

Vérification (`preuves/M2-08-networkpolicies.txt`) :

- Depuis le pod conforme mais non autorisé `tests/k8s/pod-test-reseau.yaml` (`test-reseau`),
  la connexion TCP vers `postgres:5432` échoue (code de sortie `1`).
- L'application reste joignable et connectée à la base (`GET /health` via `port-forward`
  renvoie `{"status":"ok"}`).

---

## 6. Contrôle d'admission : Pod Security + Kyverno (`M2-07`)

La défense en profondeur repose sur deux couches :

1. **Pod Security Admission** sur le namespace `meditrack` (`k8s/00-namespace.yaml`) :
   mode `enforce: baseline` (bloque conteneurs privilégiés, `hostNetwork`, `hostPID`, etc.)
   et `warn`/`audit: restricted`.
2. **Kyverno 1.20** (`kyverno/politiques.yaml`) : une `ValidatingPolicy` (`policies.kyverno.io/v1`,
   expressions CEL) nommée `meditrack-durcissement`, avec `failurePolicy: Fail` et
   `validationActions: [Deny]`, ciblant les Pods (`CREATE`, `UPDATE`) du namespace `meditrack`
   (et, par auto-génération Kyverno, les contrôleurs de charges de travail) avec 8 règles :
   - `spec.securityContext.runAsNonRoot == true` (pas de root au niveau du pod) ;
   - aucun conteneur (y compris `initContainers` et `ephemeralContainers`) ne peut imposer
     `runAsNonRoot: false` ou `runAsUser: 0` ; `spec.securityContext.runAsUser` doit aussi être différent de 0 ;
   - `allowPrivilegeEscalation == false` sur chaque conteneur (pas d'élévation de privilèges) ;
   - `privileged` interdit sur chaque conteneur ;
   - `readOnlyRootFilesystem == true` sur chaque conteneur ;
   - `capabilities.drop` doit contenir `ALL` sur chaque conteneur ;
   - `resources.limits.cpu` et `resources.limits.memory` obligatoires ;
   - image avec étiquette explicite (`nom:étiquette`, y compris pour un registre avec port)
     ou empreinte `@sha256:...`, et jamais `:latest`.

Preuve de rejet (`preuves/M2-07-kyverno-refus.txt`) : le pod volontairement non durci
`tests/k8s/pod-non-conforme.yaml` (image `busybox:latest`, `runAsUser: 0`,
`allowPrivilegeEscalation: true`, sans limites) déclenche l'avertissement PodSecurity
`restricted` et est **refusé** par le webhook Kyverno (`Policy meditrack-durcissement failed: Refusé : le pod doit s'exécuter sans root...`).
Trois charges de contournement sont également refusées : `pod-contournement-root.yaml`
(`runAsNonRoot: true` au pod mais `runAsNonRoot: false` / `runAsUser: 0` dans le conteneur),
`pod-contournement-latest.yaml` (`localhost:5000/meditrack`, sans étiquette malgré le port
du registre) et `pod-contournement-sans-drop.yaml` (capacités non supprimées).

---

## 7. Faille F2 (Mauvaise configuration) : avant / après

- **Avant (`vulnerable`, documentée dans `docs/failles-initiales.md`) :**
  `DEBUG = True` dans `app/config.py`, trace Python et requête SQL renvoyées au client
  en cas d'erreur, `Access-Control-Allow-Origin: *`, absence d'en-têtes de sécurité dans
  `app/routes.py`, et absence d'instruction `USER` dans le `Dockerfile` (exécution en root).
- **Après (`main`) :**
  debug désactivé par défaut (`MEDITRACK_DEBUG=1` uniquement en local), réponses
  d'erreur génériques avec `request_id`, en-têtes de sécurité restrictifs (`SECURITY_HEADERS`),
  suppression du CORS ouvert, image Chainguard exécutée sous `65532:65532`, pods durcis
  dans `k8s/30-app.yaml` et **blocage à l'admission par Kyverno** pour empêcher toute
  régression dans le cluster.

---

## 8. Limites assumées

- **Persistance des données :** la base PostgreSQL utilise un `emptyDir` (aucune persistance
  ni sauvegarde entre redémarrages) ; le passage à un `StatefulSet` + `PVC` est identifié
  comme évolution prioritaire.
- **Secrets Kubernetes :** `meditrack-secrets` est encodé en base64 dans etcd et non
  chiffré au repos par défaut (un KMS ou un coffre type Vault/External Secrets serait
  nécessaire en production).
- **Périmètre cluster et admission :** la démonstration locale tourne sur un nœud unique
  (`minikube --cni=calico`) ; `meditrack-durcissement` ne contrôle que les Pods du namespace
  `meditrack` et ne remplace ni le scan d'image (Trivy), ni le SAST (Semgrep), ni le
  DAST (OWASP ZAP).

---

## 9. Preuves et reproduction

Toutes les preuves locales sur la version finale sont enregistrées dans `preuves/` :

| Fichier | Vérification couverte |
|---|---|
| `preuves/M2-01-image-non-root.txt` | `docker inspect` : utilisateur `65532:65532` |
| `preuves/M2-02-trivy-image.txt` | `trivy image` : 0 vulnérabilité HIGH/CRITICAL, 0 secret |
| `preuves/M2-03-trivy-config.txt` | `trivy config` : 0 erreur HIGH/CRITICAL |
| `preuves/M2-04-pods-running.txt` | Pods `postgres` et `meditrack` en `Running` (`1/1`) |
| `preuves/M2-05-security-context.txt` | `securityContext` restrictif (non-root, lecture seule, `drop: ALL`) |
| `preuves/M2-06-rbac-secrets.txt` | Droits RBAC nuls pour `meditrack-app`, token non monté, `secretKeyRef` sans valeur en clair |
| `preuves/M2-07-kyverno-refus.txt` | Rejet par Kyverno de `pod-non-conforme.yaml` et des contournements (`root` dans le conteneur, image sans étiquette sur registre avec port, capacités non supprimées) |
| `preuves/M2-08-networkpolicies.txt` | `test-reseau` bloqué vers `postgres:5432` et `GET /health` OK (`{"status":"ok"}`) |

En complément, le workflow CI `.github/workflows/deploy-dast.yml` rejoue ces mêmes contrôles
sur un cluster `k3s` éphémère à chaque exécution et publie l'artefact **`dast-et-preuves`**
(contenant `preuves-ci/refus-admission.txt`, `preuves-ci/segmentation-reseau.txt` et les
rapports ZAP/télémétrie).

### Commandes de reproduction (Git Bash / Linux)

```bash
# 1. Cluster et image
minikube start --cni=calico --memory=4096
docker build -t meditrack:demo .
minikube image load meditrack:demo

# 2. Kyverno 1.20 et politique d'admission
kubectl create -f https://github.com/kyverno/kyverno/releases/download/v1.20.0/install.yaml
kubectl -n kyverno wait --for=condition=Available deployment --all --timeout=300s
kubectl apply -f kyverno/

# 3. Déploiement MediTrack
kubectl apply -f k8s/00-namespace.yaml -f k8s/10-serviceaccounts.yaml
bash scripts/create-secrets.sh
kubectl apply -f k8s/40-networkpolicies.yaml -f k8s/20-postgres.yaml
sed 's|image: meditrack:dev|image: meditrack:demo|' k8s/30-app.yaml | kubectl apply -f -
kubectl -n meditrack rollout status deployment/postgres --timeout=240s
kubectl -n meditrack rollout status deployment/meditrack --timeout=240s

# 4. Rejouer les démos M2-07 et M2-08
kubectl apply -f tests/k8s/pod-non-conforme.yaml
kubectl apply -f tests/k8s/pod-test-reseau.yaml
kubectl -n meditrack wait --for=condition=Ready pod/test-reseau --timeout=120s
kubectl -n meditrack exec test-reseau -- nc -w 3 postgres 5432 </dev/null; echo "code de sortie : $?"
kubectl -n meditrack port-forward svc/meditrack 8080:80
# Dans un autre terminal : curl -s http://localhost:8080/health
```
