from functools import wraps

from flask import g, jsonify, session

from ..extensions import db
from ..models.user import User


def current_user():
    """Return the logged-in User (from the session cookie) or None."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    return db.session.get(User, user_id)


def login_required(fn):
    """Put this above any route that must only work for logged-in users."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return jsonify(error="Please sign in to continue."), 401
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def owned_or_404(model, object_id):
    """Fetch a record that belongs to the logged-in user, or answer 404.

    Ownership is ALWAYS checked here in the backend (never trust the frontend).
    A 404 (not 403) is used so strangers cannot learn that someone else's record exists.
    """
    from flask import abort

    obj = model.query.filter_by(id=object_id, user_id=g.current_user.id).first()
    if obj is None:
        abort(404)
    return obj
