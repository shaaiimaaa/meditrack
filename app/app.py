import json, logging, os, sqlite3, uuid
from flask import Flask, request, jsonify, g, abort, has_request_context
from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST

app = Flask(__name__)
DB_PATH = os.environ.get("DB_PATH", "/tmp/meditrack.db")

# Comptes de TEST uniquement (aucun vrai secret)
USERS = {
    "alice":  {"id": 1, "pwd": "alice-test", "role": "patient"},
    "bob":    {"id": 2, "pwd": "bob-test",   "role": "patient"},
    "carla":  {"id": 3, "pwd": "carla-test", "role": "patient"},
    "drdupont": {"id": 4, "pwd": "doc-test", "role": "doctor"},
}
TOKENS = {}  # token -> username

# ---------- Journaux JSON ----------
class JsonFormatter(logging.Formatter):
    def format(self, r):
        d = {"level": r.levelname, "msg": r.getMessage(),
             "event": getattr(r, "event", None), "status": getattr(r, "status", None)}
        if has_request_context():
            d.update({"correlation_id": g.get("cid"), "user": g.get("username", "anonymous"),
                      "role": g.get("role"), "route": request.path[:200],
                      "method": request.method, "query": request.query_string.decode()[:200]})
        return json.dumps(d)

handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
log = logging.getLogger("meditrack")
log.addHandler(handler)
log.setLevel(logging.INFO)

# ---------- Métriques ----------
LOGIN_FAILURES = Counter("app_login_failures_total", "Echecs de connexion")
HTTP_RESP = Counter("app_http_responses_total", "Reponses HTTP", ["status", "route", "method"])

# ---------- Base de données ----------
def db():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    c = db()
    c.executescript("""
    DROP TABLE IF EXISTS records;
    CREATE TABLE records (id INTEGER PRIMARY KEY, owner_id INTEGER, diagnosis TEXT);
    INSERT INTO records VALUES (1,1,'Dossier test alice'),(2,2,'Dossier test bob'),(3,3,'Dossier test carla');
    """)
    c.commit()

# ---------- Cycle de requête ----------
@app.before_request
def before():
    g.cid = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    name = TOKENS.get(token)
    g.username = name or "anonymous"
    g.user_id = USERS[name]["id"] if name else None
    g.role = USERS[name]["role"] if name else None

@app.after_request
def after(resp):
    route = request.url_rule.rule if request.url_rule else "unknown"
    HTTP_RESP.labels(str(resp.status_code), route, request.method).inc()
    resp.headers["X-Correlation-ID"] = g.get("cid", "")
    if request.path != "/metrics":
        ev = {401: "unauthorized", 403: "access_denied"}.get(resp.status_code, "request")
        log.info("request", extra={"status": resp.status_code, "event": ev})
    return resp

# ---------- Routes ----------
@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    u = USERS.get(data.get("user"))
    if not u or u["pwd"] != data.get("pwd"):
        LOGIN_FAILURES.inc()
        log.warning("login_failed", extra={"status": 401, "event": "login_failed"})
        return jsonify(error="invalid credentials"), 401
    token = str(uuid.uuid4())
    TOKENS[token] = data["user"]
    return jsonify(token=token)


@app.get("/records/<int:record_id>")
def get_record(record_id):
    if g.user_id is None:
        abort(401)
    rec = db().execute("SELECT * FROM records WHERE id=?", (record_id,)).fetchone()
    if rec is None:
        abort(404)
    if rec["owner_id"] != g.user_id and g.role not in ("doctor", "admin"):
        abort(403)
    return jsonify(dict(rec)) 


@app.get("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}

if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=8080)
