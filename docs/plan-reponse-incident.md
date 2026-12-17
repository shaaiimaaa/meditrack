# Plan de réponse à incident — MediTrack

Déclencheurs : les alertes Prometheus de `observability/alert-rules.yaml`
(`MeditrackTentativeInjection`, `MeditrackAccesAnormaux`, `MeditrackBourrageIdentifiants`),
ou un événement `security.*` dans les journaux.

Rôles : **responsable incident** = M4 · **technique cluster** = M2 · **secrets** = M3 · **pipeline / correctif** = M1.

## 1. Détecter

- L'alerte indique la route visée (`endpoint`). Retrouver les requêtes :
  `kubectl -n meditrack logs deploy/meditrack | grep '"security.'`
- Chaque ligne donne `request_id`, `ip`, `user_id` et `role` : on reconstruit la chronologie à partir du `request_id`.
- Qualifier : tentative isolée (scan) ou attaque réussie (réponses 200 suspectes, volume anormal) ?

## 2. Contenir

- **Compte compromis :** révoquer immédiatement tous les tokens en changeant la clé JWT :
  `ROTATE=1 scripts/create-secrets.sh` (redémarre l'application ; les anciens tokens renvoient 401).
- **Source identifiée :** bloquer l'IP au niveau de l'Ingress ou du pare-feu.
- **Application compromise :** isoler le pod en retirant les autorisations réseau (la politique `default-deny-all` s'applique alors seule) :
  `kubectl -n meditrack delete networkpolicy app-allow-http`.
- Conserver les preuves avant tout redémarrage : `kubectl -n meditrack logs deploy/meditrack > incident-$(date +%F-%H%M).log`.

## 3. Éradiquer

- Écrire un test qui reproduit l'attaque (dans `tests/test_app.py`), puis le correctif.
- Le correctif passe par une pull request : relecture par un pair et pipeline vert obligatoires (aucune exception en urgence).
- Si un secret a fuité : révoquer d'abord, purger l'historique ensuite (voir `docs/rotation-secret.md`).

## 4. Rétablir

- Fusion de la PR : le pipeline reconstruit l'image, la redéploie et rejoue le scan ZAP authentifié.
- Vérifier : `/health` répond, les alertes retombent, l'attaque rejouée échoue (`scripts/attaques.sh`).
- Rétablir les autorisations réseau retirées pendant la phase « contenir ».

## 5. Apprendre

- Retour d'expérience sous 48 h : chronologie, cause, ce qui a marché, ce qui a manqué.
- Mettre à jour le modèle de menace, les règles d'alerte et la politique de blocage si besoin.

---

## Exercice joué : tentative d'injection SQL

| Phase | Ce qui s'est passé | Preuve |
| --- | --- | --- |
| Détecter | L'attaque `' OR 1=1 --` est rejouée sur `/api/patients/recherche`. La recherche paramétrée renvoie une liste vide. La métrique `meditrack_suspected_injection_total` augmente et un journal `security.suspected_injection` apparaît. Les règles d'alerte sont validées avec `promtool` sur des données simulées ; le déclenchement d'une alerte en temps réel n'est pas revendiqué. | `preuves/M4-03-injection.txt`, `preuves/M4-04-metrics.txt`, `preuves/M4-07-logs.jsonl`, `preuves/M4-05-alerts.txt` |
| Contenir | L'application corrigée traite la charge comme une valeur de recherche littérale. Aucun changement de clé JWT n'est revendiqué dans cet exercice. | `preuves/M4-03-injection.txt` |
| Éradiquer | La protection contre l'injection repose sur une requête SQL paramétrée. La détection par motifs complète cette protection en journalisant les tentatives suspectes. | Code de `app/routes.py` et `app/observability.py` |
| Rétablir | L'endpoint de recherche répond correctement après la tentative : la recherche normale fonctionne et la charge d'injection ne retourne aucun patient. | `preuves/M4-03-injection.txt` |
| Apprendre | Le détecteur par motifs peut générer des faux positifs (« O'Brien ») et des contournements restent possibles. Il alerte sans remplacer la protection par requête paramétrée. Pistes : limitation de débit et WAF devant l'API. | Ce document |
