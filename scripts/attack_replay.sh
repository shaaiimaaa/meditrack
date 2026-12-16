#!/bin/bash
URL="${1:-http://localhost:8080}"
TOKEN=$(curl -s -X POST "$URL/login" -H "Content-Type: application/json" \
  -d '{"user":"alice","pwd":"alice-test"}' | jq -r .token)
echo "Debut de l'attaque : $(date +%T)"
for i in $(seq 1 40); do
  curl -s -o /dev/null -H "Authorization: Bearer $TOKEN" "$URL/records/$((i % 3 + 2))"
done
echo "Fin de l'attaque : $(date +%T)"
