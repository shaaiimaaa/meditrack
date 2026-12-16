import datetime
import os
import traceback

from flask import Blueprint, current_app, g, jsonify, request, send_from_directory
from sqlalchemy import text
from werkzeug.security import check_password_hash

from .auth import create_token, require_auth
from .db import engine
from .observability import log, record_access_denied, record_login_failure

api = Blueprint("api", __name__)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _row(row):
    data = dict(row)
    for key, value in data.items():
        if isinstance(value, (datetime.date, datetime.datetime)):
            data[key] = value.isoformat()
    return data


SECURITY_HEADERS = {
    # Correction F2 : en-têtes de sécurité, et plus de CORS ouvert
    # (l'API n'est appelée par aucun site tiers).
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


@api.after_app_request
def response_headers(response):
    response.headers.update(SECURITY_HEADERS)
    return response


@api.app_errorhandler(Exception)
def handle_error(exc):
    code = getattr(exc, "code", 500)
    if isinstance(code, int) and code < 500:
        return jsonify(error=getattr(exc, "description", "erreur")), code
    log.error("Erreur interne", exc_info=exc, extra={"request_id": g.get("request_id"), "event": "app.error"})
    if current_app.config["DEBUG"]:
        return jsonify(error=str(exc), trace=traceback.format_exc()), 500
    # Correction F2 : message générique ; le request_id permet de retrouver
    # le détail dans les journaux côté serveur, sans rien révéler au client.
    return jsonify(error="erreur interne", request_id=g.get("request_id")), 500


@api.get("/health")
def health():
    with engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    return jsonify(status="ok")


@api.get("/openapi.yaml")
def openapi():
    return send_from_directory(ROOT, "openapi.yaml", mimetype="application/yaml")


@api.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", ""))
    password = str(data.get("password", ""))
    with engine().connect() as conn:
        user = conn.execute(
            text("SELECT id, password_hash, role, patient_id FROM users WHERE username = :u"),
            {"u": username},
        ).mappings().first()
    if user is None or not check_password_hash(user["password_hash"], password):
        record_login_failure(username)
        return jsonify(error="identifiants invalides"), 401
    return jsonify(token=create_token(user), role=user["role"])


@api.get("/api/me")
@require_auth()
def me():
    return jsonify(g.user)


@api.get("/api/dossiers/<int:dossier_id>")
@require_auth("patient", "medecin")
def dossier(dossier_id):
    # Correction F5 : un patient ne peut lire QUE son propre dossier.
    # Tout refus est journalisé (security.access_denied) et compté dans les métriques.
    if g.user["role"] == "patient" and g.user["patient_id"] != dossier_id:
        record_access_denied("dossier d'un autre patient")
        return jsonify(error="accès refusé"), 403
    with engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, nom, prenom, date_naissance, antecedents, diagnostic, ordonnance "
                "FROM patients WHERE id = :id"
            ),
            {"id": dossier_id},
        ).mappings().first()
    if row is None:
        return jsonify(error="dossier introuvable"), 404
    return jsonify(_row(row))


@api.get("/api/patients/recherche")
@require_auth("medecin", "secretaire")
def recherche():
    nom = request.args.get("nom", "")
    # Correction F4 : requête paramétrée. La saisie n'est plus jamais interprétée
    # comme du SQL ; « ' OR 1=1 -- » est cherché comme un simple texte.
    sql = text(
        "SELECT id, nom, prenom, date_naissance FROM patients "
        "WHERE nom ILIKE :motif ORDER BY nom"
    )
    with engine().connect() as conn:
        rows = conn.execute(sql, {"motif": f"%{nom[:100]}%"}).mappings().all()
    return jsonify([_row(r) for r in rows])


@api.get("/api/rendezvous")
@require_auth()
def rendezvous_liste():
    role = g.user["role"]
    with engine().connect() as conn:
        if role == "patient":
            rows = conn.execute(
                text("SELECT id, patient_id, medecin_id, date_heure, motif FROM rendezvous "
                     "WHERE patient_id = :p ORDER BY date_heure"),
                {"p": g.user["patient_id"]},
            ).mappings().all()
        elif role == "medecin":
            rows = conn.execute(
                text("SELECT id, patient_id, medecin_id, date_heure, motif FROM rendezvous "
                     "WHERE medecin_id = :m ORDER BY date_heure"),
                {"m": g.user["id"]},
            ).mappings().all()
        else:
            rows = conn.execute(
                text("SELECT id, patient_id, medecin_id, date_heure, motif FROM rendezvous "
                     "ORDER BY date_heure")
            ).mappings().all()
    return jsonify([_row(r) for r in rows])


@api.post("/api/rendezvous")
@require_auth("patient", "secretaire")
def rendezvous_creer():
    data = request.get_json(silent=True) or {}
    try:
        patient_id = int(data["patient_id"])
        medecin_id = int(data["medecin_id"])
        date_heure = datetime.datetime.fromisoformat(str(data["date_heure"]))
        motif = str(data["motif"]).strip()[:200]
    except (KeyError, TypeError, ValueError):
        return jsonify(error="champs attendus : patient_id, medecin_id, date_heure (ISO 8601), motif"), 400
    if not motif:
        return jsonify(error="motif vide"), 400
    if g.user["role"] == "patient" and patient_id != g.user["patient_id"]:
        record_access_denied("rendez-vous pour un autre patient")
        return jsonify(error="accès refusé"), 403
    with engine().begin() as conn:
        medecin = conn.execute(text("SELECT 1 FROM users WHERE id = :m AND role = 'medecin'"),
                               {"m": medecin_id}).first()
        patient = conn.execute(text("SELECT 1 FROM patients WHERE id = :p"), {"p": patient_id}).first()
        if medecin is None or patient is None:
            return jsonify(error="patient ou médecin inconnu"), 400
        new_id = conn.execute(
            text("INSERT INTO rendezvous (patient_id, medecin_id, date_heure, motif) "
                 "VALUES (:p, :m, :d, :motif) RETURNING id"),
            {"p": patient_id, "m": medecin_id, "d": date_heure, "motif": motif},
        ).scalar_one()
    return jsonify(id=new_id), 201
