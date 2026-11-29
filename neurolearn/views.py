"""Main application routes."""
import json
import random
from datetime import timedelta

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request,
                   url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import adaptive, services
from .db import get_db
from .security import login_required, validate_name, validate_password

bp = Blueprint("main", __name__)


def _uid() -> int:
    return g.user["id"] if g.user else -1


# ---------------------------------------------------------------- public pages
@bp.route("/")
def index():
    db = get_db()
    stats = {
        "subjects": db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
        "topics": db.execute("SELECT COUNT(*) FROM topics").fetchone()[0],
        "questions": db.execute("SELECT COUNT(*) FROM questions").fetchone()[0],
        "materials": db.execute("SELECT COUNT(*) FROM materials").fetchone()[0],
    }
    subjects = db.execute("SELECT * FROM subjects ORDER BY position").fetchall()
    return render_template("landing.html", stats=stats, subjects=subjects)


@bp.route("/about")
def about():
    return render_template("about.html")


# ---------------------------------------------------------------- learning
@bp.route("/subjects")
@login_required
def subjects():
    rows = get_db().execute(
        "SELECT s.*, COUNT(t.id) AS topic_count, COUNT(p.topic_id) AS attempted, AVG(p.mastery) AS avg_mastery "
        "FROM subjects s JOIN topics t ON t.subject_id = s.id "
        "LEFT JOIN performance p ON p.topic_id = t.id AND p.user_id = ? GROUP BY s.id ORDER BY s.position",
        (_uid(),)).fetchall()
    return render_template("subjects.html", subjects=rows)


@bp.route("/subjects/<slug>")
@login_required
def subject_detail(slug):
    db = get_db()
    subject = db.execute("SELECT * FROM subjects WHERE slug = ?", (slug,)).fetchone()
    if subject is None:
        abort(404)
    topics = db.execute(
        "SELECT t.*, p.mastery, p.band, p.attempts, mp.first_viewed_at, "
        "(SELECT COUNT(*) FROM questions q WHERE q.topic_id = t.id) AS question_count "
        "FROM topics t LEFT JOIN performance p ON p.topic_id = t.id AND p.user_id = ? "
        "LEFT JOIN material_progress mp ON mp.topic_id = t.id AND mp.user_id = ? "
        "WHERE t.subject_id = ? ORDER BY t.position", (_uid(), _uid(), subject["id"])).fetchall()
    return render_template("subject_detail.html", subject=subject, topics=topics, labels=adaptive.BAND_LABELS)


@bp.route("/topics/<int:topic_id>")
@login_required
def topic_page(topic_id):
    db = get_db()
    topic = services.get_topic(db, topic_id)
    if topic is None:
        abort(404)
    services.mark_material_viewed(db, g.user["id"], topic_id)
    materials = db.execute("SELECT * FROM materials WHERE topic_id = ? ORDER BY position", (topic_id,)).fetchall()
    perf = services.get_performance(db, g.user["id"], topic_id)
    prev_t, next_t = services.neighbour_topics(db, topic)
    in_progress = db.execute("SELECT id FROM attempts WHERE user_id=? AND topic_id=? AND status='in_progress'",
                             (g.user["id"], topic_id)).fetchone()
    return render_template(
        "topic.html", topic=topic, materials=materials, perf=perf, prev_t=prev_t, next_t=next_t,
        challenges=json.loads(topic["challenges"]), in_progress=in_progress, labels=adaptive.BAND_LABELS,
        question_count=db.execute("SELECT COUNT(*) FROM questions WHERE topic_id = ?", (topic_id,)).fetchone()[0])


@bp.route("/topics/<int:topic_id>/quiz/start", methods=["POST"])
@login_required
def quiz_start(topic_id):
    db = get_db()
    if services.get_topic(db, topic_id) is None:
        abort(404)
    attempt_id = services.start_attempt(db, g.user["id"], topic_id, current_app.config["QUIZ_LENGTH"])
    return redirect(url_for("main.quiz", attempt_id=attempt_id))


def _own_attempt(attempt_id):
    attempt = get_db().execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
    if attempt is None or attempt["user_id"] != g.user["id"]:
        abort(404)  # 404 (not 403) so other students' attempt ids are not revealed
    return attempt


