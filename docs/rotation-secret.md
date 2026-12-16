# Faille F3 : « révoquer d'abord, purger ensuite »

Secret exposé volontairement : la clé de signature des tokens JWT, écrite dans
`app/config.py` dans la version vulnérable. **La valeur de la clé n'est jamais
recopiée dans ce document**, ni dans aucun autre fichier du dépôt.

## Pourquoi cet ordre

Supprimer la clé de l'historique ne suffit pas : elle a déjà pu être copiée
(clones, forks, caches, PR fermées, journaux). Tant qu'elle est encore acceptée
par l'application, n'importe qui peut forger un token. On rend donc la clé
**inutile d'abord** (rotation), et on nettoie l'historique **ensuite**.

## Chronologie (heures UTC, 16 décembre 2026)

| Heure | Étape | Ce qui a été fait | Résultat |
| --- | --- | --- | --- |
| 20:46:07 | Exploitation | `scripts/attaques.sh jeton` sur la version vulnérable : token « médecin » forgé avec la clé lue dans le dépôt | **HTTP 200** : l'attaque réussit |
| 20:54:36 | **1. Révoquer** | Version corrigée démarrée avec une nouvelle clé aléatoire de 64 caractères (`openssl rand -base64 48`), fournie à l'exécution, jamais écrite | Connexion normale : 200 ; token forgé avec l'ancienne clé : **HTTP 401** |
| 20:55:28 | **2. Purger** | `git filter-repo --replace-text` sur les seuls commits concernés (`docs/politique-de-blocage..vulnerable` et `..feature/meditrack`) : la clé est remplacée par `***REMOVED***` | 0 occurrence dans `main`, `docs/politique-de-blocage`, `vulnerable` et `feature/meditrack` |
| 20:55:48 | Publication | `git push --force-with-lease` des deux branches réécrites | Historique public nettoyé |
| après | **3. Vérifier** | Job `secrets-gitleaks` du pipeline sur tout l'historique | Aucune fuite (voir le run de la PR #4) |

La rotation (20:54) précède bien la purge (20:55).

## Dans le cluster

La clé n'existe que dans le Secret Kubernetes `meditrack-secrets`, généré
aléatoirement par `scripts/create-secrets.sh`. Pour une nouvelle rotation :

```bash
ROTATE=1 scripts/create-secrets.sh   # nouvelle clé + redémarrage : tous les anciens tokens deviennent invalides
```

## Limites

- GitHub peut garder les anciens commits accessibles par leur identifiant pendant un temps (PR fermées, caches). C'est précisément pourquoi la clé a été révoquée avant la purge : même retrouvée, elle ne vaut plus rien.
- La purge réécrit l'historique : chaque membre de l'équipe doit re-cloner le dépôt (ou faire `git fetch` puis `git reset --hard origin/<branche>`).
- Le Secret Kubernetes est encodé en base64, pas chiffré : en production, activer le chiffrement des Secrets au repos ou utiliser un coffre (Vault, Sealed Secrets).
