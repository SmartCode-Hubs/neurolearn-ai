"""NeuroLearn AI - an adaptive learning platform inspired by neuroscience (BDTG FutureLab)."""
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, g, render_template, session

from . import auth, db as database, views
from .config import Config, load_secret_key
from .content_loader import seed_content
from .security import apply_security_headers, csrf_token, verify_csrf


def create_app(test_config=None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = load_secret_key(app.config)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    database.init_app(app)
    with app.app_context():
        database.init_db()
        seed_content(database.get_db())

    app.register_blueprint(auth.bp)
    app.register_blueprint(views.bp)

    @app.before_request
    def load_user():
        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            g.user = database.get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if g.user is None:
                session.clear()
        verify_csrf()

    app.after_request(apply_security_headers)

    @app.context_processor
    def inject_globals():
        due = 0
        if g.get("user"):
            due = database.get_db().execute(
                "SELECT COUNT(*) FROM revisions WHERE user_id = ? AND status = 'pending' AND due_date <= ?",
                (g.user["id"], datetime.now(timezone.utc).date().isoformat())).fetchone()[0]
        return {"csrf_token": csrf_token, "current_user": g.get("user"), "due_count": due}

    @app.template_filter("dt")
    def format_datetime(value):
        try:
            return datetime.fromisoformat(value).strftime("%d %b %Y, %H:%M")
        except (TypeError, ValueError):
            return value or ""

    @app.template_filter("date")
    def format_date(value):
        try:
            return datetime.fromisoformat(value).strftime("%d %b %Y")
        except (TypeError, ValueError):
            return value or ""

    @app.template_filter("paragraphs")
    def paragraphs(value):
        return [p for p in (value or "").split("\n") if p.strip()]

    def _error(code, title, message):
        def handler(_e):
            return render_template("error.html", code=code, title=title, message=message), code
        return handler

    app.register_error_handler(400, lambda e: (render_template(
        "error.html", code=400, title="Request not accepted",
        message=getattr(e, "description", "The request could not be processed.")), 400))
    app.register_error_handler(404, _error(404, "Page not found", "We could not find the page you were looking for."))
    app.register_error_handler(405, _error(405, "Method not allowed", "That action is not allowed on this page."))
    app.register_error_handler(413, _error(413, "Request too large", "The submitted data was too large."))
    app.register_error_handler(500, _error(500, "Something went wrong", "An unexpected error occurred. Please try again."))
    return app
