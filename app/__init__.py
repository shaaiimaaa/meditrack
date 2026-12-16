"""MediTrack : rendez-vous et dossiers patients.

Projet DevSecOps (TEK-UP, ING-5-SSIR). Toutes les données sont fictives.
"""
from flask import Flask

from .config import Config
from .db import init_engine
from .observability import init_observability
from .routes import api


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    if len(app.config.get("JWT_SECRET") or "") < 32:
        raise RuntimeError("JWT_SECRET absent ou trop court (32 caractères minimum) : démarrage refusé.")
    init_engine(app)
    init_observability(app)
    app.register_blueprint(api)
    return app
