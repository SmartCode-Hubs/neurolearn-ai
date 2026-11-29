"""Registration, login and logout."""
from datetime import datetime, timezone

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .security import (clear_login_failures, login_blocked, record_login_failure, safe_next_url,
                       validate_email, validate_name, validate_password)

bp = Blueprint("auth", __name__)

# A real hash to compare against when the email is unknown, so timing does not reveal accounts.
_DUMMY_HASH = generate_password_hash("not-a-real-password-1")


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _start_session(user_id: int) -> None:
    session.clear()  # prevents session fixation
    session["user_id"] = user_id
    session.permanent = True


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("main.dashboard"))
    errors, form = {}, {"name": "", "email": ""}
    if request.method == "POST":
        name, e1 = validate_name(request.form.get("name", ""))
        email, e2 = validate_email(request.form.get("email", ""))
        password = request.form.get("password", "")
        e3 = validate_password(password)
        form = {"name": name or request.form.get("name", "")[:60], "email": request.form.get("email", "")[:120]}
        if e1: errors["name"] = e1
        if e2: errors["email"] = e2
        if e3: errors["password"] = e3
        elif password != request.form.get("confirm", ""):
            errors["confirm"] = "The two passwords do not match."
        if not errors:
            db = get_db()
            if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                errors["email"] = "An account with this email already exists. Try signing in."
            else:
                cur = db.execute(
                    "INSERT INTO users (name, email, password_hash, created_at) VALUES (?,?,?,?)",
                    (name, email, generate_password_hash(password), _now()))
                db.commit()
                _start_session(cur.lastrowid)
                flash(f"Welcome to NeuroLearn AI, {name.split()[0]}! Pick a subject to begin.", "success")
                return redirect(url_for("main.subjects"))
    return render_template("register.html", errors=errors, form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.dashboard"))
    error, email_value = None, ""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()[:120]
        password = request.form.get("password") or ""
        email_value = email
        if login_blocked(email):
            error = "Too many failed attempts. Please wait ten minutes and try again."
        else:
            user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            ok = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
            if user and ok:
                clear_login_failures(email)
                _start_session(user["id"])
                flash(f"Welcome back, {user['name'].split()[0]}!", "success")
                return redirect(safe_next_url(request.args.get("next", "")))
            record_login_failure(email)
            error = "Incorrect email or password."
    return render_template("login.html", error=error, email=email_value)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.index"))
