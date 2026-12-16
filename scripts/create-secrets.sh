#!/usr/bin/env bash
# Crée le Secret Kubernetes de MediTrack avec des valeurs ALÉATOIRES générées
# sur place. Aucune valeur n'est écrite dans le dépôt ni affichée à l'écran.
# Usage : scripts/create-secrets.sh            (crée le Secret s'il n'existe pas)
#         ROTATE=1 scripts/create-secrets.sh   (remplace la clé JWT : rotation)
set -euo pipefail
NS=${NS:-meditrack}

if kubectl -n "$NS" get secret meditrack-secrets >/dev/null 2>&1; then
  if [ "${ROTATE:-0}" = "1" ]; then
    NEW_JWT=$(openssl rand -base64 48 | tr -d '\n')
    kubectl -n "$NS" patch secret meditrack-secrets --type merge \
      -p "{\"stringData\":{\"jwt-secret\":\"${NEW_JWT}\"}}" >/dev/null
    kubectl -n "$NS" rollout restart deployment/meditrack >/dev/null
    echo "Clé JWT remplacée et application redémarrée : les anciens tokens sont invalides."
  else
    echo "Le Secret meditrack-secrets existe déjà (ROTATE=1 pour changer la clé JWT)."
  fi
  exit 0
fi

DB_USER=meditrack
DB_PASSWORD=$(openssl rand -hex 24)
kubectl -n "$NS" create secret generic meditrack-secrets \
  --from-literal=db-user="$DB_USER" \
  --from-literal=db-password="$DB_PASSWORD" \
  --from-literal=database-url="postgresql+psycopg2://${DB_USER}:${DB_PASSWORD}@postgres:5432/meditrack" \
  --from-literal=jwt-secret="$(openssl rand -base64 48 | tr -d '\n')" \
  --from-literal=seed-password="$(openssl rand -hex 12)" >/dev/null
echo "Secret meditrack-secrets créé avec des valeurs aléatoires."
echo "Mot de passe des comptes de test : kubectl -n $NS get secret meditrack-secrets -o jsonpath='{.data.seed-password}' | base64 -d"
