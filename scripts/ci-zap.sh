#!/usr/bin/env bash

set -euo pipefail

BASE=${BASE:-http://localhost:8080}
NS=${NS:-meditrack}
ROLE=${ROLE:-medecin}
REPORT_PREFIX=${REPORT_PREFIX:-zap-rapport}

case "$ROLE" in
    medecin) USERNAME="dr.haddad" ;;
    patient) USERNAME="amine.bs" ;;
    secretaire) USERNAME="sec.karray" ;;
    *) echo "Role invalide"; exit 1 ;;
esac

SEED_PASSWORD=$(kubectl -n "$NS" get secret meditrack-secrets \
-o jsonpath='{.data.seed-password}' | base64 -d)

TOKEN=$(curl -fsS -X POST "$BASE/api/login" \
-H 'Content-Type: application/json' \
-d "{\"username\":\"${USERNAME}\",\"password\":\"${SEED_PASSWORD}\"}" \
| python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')

if [ -z "$TOKEN" ]; then
    echo "Echec de l'authentification"
    exit 1
fi

if [ -n "${GITHUB_ACTIONS:-}" ]; then
    echo "::add-mask::$TOKEN"
fi

echo "Authentification reussie : $ROLE"

chmod 777 zap

rc=0

docker run --rm --network host \
-v "$PWD/zap:/zap/wrk:rw" \
-e ZAP_AUTH_HEADER=Authorization \
-e ZAP_AUTH_HEADER_VALUE="Bearer ${TOKEN}" \
ghcr.io/zaproxy/zaproxy:stable zap-api-scan.py \
-t "$BASE/openapi.yaml" -O "$BASE" -f openapi \
-c regles.tsv -I \
-r "${REPORT_PREFIX}.html" \
-J "${REPORT_PREFIX}.json" \
-w "${REPORT_PREFIX}.md" || rc=$?

echo "Role : $ROLE | Code de sortie ZAP : $rc"

exit "$rc"
