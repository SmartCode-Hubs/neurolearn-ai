"""Database-backed business logic: quizzes, mastery updates, recommendations, revision, analytics."""
import json
import random
from datetime import datetime, timedelta, timezone
from typing import Optional

from . import adaptive


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- lookups
def get_topic(db, topic_id: int):
    return db.execute(
        "SELECT t.*, s.name AS subject_name, s.slug AS subject_slug, s.color AS subject_color, "
        "s.code AS subject_code FROM topics t JOIN subjects s ON s.id = t.subject_id WHERE t.id = ?",
        (topic_id,)).fetchone()


def get_performance(db, user_id: int, topic_id: int):
    return db.execute("SELECT * FROM performance WHERE user_id = ? AND topic_id = ?",
                      (user_id, topic_id)).fetchone()


def neighbour_topics(db, topic):
    """Previous and next topic inside the same subject."""
    prev_t = db.execute("SELECT id, title FROM topics WHERE subject_id = ? AND position < ? "
                        "ORDER BY position DESC LIMIT 1", (topic["subject_id"], topic["position"])).fetchone()
    next_t = db.execute("SELECT id, title FROM topics WHERE subject_id = ? AND position > ? "
                        "ORDER BY position ASC LIMIT 1", (topic["subject_id"], topic["position"])).fetchone()
    return prev_t, next_t


def next_topic_overall(db, topic):
    """Next topic in this subject, otherwise the first topic of the next subject."""
    _, nxt = neighbour_topics(db, topic)
    if nxt:
        return nxt
    subj_pos = db.execute("SELECT position FROM subjects WHERE id = ?", (topic["subject_id"],)).fetchone()["position"]
    return db.execute(
        "SELECT t.id, t.title FROM topics t JOIN subjects s ON s.id = t.subject_id "
        "WHERE s.position > ? ORDER BY s.position, t.position LIMIT 1", (subj_pos,)).fetchone()


def mark_material_viewed(db, user_id: int, topic_id: int, now: Optional[datetime] = None) -> None:
    stamp = iso(now or utcnow())
    db.execute(
        "INSERT INTO material_progress (user_id, topic_id, first_viewed_at, last_viewed_at) VALUES (?,?,?,?) "
        "ON CONFLICT(user_id, topic_id) DO UPDATE SET last_viewed_at = excluded.last_viewed_at",
        (user_id, topic_id, stamp, stamp))
    db.commit()


# ---------------------------------------------------------------- quiz lifecycle
def start_attempt(db, user_id: int, topic_id: int, length: int, rng: Optional[random.Random] = None,
                  force_new: bool = False, now: Optional[datetime] = None) -> int:
    """Create (or resume) an in-progress quiz whose difficulty mix adapts to the student's band."""
    existing = db.execute("SELECT id FROM attempts WHERE user_id = ? AND topic_id = ? AND status = 'in_progress'",
                          (user_id, topic_id)).fetchone()
    if existing and not force_new:
        return existing["id"]
    if existing:
        db.execute("DELETE FROM attempts WHERE id = ?", (existing["id"],))
    perf = get_performance(db, user_id, topic_id)
    band = perf["band"] if perf else None
    pool = [dict(r) for r in db.execute("SELECT id, difficulty FROM questions WHERE topic_id = ?", (topic_id,))]
    chosen = adaptive.select_questions(pool, band, length, rng)
    cur = db.execute("INSERT INTO attempts (user_id, topic_id, status, total, started_at) VALUES (?,?,?,?,?)",
                     (user_id, topic_id, "in_progress", len(chosen), iso(now or utcnow())))
    attempt_id = cur.lastrowid
    for position, q in enumerate(chosen):
        db.execute("INSERT INTO attempt_answers (attempt_id, question_id, position) VALUES (?,?,?)",
                   (attempt_id, q["id"], position))
    db.commit()
    return attempt_id


