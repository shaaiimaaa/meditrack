"""Création du schéma et des données de démonstration (toutes fictives).

Le mot de passe des comptes de test vient de la variable SEED_PASSWORD,
fournie à l'exécution (Secret Kubernetes ou variable locale) : il n'est jamais
écrit dans le dépôt.
"""
import os
import sys
import time

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from werkzeug.security import generate_password_hash

from .config import Config

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS patients (
        id SERIAL PRIMARY KEY,
        nom TEXT NOT NULL,
        prenom TEXT NOT NULL,
        date_naissance DATE NOT NULL,
        antecedents TEXT,
        diagnostic TEXT,
        ordonnance TEXT)""",
    """CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('patient', 'medecin', 'secretaire')),
        patient_id INTEGER REFERENCES patients(id))""",
    """CREATE TABLE IF NOT EXISTS rendezvous (
        id SERIAL PRIMARY KEY,
        patient_id INTEGER NOT NULL REFERENCES patients(id),
        medecin_id INTEGER NOT NULL REFERENCES users(id),
        date_heure TIMESTAMP NOT NULL,
        motif TEXT NOT NULL)""",
]

PATIENTS = [
    ("Ben Salah", "Amine", "1990-03-12", "Asthme léger", "Bronchite aiguë", "Amoxicilline 1 g, 2 fois par jour, 7 jours"),
    ("Trabelsi", "Ines", "1985-11-02", "Hypertension artérielle", "Contrôle tensionnel", "Amlodipine 5 mg, 1 fois par jour"),
    ("Gharbi", "Youssef", "2001-07-21", "Aucun", "Entorse de la cheville", "Repos, glace, paracétamol 1 g si douleur"),
    ("Mansour", "Leila", "1978-01-30", "Diabète de type 2", "Suivi glycémique", "Metformine 850 mg, 2 fois par jour"),
]

# (identifiant, rôle, numéro du patient lié)
USERS = [
    ("amine.bs", "patient", 1),
    ("ines.t", "patient", 2),
    ("youssef.g", "patient", 3),
    ("leila.m", "patient", 4),
    ("dr.haddad", "medecin", None),
    ("sec.karray", "secretaire", None),
]


def _wait_for_db(engine, attempts=30):
    for attempt in range(1, attempts + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except OperationalError:
            print(f'{{"level": "INFO", "event": "db.wait", "msg": "base indisponible, essai {attempt}"}}', flush=True)
            time.sleep(2)
    sys.exit("La base de données ne répond pas.")


def init_db(url=None):
    engine = create_engine(url or Config.DATABASE_URL)
    _wait_for_db(engine)
    with engine.begin() as conn:
        # Verrou pour qu'un seul réplica crée le schéma et les données.
        conn.execute(text("SELECT pg_advisory_xact_lock(424242)"))
        for statement in SCHEMA:
            conn.execute(text(statement))
        if conn.execute(text("SELECT count(*) FROM users")).scalar() > 0:
            return
        password = os.environ.get("SEED_PASSWORD")
        if not password:
            sys.exit("SEED_PASSWORD manquant : impossible de créer les comptes de test.")
        for nom, prenom, naissance, antecedents, diagnostic, ordonnance in PATIENTS:
            conn.execute(
                text("INSERT INTO patients (nom, prenom, date_naissance, antecedents, diagnostic, ordonnance) "
                     "VALUES (:n, :p, :d, :a, :dg, :o)"),
                {"n": nom, "p": prenom, "d": naissance, "a": antecedents, "dg": diagnostic, "o": ordonnance},
            )
        hashed = generate_password_hash(password)
        for username, role, patient_id in USERS:
            conn.execute(
                text("INSERT INTO users (username, password_hash, role, patient_id) VALUES (:u, :h, :r, :p)"),
                {"u": username, "h": hashed, "r": role, "p": patient_id},
            )
        medecin = conn.execute(text("SELECT id FROM users WHERE username = 'dr.haddad'")).scalar_one()
        for patient_id, quand, motif in [
            (1, "2026-12-18 09:00", "Suivi bronchite"),
            (2, "2026-12-18 10:30", "Contrôle tension"),
            (4, "2026-12-19 14:00", "Bilan glycémie"),
        ]:
            conn.execute(
                text("INSERT INTO rendezvous (patient_id, medecin_id, date_heure, motif) VALUES (:p, :m, :d, :mo)"),
                {"p": patient_id, "m": medecin, "d": quand, "mo": motif},
            )


if __name__ == "__main__":
    init_db()
