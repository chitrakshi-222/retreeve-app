"""Small helpers shared by all models."""
import uuid
from datetime import datetime, timezone


def new_id() -> str:
    return uuid.uuid4().hex


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt):
    """SQLite returns naive datetimes; PostgreSQL returns aware ones. Make both UTC-aware."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def iso(dt):
    d = as_utc(dt)
    return d.isoformat() if d else None
