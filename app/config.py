import os


class Config:
    # Correction F3 : la clé JWT est fournie à l'exécution (Secret Kubernetes ou
    # variable locale), jamais écrite dans le code. L'ancienne clé a été révoquée.
    JWT_SECRET = os.environ.get("JWT_SECRET", "")

    # Correction F2 : debug désactivé par défaut. Ne l'activer qu'en local,
    # avec MEDITRACK_DEBUG=1 ; jamais dans le cluster.
    DEBUG = os.environ.get("MEDITRACK_DEBUG") == "1"

    DATABASE_URL = os.environ.get(
        "DATABASE_URL", "postgresql+psycopg2://meditrack@localhost:5432/meditrack"
    )
    TOKEN_TTL_MINUTES = int(os.environ.get("TOKEN_TTL_MINUTES", "60"))
