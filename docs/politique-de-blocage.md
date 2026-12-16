# Politique de blocage du pipeline

Projet MediTrack · Responsable : M1 · Fichier du pipeline : `.github/workflows/devsecops.yml`

## Règle générale

Le build échoue dès qu'un contrôle trouve un problème au-dessus de son seuil.
Une pull request vers `main` ne peut pas être fusionnée si un check est rouge
(règle de protection de branche « Require status checks to pass » sur GitHub).

## Seuils par contrôle

| Contrôle | Outil (job) | Casse le build si… | Justification |
| --- | --- | --- | --- |
| Secrets | Gitleaks (`secrets-gitleaks`) | n'importe quel secret détecté, dans tout l'historique | Un secret poussé est compromis dès le push. Un seuil de gravité n'a pas de sens ici. |
| Dépendances | Trivy (`deps-trivy`) | vulnérabilité HIGH ou CRITICAL **avec correctif disponible** | Faille connue + correction possible = action immédiate. Sans correctif, l'équipe ne peut rien changer : on la trace en exception. |
| Image | Trivy (`image-trivy`) | vulnérabilité HIGH ou CRITICAL **avec correctif disponible** | Même logique : l'image embarque aussi les paquets du système de base. |
| Code | Semgrep (`sast-semgrep`) | règle de gravité ERROR | Les règles ERROR visent des failles exploitables (injection, etc.). Les WARNING et INFO ont trop de faux positifs pour bloquer : ils sont revus en pull request. |
| Déploiement | Trivy (`iac-trivy`) | erreur de configuration HIGH ou CRITICAL | Exemples : conteneur root, conteneur privilégié. C'est exactement ce que le durcissement interdit. |

**Pourquoi ne pas bloquer MEDIUM et LOW ?** Le pipeline serait rouge en permanence
et l'équipe finirait par contourner le contrôle. Ces résultats sont listés dans le
rapport et traités par ordre de priorité.

## Exceptions

Une exception n'est tolérée que dans deux cas :

1. aucun correctif n'existe encore ;
2. faux positif démontré (par exemple une valeur de test).

Chaque exception est écrite avec : identifiant, raison, auteur, date d'expiration.

- Dépendances et image : fichier `.trivyignore`, par exemple
  `CVE-2025-12345 exp:2027-01-15  # pas de correctif, M1, revu le 2026-12-17`
- Secrets : fichier `.gitleaksignore` (empreinte du résultat). Jamais d'exception
  pour un vrai secret : il est révoqué puis purgé.
- Code : commentaire `# nosemgrep: <id-de-la-règle>` sur la ligne, avec la raison.

**Échéances :** 14 jours pour une CRITICAL, 30 jours pour une HIGH.
Le projet dure environ 6 semaines : ces délais garantissent que chaque exception
est réexaminée au moins une fois avant la soutenance.

## Ce que ce pipeline ne prouve pas

- Un pipeline vert ne veut pas dire que l'application est sûre.
- L'analyse statique rate les failles de logique métier et de contrôle d'accès
  (accès direct aux objets d'un autre utilisateur).
- Trivy ne connaît que les vulnérabilités déjà publiées.
- Gitleaks ne reconnaît que des formats de secrets connus : un mot de passe
  « maison » peut passer.

## Preuves

Les deux pull requests de test ont été fermées sans fusion ; captures M1-02 à M1-04 dans `preuves/`.

| Test | Job qui échoue | Lien du pipeline |
| --- | --- | --- |
| Pull request contenant un secret de test | `secrets-gitleaks` (et `sast-semgrep`) | [PR #1](https://github.com/shaaiimaaa/meditrack/pull/1) |
| Pull request avec une dépendance critique (PyJWT 1.7.1 : 1 CRITICAL, 5 HIGH) | `deps-trivy` | [PR #2](https://github.com/shaaiimaaa/meditrack/pull/2) |
