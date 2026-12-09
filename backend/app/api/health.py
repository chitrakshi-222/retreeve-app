from flask import Blueprint, jsonify
from sqlalchemy import text

from ..extensions import db

bp = Blueprint("health", __name__)


@bp.get("/health")
def health():
    """Tells Render (and us) that the server is alive. Never exposes secrets."""
    try:
        db.session.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "error"
    status = "ok" if database == "ok" else "degraded"
    return jsonify(status=status, database=database), (200 if database == "ok" else 503)
