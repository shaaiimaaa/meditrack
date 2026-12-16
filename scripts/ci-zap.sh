#!/usr/bin/env bash
# Scan dynamique AUTHENTIFIÉ avec OWASP ZAP contre l'instance déployée.
# Le token d'un compte médecin est obtenu à l'exécution, puis injecté par ZAP
# dans chaque requête (en-tête Authorization). Rapports dans zap/.
# Code de sortie : 1 si une règle classée FAIL (zap/regles.tsv) est déclenchée.
set -uo pipefail
BASE=${BASE:-http://localhost:8080}
NS=${NS:-meditrack}

SEED_PASSWORD=$(kubectl -n "$NS" get secret meditrack-secrets -o jsonpath='{.data.seed-password}' | base64 -d)
TOKEN=$(curl -fsS -X POST "$BASE/api/login" -H 'Content-Type: application/json' \
  -d "{\"username\":\"dr.haddad\",\"password\":\"${SEED_PASSWORD}\"}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
[ -n "${GITHUB_ACTIONS:-}" ] && echo "::add-mask::$TOKEN"
echo "Token du compte médecin obtenu : le scan est authentifié."

chmod 777 zap
docker run --rm --network host -v "$PWD/zap:/zap/wrk:rw" \
  -e ZAP_AUTH_HEADER=Authorization -e ZAP_AUTH_HEADER_VALUE="Bearer ${TOKEN}" \
  ghcr.io/zaproxy/zaproxy:stable zap-api-scan.py \
  -t "$BASE/openapi.yaml" -f openapi -c regles.tsv -I \
  -r zap-rapport.html -J zap-rapport.json -w zap-rapport.md
rc=$?
echo "Code de sortie de ZAP : $rc (0 = aucune règle FAIL déclenchée)"
exit $rc
