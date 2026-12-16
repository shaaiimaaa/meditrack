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
| Détecter | L'attaque `' OR 1=1 --` est rejouée sur `/api/patients/recherche`. La métrique `meditrack_suspected_injection_total` augmente, un journal `security.suspected_injection` apparaît, et l'alerte `MeditrackTentativeInjection` passe à l'état « firing ». | Artefact `dast-et-preuves` : `metriques-securite.txt`, `journaux-detection.txt` ; test promtool |
| Contenir | Version corrigée déjà en place : la requête paramétrée renvoie une liste vide. Par précaution, la clé JWT est changée (`ROTATE=1`). | `attaque-injection.txt` |
| Éradiquer | Faille F4 corrigée (commit « Correction F4 ») et test `test_securite_injection_sql_sans_effet` ajouté. | Historique Git, tests verts |
| Rétablir | Redéploiement par le pipeline, scan ZAP sans alerte d'injection. | Run « Déploiement et DAST » sur la PR |
| Apprendre | Le détecteur par motifs génère des faux positifs (« O'Brien ») : il alerte sans bloquer. Pistes : limitation de débit, WAF devant l'API. | Ce document |
