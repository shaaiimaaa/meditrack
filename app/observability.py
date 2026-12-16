"""Journaux structurés (JSON) et métriques de sécurité.

Règles : chaque requête porte un identifiant de corrélation (request_id),
et aucun journal ne contient de mot de passe, de token ou de donnée de santé.
Le chemin est journalisé sans sa query string, qui peut contenir un nom de patient.
"""
import datetime
import json
import logging
import re
import sys
import time
import uuid

from flask import Response, g, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

log = logging.getLogger("meditrack")

REQUESTS = Counter(
    "meditrack_http_requests_total", "Requêtes HTTP traitées", ["method", "endpoint", "status"]
)
LATENCY = Histogram(
    "meditrack_http_request_duration_seconds", "Durée de traitement des requêtes", ["endpoint"]
)
LOGIN_FAILURES = Counter("meditrack_login_failures_total", "Échecs de connexion")
ACCESS_DENIED = Counter(
    "meditrack_access_denied_total", "Accès refusés (403) par contrôle d'accès", ["endpoint"]
)
SUSPECTED_INJECTION = Counter(
    "meditrack_suspected_injection_total",
    "Requêtes dont un paramètre contient un motif d'injection",
    ["endpoint"],
)

# Motifs typiques d'injection SQL ou de script. Limite connue : un nom comme
# « O'Brien » déclenche aussi une détection (faux positif assumé, journalisé seulement).
INJECTION_PATTERN = re.compile(
    r"('|--|;|/\*|\bunion\b|\bselect\b|\bor\b\s+\d+\s*=\s*\d+|\bsleep\s*\(|<\s*script)",
    re.IGNORECASE,
)
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9-]{1,64}$")
LOG_FIELDS = (
    "request_id", "event", "method", "path", "endpoint", "status",
    "duration_ms", "user_id", "role", "ip", "parameter", "reason",
)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "ts": datetime.datetime.fromtimestamp(record.created, datetime.timezone.utc).isoformat(),
            "level": record.levelname,
            "msg": record.getMessage(),
        }
        for field in LOG_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                entry[field] = value
        if record.exc_info:
            entry["exception"] = record.exc_info[0].__name__
        return json.dumps(entry, ensure_ascii=False)


def setup_logging():
    if any(isinstance(h.formatter, JsonFormatter) for h in log.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def endpoint_label():
    return request.url_rule.rule if request.url_rule else "non_route"


def context():
    user = g.get("user") or {}
    return {
        "request_id": g.get("request_id"),
        "endpoint": endpoint_label(),
        "user_id": user.get("id"),
        "role": user.get("role"),
        "ip": request.remote_addr,
    }


def record_access_denied(reason):
    ACCESS_DENIED.labels(endpoint=endpoint_label()).inc()
    log.warning("Accès refusé", extra={**context(), "event": "security.access_denied", "reason": reason})


def record_login_failure(username):
    LOGIN_FAILURES.inc()
    # Le nom d'utilisateur est un identifiant, pas une donnée de santé : il est
    # gardé pour enquêter sur un éventuel bourrage d'identifiants.
    log.warning(
        "Échec de connexion",
        extra={**context(), "event": "auth.login_failed", "reason": f"utilisateur={username[:64]}"},
    )


def _check_injection():
    for name, value in request.args.items():
        if INJECTION_PATTERN.search(value):
            SUSPECTED_INJECTION.labels(endpoint=endpoint_label()).inc()
            log.warning(
                "Motif d'injection détecté dans un paramètre",
                extra={**context(), "event": "security.suspected_injection", "parameter": name},
            )


def init_observability(app):
    setup_logging()

    @app.before_request
    def start_request():
        incoming = request.headers.get("X-Request-ID", "")
        g.request_id = incoming if REQUEST_ID_PATTERN.match(incoming) else str(uuid.uuid4())
        g.started = time.perf_counter()
        _check_injection()

    @app.after_request
    def finish_request(response):
        duration = time.perf_counter() - g.get("started", time.perf_counter())
        endpoint = endpoint_label()
        response.headers["X-Request-ID"] = g.get("request_id", "")
        if endpoint != "/metrics":
            REQUESTS.labels(request.method, endpoint, str(response.status_code)).inc()
            LATENCY.labels(endpoint).observe(duration)
            log.info(
                "Requête traitée",
                extra={
                    **context(),
                    "event": "http.request",
                    "method": request.method,
                    "path": request.path,
                    "status": response.status_code,
                    "duration_ms": round(duration * 1000, 1),
                },
            )
        return response

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