@bp.route("/quiz/<int:attempt_id>")
@login_required
def quiz(attempt_id):
    db = get_db()
    attempt = _own_attempt(attempt_id)
    if attempt["status"] == "completed":
        return redirect(url_for("main.results", attempt_id=attempt_id))
    topic = services.get_topic(db, attempt["topic_id"])
    rows = db.execute(
        "SELECT aa.position, q.id, q.text, q.options, q.difficulty FROM attempt_answers aa "
        "JOIN questions q ON q.id = aa.question_id WHERE aa.attempt_id = ? ORDER BY aa.position", (attempt_id,)).fetchall()
    questions = []
    for r in rows:
        options = list(enumerate(json.loads(r["options"])))
        random.Random(attempt_id * 1000 + r["id"]).shuffle(options)  # stable shuffle per attempt
        questions.append({"id": r["id"], "text": r["text"], "difficulty": r["difficulty"], "options": options})
    return render_template("quiz.html", attempt=attempt, topic=topic, questions=questions)


@bp.route("/quiz/<int:attempt_id>/submit", methods=["POST"])
@login_required
def quiz_submit(attempt_id):
    attempt = _own_attempt(attempt_id)
    if attempt["status"] == "completed":
        return redirect(url_for("main.results", attempt_id=attempt_id))
    services.submit_attempt(get_db(), attempt_id, g.user["id"], request.form)
    flash("Quiz submitted. Your mastery and recommendations have been updated.", "success")
    return redirect(url_for("main.results", attempt_id=attempt_id))


@bp.route("/quiz/<int:attempt_id>/restart", methods=["POST"])
@login_required
def quiz_restart(attempt_id):
    attempt = _own_attempt(attempt_id)
    if attempt["status"] != "in_progress":
        return redirect(url_for("main.results", attempt_id=attempt_id))
    new_id = services.start_attempt(get_db(), g.user["id"], attempt["topic_id"],
                                    current_app.config["QUIZ_LENGTH"], force_new=True)
    return redirect(url_for("main.quiz", attempt_id=new_id))


@bp.route("/results/<int:attempt_id>")
@login_required
def results(attempt_id):
    db = get_db()
    attempt = _own_attempt(attempt_id)
    if attempt["status"] != "completed":
        return redirect(url_for("main.quiz", attempt_id=attempt_id))
    topic = services.get_topic(db, attempt["topic_id"])
    answers = []
    for r in db.execute(
            "SELECT aa.selected_index, aa.is_correct, q.text, q.options, q.correct_index, q.explanation, "
            "q.difficulty, m.title AS concept FROM attempt_answers aa JOIN questions q ON q.id = aa.question_id "
            "LEFT JOIN materials m ON m.id = q.material_id WHERE aa.attempt_id = ? ORDER BY aa.position", (attempt_id,)):
        answers.append({**dict(r), "options": json.loads(r["options"])})
    recs = db.execute("SELECT * FROM recommendations WHERE attempt_id = ? ORDER BY priority, id", (attempt_id,)).fetchall()
    revision = db.execute("SELECT * FROM revisions WHERE attempt_id = ?", (attempt_id,)).fetchone()
    previous = db.execute(
        "SELECT mastery FROM attempts WHERE user_id=? AND topic_id=? AND status='completed' AND id < ? "
        "ORDER BY id DESC LIMIT 1", (g.user["id"], attempt["topic_id"], attempt_id)).fetchone()
    delta = round(attempt["mastery"] - previous["mastery"], 1) if previous else None
    _, next_t = services.neighbour_topics(db, topic)
    return render_template(
        "results.html", attempt=attempt, topic=topic, answers=answers, recs=recs, revision=revision, delta=delta,
        next_t=next_t, challenges=json.loads(topic["challenges"]), recap=topic["recap"],
        band_label=adaptive.BAND_LABELS[attempt["band"]])


