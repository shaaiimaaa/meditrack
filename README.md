# MediTrack — projet DevSecOps (TEK-UP, ING-5-SSIR)

Application de rendez-vous et de dossiers patients, **volontairement vulnérable au départ**,
puis sécurisée sur tout son cycle de vie : code, pipeline, image, cluster, tests dynamiques,
détection et réponse à incident. Toutes les données sont fictives.

## Architecture

```
Utilisateur ──HTTP──▶ API Flask (gunicorn, non-root) ──SQL──▶ PostgreSQL 16
                         │ token JWT (clé fournie à l'exécution)
                         │ journaux JSON + /metrics (Prometheus)
GitHub ─▶ Pipeline : tests · Semgrep · Trivy (dépendances, image, IaC) · Gitleaks
                   └─▶ si tout est vert : cluster k3s éphémère · Kyverno · NetworkPolicies · scan ZAP authentifié
```

- **Rôles :** patient (son dossier uniquement), médecin (dossiers et recherche), secrétaire (recherche et rendez-vous, pas de dossier médical).
- **API :** `POST /api/login`, `GET /api/dossiers/{id}`, `GET /api/patients/recherche?nom=`, `GET|POST /api/rendezvous`, `GET /health`, `GET /metrics` (voir `openapi.yaml`).

## Branches

| Branche | Contenu |
| --- | --- |
| `vulnerable` | Version initiale avec les failles F1 à F5 (documentées dans `docs/failles-initiales.md`). Le pipeline la bloque ; le scan ZAP y confirme les failles. |
| `main` | Version corrigée, fusionnée par pull request (relecture + pipeline vert obligatoires). |

## Contenu du dépôt

| Chemin | Rôle |
| --- | --- |
| `app/` | Application (Flask, SQLAlchemy, PyJWT, journaux et métriques dans `observability.py`) |
| `tests/test_app.py` | Tests fonctionnels et de sécurité (un test par faille) |
| `Dockerfile` | Image en deux étapes, base Chainguard minimale, utilisateur 65532 |
| `k8s/` | Namespace, comptes de service sans droits, PostgreSQL, application, NetworkPolicies |
| `kyverno/politiques.yaml` | Contrôle d'admission : pas de root, lecture seule, pas d'élévation, limites, pas de `latest` |
| `.github/workflows/` | Pipeline (`devsecops.yml`) et déploiement + DAST (`deploy-dast.yml`) |
| `docs/politique-de-blocage.md` | Ce qui casse le build, exceptions et échéances |
| `observability/alert-rules.yaml` | Règles d'alerte Prometheus (testées par `promtool`) |
| `scripts/` | Cluster de CI, secrets aléatoires, scan ZAP, attaques de démonstration |
| `docs/` | Failles, modèle de menace STRIDE, plan de réponse à incident, rotation du secret |
| `docs/demo.md` | Scénario minuté de la démo en direct, avec plan B |
| `preuves/` | Captures des preuves (pipeline qui bloque, fusion bloquée) |

## Lancer en local sur Kubernetes (minikube, Docker Desktop…)

```bash
# 1. Image
docker build -t meditrack:demo .
minikube image load meditrack:demo            # (Docker Desktop : rien à faire)

# 2. Kyverno + politiques
kubectl create -f https://github.com/kyverno/kyverno/releases/download/v1.20.0/install.yaml
kubectl -n kyverno wait --for=condition=Available deployment --all --timeout=300s
kubectl apply -f kyverno/

# 3. Application (secrets aléatoires, jamais écrits dans le dépôt)
kubectl apply -f k8s/00-namespace.yaml -f k8s/10-serviceaccounts.yaml
scripts/create-secrets.sh
kubectl apply -f k8s/40-networkpolicies.yaml -f k8s/20-postgres.yaml
sed 's|image: meditrack:dev|image: meditrack:demo|' k8s/30-app.yaml | kubectl apply -f -
kubectl -n meditrack rollout status deployment/meditrack

# 4. Accès
kubectl -n meditrack port-forward svc/meditrack 8080:80
```

Sur minikube, démarrer avec `minikube start --cni=calico` : sans cela, les NetworkPolicies sont ignorées.

## Démonstrations

```bash
kubectl apply -f tests/k8s/pod-non-conforme.yaml    # refusé par Kyverno
BASE=http://localhost:8080 scripts/attaques.sh injection   # F4
BASE=http://localhost:8080 scripts/attaques.sh idor        # F5
ROTATE=1 scripts/create-secrets.sh                          # rotation de la clé JWT
```

## Comptes de test

`amine.bs`, `ines.t`, `youssef.g`, `leila.m` (patients), `dr.haddad` (médecin), `sec.karray` (secrétaire).
Le mot de passe est généré au déploiement :
`kubectl -n meditrack get secret meditrack-secrets -o jsonpath='{.data.seed-password}' | base64 -d`

## Usage d'outils d'IA

Une partie du code, des manifests, du pipeline et de la documentation a été générée avec l'assistant Claude (Anthropic).
L'équipe a relu, testé et validé chaque élément ; le détail est donné dans le rapport et les fiches de contribution.

## Légalité

Tous les tests offensifs (scan ZAP, scripts d'attaque) visent **uniquement notre propre instance**,
en local ou sur le cluster éphémère du pipeline.
