"""Point d'entrée du conteneur : prépare la base, puis lance gunicorn."""
import sys

from .seed import init_db


def main():
    init_db()
    # Un seul processus (plusieurs threads) pour que les métriques Prometheus restent cohérentes.
    sys.argv = [
        "gunicorn",
        "--bind", "0.0.0.0:8080",
        "--workers", "1",
        "--threads", "4",
        "--worker-tmp-dir", "/tmp",
        "app.wsgi:app",
    ]
    from gunicorn.app.wsgiapp import run

    run()


if __name__ == "__main__":
    main()
