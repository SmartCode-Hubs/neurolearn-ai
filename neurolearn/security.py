"""Security helpers: CSRF protection, login throttling, validation and HTTP headers."""
import hmac
import re
import secrets
import threading
import time
from functools import wraps

from flask import abort, current_app, g, redirect, request, session, url_for, flash

# ---------------- CSRF ----------------
def csrf_token() -> str:
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


def verify_csrf() -> None:
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("_csrf", "")
        if not expected or not hmac.compare_digest(sent, expected):
            abort(400, description="Your session expired or the form was invalid. Please go back and try again.")


# ---------------- Login throttling (in-memory, per process) ----------------
_failures: dict = {}
_lock = threading.Lock()


def _key(email: str) -> str:
    return f"{request.remote_addr}|{email.lower()}"


def login_blocked(email: str) -> bool:
    limit = current_app.config["LOGIN_MAX_FAILURES"]
    window = current_app.config["LOGIN_WINDOW_SECONDS"]
    now = time.time()
    with _lock:
        entries = [t for t in _failures.get(_key(email), []) if now - t < window]
        _failures[_key(email)] = entries
        return len(entries) >= limit


def record_login_failure(email: str) -> None:
    with _lock:
        _failures.setdefault(_key(email), []).append(time.time())


def clear_login_failures(email: str) -> None:
    with _lock:
        _failures.pop(_key(email), None)


def reset_throttle() -> None:  # used by tests
    with _lock:
        _failures.clear()


# ---------------- Access control ----------------
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def safe_next_url(target: str) -> str:
    """Only allow redirects to local paths (prevents open-redirect attacks)."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("main.dashboard")


# ---------------- Validation ----------------
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,59}$")


def validate_name(name: str):
    name = " ".join((name or "").split())
    if not NAME_RE.match(name):
        return None, "Enter your name (2-60 letters; spaces, dots, apostrophes and hyphens are allowed)."
    return name, None


def validate_email(email: str):
    email = (email or "").strip().lower()
    if len(email) > 120 or not EMAIL_RE.match(email):
        return None, "Enter a valid email address."
    return email, None


def validate_password(password: str):
    if len(password or "") < 8 or len(password) > 128:
        return "Password must be between 8 and 128 characters."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    return None


# ---------------- HTTP security headers ----------------
def apply_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'")
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response