# ---------------------------------------------------------------- dashboard & analytics
@bp.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    data = services.user_overview(db, g.user["id"])
    recs = db.execute(
        "SELECT r.*, t.title AS topic_title FROM recommendations r JOIN topics t ON t.id = r.topic_id "
        "WHERE r.user_id = ? AND r.is_active = 1 ORDER BY r.priority, r.id DESC LIMIT 6", (g.user["id"],)).fetchall()
    revisions = db.execute(
        "SELECT v.*, t.title AS topic_title FROM revisions v JOIN topics t ON t.id = v.topic_id "
        "WHERE v.user_id = ? AND v.status = 'pending' ORDER BY v.due_date LIMIT 4", (g.user["id"],)).fetchall()
    suggested = db.execute(
        "SELECT t.id, t.title, s.name AS subject_name FROM topics t JOIN subjects s ON s.id = t.subject_id "
        "WHERE t.id NOT IN (SELECT topic_id FROM performance WHERE user_id = ?) "
        "ORDER BY s.position, t.position LIMIT 1", (g.user["id"],)).fetchone()
    weakest = min(data["topics"], key=lambda t: t["mastery"]) if data["topics"] else None
    return render_template("dashboard.html", data=data, recs=recs, revisions=revisions, suggested=suggested,
                           weakest=weakest, recent=list(reversed(data["attempts"]))[:5],
                           today=services.utcnow().date().isoformat())


@bp.route("/analytics")
@login_required
def analytics():
    data = services.user_overview(get_db(), g.user["id"])
    return render_template("analytics.html", data=data)


@bp.route("/api/analytics")
@login_required
def api_analytics():
    return jsonify(services.user_overview(get_db(), g.user["id"]))


@bp.route("/revision")
@login_required
def revision():
    db = get_db()
    now = services.utcnow()
    today = now.date().isoformat()
    pending = []
    for r in db.execute(
            "SELECT v.*, t.title AS topic_title, s.name AS subject_name, s.color, p.last_attempt_at, p.mastery, p.band "
            "FROM revisions v JOIN topics t ON t.id = v.topic_id JOIN subjects s ON s.id = t.subject_id "
            "LEFT JOIN performance p ON p.user_id = v.user_id AND p.topic_id = v.topic_id "
            "WHERE v.user_id = ? AND v.status = 'pending' ORDER BY v.due_date", (g.user["id"],)):
        elapsed = (now - services.parse_iso(r["last_attempt_at"])).total_seconds() / 86400
        days_left = (services.parse_iso(r["due_date"] + "T00:00:00").date() - now.date()).days
        pending.append({**dict(r), "retention": round(adaptive.estimated_retention(elapsed, r["interval_days"]) * 100),
                        "days_left": days_left, "is_due": r["due_date"] <= today})
    done = db.execute(
        "SELECT v.*, t.title AS topic_title FROM revisions v JOIN topics t ON t.id = v.topic_id "
        "WHERE v.user_id = ? AND v.status = 'completed' ORDER BY v.completed_at DESC LIMIT 8", (g.user["id"],)).fetchall()
    recs = db.execute(
        "SELECT r.*, t.title AS topic_title FROM recommendations r JOIN topics t ON t.id = r.topic_id "
        "WHERE r.user_id = ? AND r.is_active = 1 ORDER BY r.priority, r.id DESC", (g.user["id"],)).fetchall()
    return render_template("revision.html", pending=pending, done=done, recs=recs)


# ---------------------------------------------------------------- profile
@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    db = get_db()
    errors = {}
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_name":
            name, err = validate_name(request.form.get("name", ""))
            if err:
                errors["name"] = err
            else:
                db.execute("UPDATE users SET name = ? WHERE id = ?", (name, g.user["id"]))
                db.commit()
                flash("Your name has been updated.", "success")
                return redirect(url_for("main.profile"))
        elif action == "change_password":
            current = request.form.get("current_password", "")
            new = request.form.get("new_password", "")
            if not check_password_hash(g.user["password_hash"], current):
                errors["current_password"] = "Your current password is incorrect."
            elif validate_password(new):
                errors["new_password"] = validate_password(new)
            elif new != request.form.get("confirm_password", ""):
                errors["confirm_password"] = "The two passwords do not match."
            else:
                db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new), g.user["id"]))
                db.commit()
                flash("Your password has been changed.", "success")
                return redirect(url_for("main.profile"))
        else:
            abort(400)
    data = services.user_overview(db, g.user["id"])
    return render_template("profile.html", errors=errors, data=data)