def submit_attempt(db, attempt_id: int, user_id: int, form, now: Optional[datetime] = None) -> Optional[int]:
    """Score a quiz, update mastery, create recommendations and schedule revision.

    Returns the attempt id, or None if the attempt is not this user's open quiz.
    """
    now = now or utcnow()
    attempt = db.execute("SELECT * FROM attempts WHERE id = ? AND user_id = ? AND status = 'in_progress'",
                         (attempt_id, user_id)).fetchone()
    if attempt is None:
        return None
    rows = db.execute(
        "SELECT aa.id, aa.question_id, q.correct_index, q.material_id FROM attempt_answers aa "
        "JOIN questions q ON q.id = aa.question_id WHERE aa.attempt_id = ? ORDER BY aa.position",
        (attempt_id,)).fetchall()
    correct, wrong_materials = 0, []
    for r in rows:
        raw = form.get(f"q{r['question_id']}")
        try:
            selected = int(raw)
            if not 0 <= selected <= 3:
                selected = None
        except (TypeError, ValueError):
            selected = None
        is_correct = 1 if selected == r["correct_index"] else 0
        correct += is_correct
        if not is_correct and r["material_id"]:
            wrong_materials.append(r["material_id"])
        db.execute("UPDATE attempt_answers SET selected_index = ?, is_correct = ? WHERE id = ?",
                   (selected, is_correct, r["id"]))
    total = len(rows)
    accuracy = correct / total if total else 0.0
    db.execute("UPDATE attempts SET status='completed', correct=?, accuracy=?, completed_at=? WHERE id=?",
               (correct, accuracy, iso(now), attempt_id))

    topic_id = attempt["topic_id"]
    scores = [r["accuracy"] for r in db.execute(
        "SELECT accuracy FROM attempts WHERE user_id=? AND topic_id=? AND status='completed' "
        "ORDER BY completed_at, id", (user_id, topic_id))]
    res = adaptive.compute_mastery(scores)
    interval = adaptive.revision_interval(res.band, res.trend, res.attempts)

    db.execute(
        "INSERT INTO performance (user_id, topic_id, mastery, recent_accuracy, historical_accuracy, consistency, "
        "trend, attempts, band, interval_days, last_attempt_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(user_id, topic_id) DO UPDATE SET mastery=excluded.mastery, "
        "recent_accuracy=excluded.recent_accuracy, historical_accuracy=excluded.historical_accuracy, "
        "consistency=excluded.consistency, trend=excluded.trend, attempts=excluded.attempts, band=excluded.band, "
        "interval_days=excluded.interval_days, last_attempt_at=excluded.last_attempt_at",
        (user_id, topic_id, res.mastery, res.recent_accuracy, res.historical_accuracy, res.consistency,
         res.trend, res.attempts, res.band, interval, iso(now)))
    db.execute(
        "UPDATE attempts SET mastery=?, band=?, recent_accuracy=?, historical_accuracy=?, consistency=?, "
        "trend=?, attempt_number=? WHERE id=?",
        (res.mastery, res.band, res.recent_accuracy, res.historical_accuracy, res.consistency, res.trend,
         res.attempts, attempt_id))

    # Personalised recommendations from the actual result
    topic = get_topic(db, topic_id)
    missed = []
    if wrong_materials:
        marks = ",".join("?" * len(set(wrong_materials)))
        missed = [m["title"] for m in db.execute(
            f"SELECT title FROM materials WHERE id IN ({marks}) ORDER BY position", tuple(set(wrong_materials)))]
    nxt = next_topic_overall(db, topic)
    recs = adaptive.build_recommendations(topic["title"], res, accuracy, missed, nxt["title"] if nxt else None, interval)
    db.execute("UPDATE recommendations SET is_active = 0 WHERE user_id = ? AND topic_id = ?", (user_id, topic_id))
    for rec in recs:
        db.execute("INSERT INTO recommendations (user_id, topic_id, attempt_id, kind, title, detail, priority, "
                   "is_active, created_at) VALUES (?,?,?,?,?,?,?,1,?)",
                   (user_id, topic_id, attempt_id, rec.kind, rec.title, rec.detail, rec.priority, iso(now)))

    # Spaced revision: close pending reminders for this topic and schedule the next one
    db.execute("UPDATE revisions SET status='completed', completed_at=? WHERE user_id=? AND topic_id=? AND status='pending'",
               (iso(now), user_id, topic_id))
    due = (now + timedelta(days=interval)).date().isoformat()
    reason = f"{res.band_label} (mastery {res.mastery:.0f}%): revise in {interval} day{'s' if interval != 1 else ''}."
    db.execute("INSERT INTO revisions (user_id, topic_id, attempt_id, due_date, interval_days, reason, status, created_at) "
               "VALUES (?,?,?,?,?,?, 'pending', ?)",
               (user_id, topic_id, attempt_id, due, interval, reason, iso(now)))
    db.commit()
    return attempt_id


