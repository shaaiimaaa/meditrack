# Faille F5 : IDOR / contrôle d'accès défaillant (M4)

| Champ | Valeur |
|---|---|
| Emplacement | `app/app.py`, route `GET /records/<id>`, fonction `get_record` |
| Cause | La route vérifie que l'utilisateur est connecté, mais pas qu'il est propriétaire du dossier (`owner_id` n'est jamais comparé à l'utilisateur courant) |
| Impact | Un patient lit les dossiers de santé d'autres patients : perte de confidentialité de données sensibles |
| OWASP Top 10 | A01 : Broken Access Control (vérifier le numéro dans l'édition en vigueur) |
| STRIDE | Information disclosure |
| Exploitation | Alice, authentifiée, appelle `/records/2` et obtient le dossier de Bob (voir `preuves/m4-01-idor-avant.txt`) |
| Correctif prévu | Contrôle de propriété côté serveur, avec exception pour les rôles doctor/admin, plus journalisation des refus |

