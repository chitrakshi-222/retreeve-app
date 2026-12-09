import uuid
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db


def _new_id() -> str:
    return uuid.uuid4().hex


def _utc_now():
    return datetime.now(timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.String(32), primary_key=True, default=_new_id)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utc_now)

    def set_password(self, password: str) -> None:
        # Password is never stored as plain text, only a one-way hash.
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def to_dict(self) -> dict:
        # "$id" key is kept so the existing frontend (user.$id) works unchanged.
        return {
            "$id": self.id,
            "name": self.name,
            "email": self.email,
            "$createdAt": self.created_at.isoformat() if self.created_at else None,
        }
