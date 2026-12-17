# M3 — Gestion des secrets et tests dynamiques

## Environnement

Ubuntu Server, Docker, Minikube, Kubernetes, Gitleaks et OWASP ZAP.

Deux instances indépendantes de MediTrack ont été déployées localement :

- Port 8080 : version corrigée.
- Port 8081 : version initiale vulnérable.

## Gestion des secrets

Les cinq clés sont stockées dans un Secret Kubernetes et générées aléatoirement à l'exécution.

Gitleaks a analysé 26 commits sans détecter de fuite. Le code de sortie est 0.

La rotation JWT a été testée :
- Ancien token avant rotation : HTTP 200.
- Ancien token après rotation : HTTP 401.
- Nouveau token : HTTP 200.

La purge initiale de l'historique a été réalisée et documentée par l'équipe.

## Tests dynamiques

Le script ZAP existant a été amélioré pour prendre en charge les trois rôles : médecin, patient et secrétaire.

La cible OpenAPI est désormais configurable afin d'éviter de scanner une autre instance par erreur.

| Scan | PASS | WARN | FAIL |
|---|---:|---:|---:|
| Avant correction — médecin | 117 | 3 | 2 |
| Après correction — médecin | 120 | 2 | 0 |
| Après correction — patient | 119 | 3 | 0 |
| Après correction — secrétaire | 119 | 3 | 0 |

Vulnérabilités confirmées avant correction :
- Injection SQL (40018).
- Mauvaise configuration CORS (10098).

Ces deux règles ne déclenchent plus d'alerte dans le scan de la version corrigée.

## Limites

Les réponses HTTP 500, les types de contenu inattendus et l'avertissement XSS persistant dans une réponse JSON nécessitent une analyse complémentaire.

Un scan automatisé réussi ne garantit pas l'absence de toute vulnérabilité.

## Contribution personnelle

- Déploiement de deux instances locales.
- Vérification des secrets et de l'historique Git.
- Validation de la rotation JWT.
- Extension du script DAST aux trois rôles.
- Correction de la configuration de la cible ZAP.
- Comparaison des résultats avant et après correction.
- Préparation de l'intégration GitHub Actions.

L'assistant ChatGPT a été utilisé pour le guidage technique et la préparation des commandes. Les tests ont été exécutés et les résultats vérifiés sur ma VM.
