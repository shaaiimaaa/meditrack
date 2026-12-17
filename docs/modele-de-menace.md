# Modèle de menace de MediTrack (STRIDE)

## Périmètre et actifs

- **Actifs à protéger :** dossiers médicaux (antécédents, diagnostics, ordonnances), identités des patients, comptes et empreintes de mots de passe, clé de signature des tokens, mot de passe de la base.
- **Acteurs :** patient, médecin, secrétaire (rôles applicatifs) ; attaquant externe sans compte ; attaquant interne disposant d'un compte patient ; développeur (accès au dépôt).
- **Frontières de confiance :** Internet → API (HTTP) ; API → PostgreSQL (réseau du cluster) ; dépôt Git → pipeline → image → cluster.

```
 Utilisateur ──HTTP──▶ [ API Flask / gunicorn ] ──SQL──▶ [ PostgreSQL ]
                         │  token JWT signé        ▲
                         │  journaux JSON, /metrics │ seul l'API peut s'y connecter
 Dépôt Git ─▶ Pipeline (SAST, dépendances, image, secrets, IaC) ─▶ Image ─▶ Kubernetes (Kyverno, NetworkPolicies)
```

## Menaces STRIDE et contre-mesures

| STRIDE | Menace sur MediTrack | Faille liée | Contre-mesure en place | Preuve |
| --- | --- | --- | --- | --- |
| **S**poofing (usurpation) | Forger un token médecin avec une clé connue | F3 | Clé aléatoire fournie à l'exécution, rotation, purge de l'historique, démarrage refusé sans clé | `attaques.sh jeton` : 200 avant, 401 après ; Gitleaks propre |
| **S**poofing | Bourrage d'identifiants sur `/api/login` | — | Mots de passe hachés (PBKDF2), métrique et alerte `MeditrackBourrageIdentifiants` | Règle testée par promtool |
| **T**ampering (altération) | Modifier la requête SQL via la recherche | F4 | Requête paramétrée, détection des motifs d'injection | ZAP : 40018 avant, absent après |
| **T**ampering | Image ou dépendance compromise | F1 | Trivy sur dépendances et image, versions figées, images de base hors Docker Hub | Pipeline rouge sur PyJWT 1.7.1 |
| **R**epudiation (répudiation) | Nier avoir consulté un dossier | — | Journaux JSON avec `request_id`, `user_id`, rôle, route et code de réponse | Logs du pod |
| **I**nformation disclosure (fuite) | Lire le dossier d'un autre patient | F5 | Contrôle d'appartenance, refus 403 journalisé, alerte `MeditrackAccesAnormaux` | `attaques.sh idor` : 200 avant, 403 après |
| **I**nformation disclosure | Trace d'erreur révélant la structure SQL | F2 | Debug désactivé, message générique avec `request_id` | ZAP 90022 avant, absent après |
| **I**nformation disclosure | Donnée de santé dans les journaux | — | Chemin journalisé sans query string, aucun corps de requête ni token journalisé | Revue de `observability.py` |
| **D**enial of service (déni de service) | Saturer l'API ou la base | — | Limites CPU/mémoire obligatoires (Kyverno), sondes de santé | Politique `meditrack-durcissement` |
| **E**levation of privilege (élévation) | S'échapper du conteneur ou pivoter dans le cluster | F2 (root) | Non-root, système de fichiers en lecture seule, capabilities supprimées, aucun droit API (pas de token monté), NetworkPolicies en refus par défaut, Kyverno en Enforce | Pod non conforme refusé ; pod quelconque bloqué vers la base |

## Cartographie OWASP Top 10:2025

| Catégorie | Couverture dans MediTrack |
| --- | --- |
| A01 Broken Access Control | F5 corrigée ; rôles vérifiés sur chaque route |
| A02 Security Misconfiguration | F2 corrigée ; durcissement Kubernetes imposé par Kyverno |
| A03 Software Supply Chain Failures | F1 corrigée ; Trivy bloquant ; images de base minimales |
| A04 Cryptographic Failures | F3 corrigée (clé de signature) ; mots de passe hachés |
| A05 Injection | F4 corrigée ; détection à l'exécution |
| A06 Insecure Design | Modèle de menace ci-dessus ; secrétaire sans accès au dossier médical |
| A07 Authentication Failures | Tokens à durée limitée (60 min), alerte de bourrage d'identifiants |
| A08 Software or Data Integrity Failures | Pipeline obligatoire avant fusion, revue par un pair |
| A09 Logging & Alerting Failures | Journaux structurés, métriques et alertes testées |
| A10 Mishandling of Exceptional Conditions | Gestion d'erreur générique (F2), démarrage refusé sans clé |

## Risques résiduels assumés

- Pas de limitation de débit sur `/api/login` (alerte seulement).
- Pas de TLS dans le cluster de démonstration (à placer sur l'Ingress en production).
- La base est éphémère (`emptyDir`) : pas de sauvegarde, acceptable pour la démonstration uniquement.
- Le détecteur d'injection fonctionne par motifs : faux positifs (« O'Brien ») et contournements possibles. Il alerte mais ne bloque pas ; la protection réelle est la requête paramétrée.
