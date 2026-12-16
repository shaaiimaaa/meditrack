import datetime
import functools

import jwt
from flask import current_app, g, jsonify, request

from .observability import record_access_denied


def create_token(user):
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "sub": str(user["id"]),
        "role": user["role"],
        "pid": user["patient_id"],
        "iat": now,
        "exp": now + datetime.timedelta(minutes=current_app.config["TOKEN_TTL_MINUTES"]),
    }
    token = jwt.encode(payload, current_app.config["JWT_SECRET"], algorithm="HS256")
    # PyJWT 1.x renvoie des bytes, PyJWT 2.x une chaîne.
    return token.decode() if isinstance(token, bytes) else token


def _read_token():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        return jwt.decode(header[7:], current_app.config["JWT_SECRET"], algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def require_auth(*roles):
    """Exige un token valide et, si des rôles sont donnés, l'un de ces rôles."""

    def decorator(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            claims = _read_token()
            if claims is None:
                return jsonify(error="authentification requise"), 401
            g.user = {"id": int(claims["sub"]), "role": claims["role"], "patient_id": claims.get("pid")}
            if roles and g.user["role"] not in roles:
                record_access_denied(f"rôle {g.user['role']} non autorisé")
                return jsonify(error="accès refusé"), 403
            return view(*args, **kwargs)

        return wrapper

    return decorator
