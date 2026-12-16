# Scénario de la démo en direct (soutenance, environ 10 minutes)

Le cahier des charges demande de montrer en direct : **un pipeline qui bloque, une application durcie, une détection.**
Toutes les attaques visent uniquement notre propre instance.

## Avant la soutenance (30 minutes avant)

Sur le PC de démonstration (M2), avec Docker et minikube :

```bash
minikube start --cni=calico            # Calico : sinon les NetworkPolicies sont ignorées
git clone https://github.com/shaaiimaaa/meditrack && cd meditrack
docker build -t meditrack:demo .
git checkout vulnerable && docker build -t meditrack:vuln . && git checkout main
minikube image load meditrack:demo && minikube image load meditrack:vuln

kubectl create -f https://github.com/kyverno/kyverno/releases/download/v1.20.0/install.yaml
kubectl -n kyverno wait --for=condition=Available deployment --all --timeout=300s
kubectl apply -f kyverno/
kubectl apply -f k8s/00-namespace.yaml -f k8s/10-serviceaccounts.yaml
scripts/create-secrets.sh
kubectl apply -f k8s/40-networkpolicies.yaml -f k8s/20-postgres.yaml
sed 's|image: meditrack:dev|image: meditrack:demo|' k8s/30-app.yaml | kubectl apply -f -
kubectl -n meditrack rollout status deployment/meditrack
kubectl apply -f tests/k8s/pod-test-reseau.yaml
```

Ouvrir à l'avance :
- **Terminal 1 :** `kubectl -n meditrack port-forward svc/meditrack 8080:80` (le laisser tourner).
- **Terminal 2 :** les commandes de la démo, avec `export BASE=http://localhost:8080`.
- **Navigateur :** la PR #4 (pipeline vert), le run de la branche `vulnerable`, l'onglet Actions.

## 1. Le pipeline qui bloque — M1 (2 min)

1. Sur GitHub, créer une branche `demo-dependance` et modifier `requirements.txt` : remplacer la ligne PyJWT par `PyJWT==1.7.1`.
2. Ouvrir la pull request. Pendant que le pipeline tourne (environ 1 minute), expliquer les 5 contrôles et la politique de blocage.
3. Montrer `deps-trivy` en rouge (1 CRITICAL, 5 HIGH) et le bloc **« Merging is blocked »**.
4. Fermer la PR sans fusionner. Le secret, lui, n'est pas rejoué en direct : montrer la capture `preuves/M1-02-gitleaks-bloque.png` (secret affiché `REDACTED`).

## 2. L'application durcie — M2 (3 min)

```bash
kubectl -n meditrack get pods                                 # application et base en Running
kubectl -n meditrack get pod -l app=meditrack -o jsonpath='{.items[0].spec.securityContext}'; echo
kubectl apply -f tests/k8s/pod-non-conforme.yaml              # => refusé par Kyverno (message « Refusé : … »)
kubectl -n meditrack exec test-reseau -- nc -w 3 postgres 5432 </dev/null; echo "code : $?"   # => échec : base injoignable
curl -s $BASE/health                                           # => {"status":"ok"} : l'application, elle, marche
```

Message à faire passer : **refus par défaut, puis autorisations ciblées, sans casser l'application.**

## 3. Une faille, avant et après — M3 et M4 (2 min)

```bash
scripts/attaques.sh idor          # version corrigée : HTTP 403
kubectl -n meditrack set image deployment/meditrack meditrack=meditrack:vuln
kubectl -n meditrack rollout status deployment/meditrack
scripts/attaques.sh idor          # version vulnérable : HTTP 200, le dossier d'Ines s'affiche
scripts/attaques.sh injection     # version vulnérable : les 4 patients sortent
kubectl -n meditrack set image deployment/meditrack meditrack=meditrack:demo
kubectl -n meditrack rollout status deployment/meditrack
scripts/attaques.sh injection     # version corrigée : liste vide
```

Montrer ensuite les rapports ZAP avant/après (artefact `dast-et-preuves`) : **2 alertes bloquantes → 0**.

## 4. La détection et la réponse — M4 et M3 (2 min)

```bash
scripts/attaques.sh injection
kubectl -n meditrack logs deployment/meditrack | grep '"security.suspected_injection"' | tail -2
curl -s $BASE/metrics | grep '^meditrack_suspected_injection_total'
```

Puis dérouler le plan de réponse (`docs/plan-reponse-incident.md`) :
- **Détecter :** le `request_id` de la ligne de journal permet de retrouver la requête.
- **Contenir :** `ROTATE=1 scripts/create-secrets.sh` (nouvelle clé JWT : tous les anciens tokens sont rejetés).
- **Éradiquer, rétablir, apprendre :** correctif par PR, pipeline vert, redéploiement, retour d'expérience.

## Plan B si le cluster ne répond pas

Toutes les preuves sont rejouées à chaque exécution du pipeline. Ouvrir le run de la PR #4,
job `deploy-dast`, et montrer les étapes « Preuve : une charge non durcie est refusée »,
« Preuve : segmentation réseau » et « Preuve : l'attaque est visible dans la télémétrie »,
puis l'artefact `dast-et-preuves`. Enregistrer aussi une vidéo de la démo la veille.
