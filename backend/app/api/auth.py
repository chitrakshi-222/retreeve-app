import re

from flask import Blueprint, jsonify, request, session
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models.user import User
from ..utils.permissions import current_user

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


def _error(message: str, status: int):
    return jsonify(error=message), status


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _start_session(user: User) -> None:
    session.clear()  # drop any old session first
    session["user_id"] = user.id
    session.permanent = True


@bp.post("/signup")
def signup():
    data = _json_body()
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not name or len(name) > 100:
        return _error("Please enter your name (up to 100 characters).", 400)
    if not EMAIL_RE.match(email) or len(email) > 254:
        return _error("Please enter a valid email address.", 400)
    if len(password) < MIN_PASSWORD_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
        return _error(f"Password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters.", 400)

    if User.query.filter_by(email=email).first():
        return _error("An account with this email already exists.", 409)

    user = User(name=name, email=email)
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:  # two signups at the same moment
        db.session.rollback()
        return _error("An account with this email already exists.", 409)

    _start_session(user)  # sign-up also logs the user in
    return jsonify(user=user.to_dict()), 201


@bp.post("/login")
def login():
    data = _json_body()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    user = User.query.filter_by(email=email).first()
    # Same message for "no such email" and "wrong password" (does not leak which emails exist)
    if user is None or not user.check_password(password):
        return _error("Invalid email or password.", 401)

    _start_session(user)
    return jsonify(user=user.to_dict())


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/me")
def me():
    user = current_user()
    if user is None:
        return _error("Not signed in.", 401)
    return jsonify(user=user.to_dict())
