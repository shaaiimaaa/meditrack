"""Tests de l'application, y compris les tests de sécurité.

Sur la version vulnérable, les tests marqués « sécurité » échouent : c'est voulu.
Ils passent une fois les failles corrigées.
Prérequis : une base PostgreSQL vide accessible via DATABASE_URL, et SEED_PASSWORD.
"""
import os
import secrets

import pytest
from sqlalchemy import create_engine, text

from app import create_app
from app.seed import init_db

DB_URL = os.environ["DATABASE_URL"]
PASSWORD = os.environ["SEED_PASSWORD"]


@pytest.fixture(scope="session")
def client():
    engine = create_engine(DB_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS rendezvous, users, patients CASCADE"))
    init_db(DB_URL)
    app = create_app({"DATABASE_URL": DB_URL, "TESTING": True,
                      "JWT_SECRET": os.environ.get("JWT_SECRET") or secrets.token_urlsafe(48)})
    return app.test_client()


def token(client, username):
    response = client.post("/api/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.get_json()
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_login_refuse_mauvais_mot_de_passe(client):
    assert client.post("/api/login", json={"username": "dr.haddad", "password": "faux"}).status_code == 401


def test_sans_token_401(client):
    assert client.get("/api/dossiers/1").status_code == 401


def test_patient_lit_son_dossier(client):
    response = client.get("/api/dossiers/1", headers=token(client, "amine.bs"))
    assert response.status_code == 200
    assert response.get_json()["nom"] == "Ben Salah"


def test_secretaire_ne_lit_pas_de_dossier_medical(client):
    assert client.get("/api/dossiers/1", headers=token(client, "sec.karray")).status_code == 403


def test_recherche_normale(client):
    response = client.get("/api/patients/recherche?nom=Ben", headers=token(client, "dr.haddad"))
    assert [p["nom"] for p in response.get_json()] == ["Ben Salah"]


def test_correlation_id_renvoye(client):
    response = client.get("/health", headers={"X-Request-ID": "test-correlation-123"})
    assert response.headers["X-Request-ID"] == "test-correlation-123"


def test_detection_injection_dans_les_metriques(client):
    client.get("/api/patients/recherche?nom=x' OR '1'='1", headers=token(client, "dr.haddad"))
    metrics = client.get("/metrics").get_data(as_text=True)
    assert 'meditrack_suspected_injection_total{endpoint="/api/patients/recherche"}' in metrics


# --- Tests de sécurité : échouent sur la version vulnérable ---

def test_securite_idor_patient_ne_lit_pas_le_dossier_d_un_autre(client):
    """F5 : le patient 1 ne doit pas lire le dossier du patient 2."""
    assert client.get("/api/dossiers/2", headers=token(client, "amine.bs")).status_code == 403


def test_securite_injection_sql_sans_effet(client):
    """F4 : l'injection ne doit pas renvoyer tous les patients."""
    response = client.get("/api/patients/recherche", query_string={"nom": "' OR 1=1 --"},
                          headers=token(client, "dr.haddad"))
    assert response.status_code == 200
    assert response.get_json() == []


def test_securite_pas_de_trace_dans_les_erreurs(client):
    """F2 : une erreur ne doit pas renvoyer de trace au client."""
    response = client.get("/api/patients/recherche?nom='", headers=token(client, "dr.haddad"))
    assert "trace" not in (response.get_json() or {})


def test_securite_en_tetes(client):
    """F2 : en-têtes de sécurité présents, pas de CORS ouvert."""
    response = client.get("/health")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("Access-Control-Allow-Origin") is None


def test_securite_demarrage_refuse_sans_cle():
    """F3 : sans clé fournie à l'exécution, l'application refuse de démarrer."""
    with pytest.raises(RuntimeError):
        create_app({"DATABASE_URL": DB_URL, "JWT_SECRET": ""})


def test_securite_cle_jwt_fournie_a_l_execution():
    """F3 : la clé JWT ne doit pas être écrite dans le code."""
    source = open(os.path.join(os.path.dirname(__file__), "..", "app", "config.py"), encoding="utf-8").read()
    assert 'JWT_SECRET = "' not in source
