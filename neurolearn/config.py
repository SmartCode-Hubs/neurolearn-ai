"""Application configuration for NeuroLearn AI."""
import os
import secrets
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class Config:
    DATABASE = os.environ.get("DATABASE_PATH", str(BASE_DIR / "instance" / "neurolearn.db"))
    SECRET_KEY = os.environ.get("SECRET_KEY")  # loaded or generated in create_app()
    SESSION_COOKIE_NAME = "neurolearn_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    MAX_CONTENT_LENGTH = 64 * 1024  # forms only; reject anything large
    QUIZ_LENGTH = 5
    LOGIN_MAX_FAILURES = 5
    LOGIN_WINDOW_SECONDS = 600
    APP_ENV = os.environ.get("APP_ENV", "development")
    TESTING = False


def load_secret_key(app_config) -> str:
    """Use SECRET_KEY from the environment; otherwise create one and keep it on disk.

    In production (APP_ENV=production) a missing SECRET_KEY is a hard error so that
    sessions are never signed with a throw-away or guessable key.
    """
    if app_config.get("APP_ENV") == "production":
        raise RuntimeError("SECRET_KEY must be set when APP_ENV=production")
    key_file = Path(app_config["DATABASE"]).parent / "secret.key"
    if key_file.exists():
        return key_file.read_text().strip()
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32)
    key_file.write_text(key)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return key
