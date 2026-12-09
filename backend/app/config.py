"""Configuration: all settings come from environment variables (never hardcode secrets)."""
import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

IS_PRODUCTION = os.getenv("FLASK_ENV") == "production"


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        if IS_PRODUCTION:
            raise RuntimeError("DATABASE_URL must be set in production.")
        # Local development only. Production always uses PostgreSQL.
        return "sqlite:///dev.db"
    # Render gives "postgres://..." but SQLAlchemy needs "postgresql://..."
    # Always use the psycopg2 driver (the one in requirements.txt), whatever form the provider gives
    for prefix in ("postgres://", "postgresql+psycopg://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg2://" + url[len(prefix):]
            break
    return url


def _secret_key() -> str:
    key = os.getenv("SECRET_KEY", "").strip()
    if not key:
        if IS_PRODUCTION:
            raise RuntimeError("SECRET_KEY must be set in production.")
        return "dev-only-change-me"
    return key


class Config:
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Free cloud databases go to sleep and close idle connections: check a connection before using it.
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}
    FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB upload limit

    # AI provider settings (secrets come from environment variables only)
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini")
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
    EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
    EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "768"))

    # Login cookie settings
    SESSION_COOKIE_HTTPONLY = True      # JavaScript cannot read the cookie (safer)
    SESSION_COOKIE_SAMESITE = "Lax"     # blocks cookie on cross-site POST requests
    SESSION_COOKIE_SECURE = IS_PRODUCTION  # HTTPS only in production
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    LLM_PROVIDER = "fake"  # tests never call the real AI service
