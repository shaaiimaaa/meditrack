import os


class Config:
    # FAILLE F3 (secret exposé) : la clé qui signe les tokens JWT est écrite
    # en dur dans le code. Quiconque lit le dépôt peut fabriquer un token valide.
    JWT_SECRET = "***REMOVED***"

    # Correction F2 : debug désactivé par défaut. Ne l'activer qu'en local,
    # avec MEDITRACK_DEBUG=1 ; jamais dans le cluster.
    DEBUG = os.environ.get("MEDITRACK_DEBUG") == "1"

    DATABASE_URL = os.environ.get(
        "DATABASE_URL", "postgresql+psycopg2://meditrack@localhost:5432/meditrack"
    )
    TOKEN_TTL_MINUTES = int(os.environ.get("TOKEN_TTL_MINUTES", "60"))
