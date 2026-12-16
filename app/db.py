from flask import current_app
from sqlalchemy import create_engine


def init_engine(app):
    app.extensions["db"] = create_engine(
        app.config["DATABASE_URL"], pool_pre_ping=True, pool_size=5, max_overflow=5
    )


def engine():
    return current_app.extensions["db"]