# ---------------------------------------------------------------- analytics
def user_overview(db, user_id: int, now: Optional[datetime] = None) -> dict:
    """Everything the dashboard and analytics pages need, computed from stored results."""
    now = now or utcnow()
    topics = []
    for r in db.execute(
            "SELECT p.*, t.title, t.id AS tid, s.name AS subject, s.color, s.code FROM performance p "
            "JOIN topics t ON t.id = p.topic_id JOIN subjects s ON s.id = t.subject_id "
            "WHERE p.user_id = ? ORDER BY s.position, t.position", (user_id,)):
        elapsed = (now - parse_iso(r["last_attempt_at"])).total_seconds() / 86400
        topics.append({
            "topic_id": r["tid"], "topic": r["title"], "subject": r["subject"], "color": r["color"],
            "code": r["code"], "mastery": r["mastery"], "band": r["band"],
            "band_label": adaptive.BAND_LABELS[r["band"]], "attempts": r["attempts"],
            "recent": round(r["recent_accuracy"] * 100, 1), "historical": round(r["historical_accuracy"] * 100, 1),
            "consistency": round(r["consistency"] * 100, 1), "trend": r["trend"],
            "interval_days": r["interval_days"], "last_attempt_at": r["last_attempt_at"],
            "retention": round(adaptive.estimated_retention(elapsed, r["interval_days"]) * 100, 1),
        })
    attempts = [{
        "attempt_id": r["id"], "topic": r["title"], "subject": r["subject"], "accuracy": round(r["accuracy"] * 100),
        "correct": r["correct"], "total": r["total"], "mastery": r["mastery"], "band": r["band"],
        "completed_at": r["completed_at"],
    } for r in db.execute(
        "SELECT a.*, t.title, s.name AS subject FROM attempts a JOIN topics t ON t.id = a.topic_id "
        "JOIN subjects s ON s.id = t.subject_id WHERE a.user_id = ? AND a.status = 'completed' "
        "ORDER BY a.completed_at, a.id", (user_id,))]
    subjects = [{
        "subject": r["name"], "color": r["color"], "topics_total": r["total"], "topics_attempted": r["attempted"],
        "avg_mastery": round(r["avg_mastery"] or 0, 1),
    } for r in db.execute(
        "SELECT s.name, s.color, COUNT(t.id) AS total, COUNT(p.topic_id) AS attempted, AVG(p.mastery) AS avg_mastery "
        "FROM subjects s JOIN topics t ON t.subject_id = s.id "
        "LEFT JOIN performance p ON p.topic_id = t.id AND p.user_id = ? GROUP BY s.id ORDER BY s.position", (user_id,))]
    labels = {1: "Easy", 2: "Medium", 3: "Hard"}
    difficulty = []
    for level in (1, 2, 3):
        row = db.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(aa.is_correct),0) AS c FROM attempt_answers aa "
            "JOIN attempts a ON a.id = aa.attempt_id JOIN questions q ON q.id = aa.question_id "
            "WHERE a.user_id = ? AND a.status = 'completed' AND q.difficulty = ?", (user_id, level)).fetchone()
        difficulty.append({"level": labels[level], "answered": row["n"], "correct": row["c"],
                           "accuracy": round(100 * row["c"] / row["n"], 1) if row["n"] else 0})
    today = now.date().isoformat()
    due_count = db.execute("SELECT COUNT(*) AS n FROM revisions WHERE user_id=? AND status='pending' AND due_date<=?",
                           (user_id, today)).fetchone()["n"]
    studied = db.execute("SELECT COUNT(*) AS n FROM material_progress WHERE user_id = ?", (user_id,)).fetchone()["n"]
    total_topics = db.execute("SELECT COUNT(*) AS n FROM topics").fetchone()["n"]
    summary = {
        "overall_mastery": round(sum(t["mastery"] for t in topics) / len(topics), 1) if topics else 0,
        "quizzes_completed": len(attempts),
        "topics_attempted": len(topics),
        "topics_total": total_topics,
        "topics_studied": studied,
        "average_accuracy": round(sum(a["accuracy"] for a in attempts) / len(attempts), 1) if attempts else 0,
        "revisions_due": due_count,
    }
    return {"summary": summary, "topics": topics, "attempts": attempts, "subjects": subjects, "difficulty": difficulty}
