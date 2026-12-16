import os


class Config:
    # FAILLE F3 (secret exposé) : la clé qui signe les tokens JWT est écrite
    # en dur dans le code. Quiconque lit le dépôt peut fabriquer un token valide.
    JWT_SECRET = "***REMOVED***"

    # FAILLE F2 (mauvaise configuration) : mode debug activé en dur.
    # En cas d'erreur, la trace Python complète est renvoyée au client.
    DEBUG = True

    DATABASE_URL = os.environ.get(
        "DATABASE_URL", "postgresql+psycopg2://meditrack@localhost:5432/meditrack"
    )
    TOKEN_TTL_MINUTES = int(os.environ.get("TOKEN_TTL_MINUTES", "60"))
