# Failles initiales de MediTrack (documentées AVANT correction)

Branche de référence : `vulnerable`. Cartographie : **OWASP Top 10:2025**.
Toutes les données sont fictives ; les attaques ne visent que notre propre instance.

| ID | Faille | OWASP Top 10:2025 | Responsable | Détectée par |
| --- | --- | --- | --- | --- |
| F1 | Dépendance vulnérable (PyJWT 1.7.1) | A03 Software Supply Chain Failures | M1 | Trivy (`deps-trivy`) |
| F2 | Mauvaise configuration (debug, trace, CORS, image root) | A02 Security Misconfiguration, A10 Mishandling of Exceptional Conditions | M2 | ZAP, Trivy config, tests |
| F3 | Clé de signature JWT écrite dans le code | A04 Cryptographic Failures, A07 Authentication Failures | M3 | Gitleaks, Semgrep |
| F4 | Injection SQL dans la recherche de patients | A05 Injection | M3 | ZAP, détection à l'exécution |
| F5 | Accès direct au dossier d'un autre patient (IDOR) | A01 Broken Access Control | M4 | Tests, alerte « accès refusés » après correction |

---

## F1 — Dépendance vulnérable

- **Emplacement :** `requirements.txt`, ligne `PyJWT==1.7.1`.
- **Cause :** version ancienne de la bibliothèque qui signe et vérifie les tokens. Trivy y trouve 6 vulnérabilités (1 CRITICAL, 5 HIGH), toutes corrigées dans des versions plus récentes (dont CVE-2022-29217, confusion de clés).
- **Impact :** la vérification des tokens repose sur un code dont des contournements d'authentification sont publics. Si l'application ou une évolution future utilise les fonctions touchées, un attaquant peut se faire passer pour un autre utilisateur.
- **Exploitation en démo :** pas d'exploit direct ici (les fonctions touchées concernent les clés asymétriques) : la démonstration est la détection par le pipeline, qui refuse la fusion.
- **Correction prévue :** passer à la dernière version 2.x, adapter le code.

## F2 — Mauvaise configuration

- **Emplacements :** `app/config.py` (`DEBUG = True`), `app/routes.py` (gestion d'erreur qui renvoie `trace`, en-tête `Access-Control-Allow-Origin: *`, aucun en-tête de sécurité), `Dockerfile` (aucune instruction `USER` : l'image tourne en root).
- **Cause :** réglages de développement laissés en production.
- **Impact :** une simple apostrophe dans la recherche fait renvoyer la trace Python avec la requête SQL : l'attaquant voit la structure de la base, ce qui facilite l'injection (F4). Le CORS ouvert permet à n'importe quel site d'appeler l'API depuis le navigateur d'un utilisateur. Un conteneur root aggrave toute compromission.
- **Exploitation en démo :** `curl -G $BASE/api/patients/recherche --data-urlencode "nom='"` avec un token médecin : la réponse contient `trace`.
- **Correction prévue :** debug désactivé par défaut, message d'erreur générique avec `request_id`, en-têtes de sécurité, pas de CORS, `USER 65532` dans l'image.

## F3 — Secret exposé

- **Emplacement :** `app/config.py`, `JWT_SECRET = "…"`.
- **Cause :** la clé de signature des tokens est écrite dans le code, donc dans l'historique Git.
- **Impact :** quiconque lit le dépôt peut fabriquer un token valide avec n'importe quel rôle (par exemple médecin) et lire tous les dossiers médicaux.
- **Exploitation en démo :** `CLE_PUBLIEE=<clé lue dans le dépôt> scripts/attaques.sh jeton` → le token forgé est accepté (HTTP 200).
- **Correction prévue :** procédure « révoquer d'abord, purger ensuite » : nouvelle clé aléatoire fournie à l'exécution par un Secret Kubernetes (l'ancienne ne vaut plus rien), puis purge de l'historique avec `git filter-repo`, puis vérification Gitleaks sur tout l'historique.

## F4 — Injection SQL

- **Emplacement :** `app/routes.py`, fonction `recherche` : `f"... WHERE nom ILIKE '%{nom}%' ..."`.
- **Cause :** la saisie de l'utilisateur est collée dans la requête SQL au lieu d'être passée en paramètre.
- **Impact :** lecture de toute la table des patients, et potentiellement des autres tables (comptes, empreintes de mots de passe) via `UNION`.
- **Exploitation en démo :** `scripts/attaques.sh injection` → la recherche `' OR 1=1 --` renvoie tous les patients.
- **Correction prévue :** requête paramétrée (`:motif`).

## F5 — Contrôle d'accès défaillant (IDOR)

- **Emplacement :** `app/routes.py`, fonction `dossier`.
- **Cause :** le rôle est vérifié, mais pas que le dossier demandé appartient au patient connecté.
- **Impact :** un patient lit le dossier médical de n'importe quel autre patient en changeant le numéro dans l'URL (`/api/dossiers/2`).
- **Exploitation en démo :** `scripts/attaques.sh idor` → HTTP 200 avec le dossier d'Ines Trabelsi pour le compte d'Amine.
- **Correction prévue :** vérifier `patient_id`, refuser avec 403, journaliser `security.access_denied` et compter la métrique `meditrack_access_denied_total`.
