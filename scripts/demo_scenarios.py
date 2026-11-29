"""Show that different quiz results produce different mastery scores and recommendations.

Runs the real application (Flask test client + a temporary database), registers one student per
scenario and submits real quizzes. Prints the values the application itself calculated.

    python scripts/demo_scenarios.py
"""
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from neurolearn import create_app, security  # noqa: E402
from neurolearn.db import get_db  # noqa: E402


def token(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def run_quiz(client, app, topic_id, n_correct):
    t = token(client.get(f"/topics/{topic_id}").get_data(as_text=True))
    attempt = int(client.post(f"/topics/{topic_id}/quiz/start", data={"csrf_token": t}).headers["Location"].split("/")[-1])
    html = client.get(f"/quiz/{attempt}").get_data(as_text=True)
    qids = list(dict.fromkeys(int(x) for x in re.findall(r'name="q(\d+)"', html)))
    with app.app_context():
        correct = {r["id"]: r["correct_index"] for r in get_db().execute(
            f"SELECT id, correct_index FROM questions WHERE id IN ({','.join(map(str, qids))})")}
    data = {"csrf_token": token(html)}
    for i, q in enumerate(qids):
        data[f"q{q}"] = correct[q] if i < n_correct else (correct[q] + 1) % 4
    client.post(f"/quiz/{attempt}/submit", data=data)
    return attempt


def student(app, n):
    c = app.test_client()
    t = token(c.get("/register").get_data(as_text=True))
    c.post("/register", data={"csrf_token": t, "name": f"Scenario Student {chr(64 + n)}",
                              "email": f"s{n}@example.com", "password": "Passw0rd1", "confirm": "Passw0rd1"})
    return c


def summarise(app, attempt):
    with app.app_context():
        db = get_db()
        a = db.execute("SELECT * FROM attempts WHERE id = ?", (attempt,)).fetchone()
        recs = db.execute("SELECT title FROM recommendations WHERE attempt_id = ? ORDER BY priority, id", (attempt,)).fetchall()
        rev = db.execute("SELECT interval_days FROM revisions WHERE attempt_id = ?", (attempt,)).fetchone()
        return a, [r["title"] for r in recs], rev["interval_days"]


def main():
    security.reset_throttle()
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "scenarios.db"), "SECRET_KEY": "demo"})
    print("=" * 100)
    print("SCENARIO 1: one quiz, different scores (Mathematics - Percentages and Ratios, 5 questions)")
    print("=" * 100)
    print(f"{'Score':<8}{'Mastery':<10}{'Band':<14}{'Revise in':<11}Top recommendation")
    for n, correct in enumerate((0, 2, 3, 4, 5), start=1):
        c = student(app, n)
        attempt = run_quiz(c, app, 1, correct)
        a, recs, days = summarise(app, attempt)
        print(f"{correct}/5 {a['accuracy']:.0%}".ljust(8) + f"{a['mastery']:<10.1f}{a['band']:<14}{str(days) + ' d':<11}{recs[0]}")

    print()
    print("=" * 100)
    print("SCENARIO 2: several quizzes on the same topic (history, consistency and trend)")
    print("=" * 100)
    paths = {"Improving": (2, 3, 4, 5), "Declining": (5, 4, 3, 2), "Inconsistent": (5, 1, 5, 1), "Steady high": (4, 4, 4, 4)}
    print(f"{'Student pattern':<16}{'Quiz scores':<16}{'Mastery':<9}{'Band':<12}{'Consistency':<13}{'Trend':<8}Extra signal")
    for n, (name, seq) in enumerate(paths.items(), start=10):
        c = student(app, n)
        last = None
        for correct in seq:
            last = run_quiz(c, app, 2, correct)
        a, recs, days = summarise(app, last)
        extra = [r for r in recs if r in ("Your recent scores are going down", "Your scores are improving", "Aim for steadier results")]
        print(f"{name:<16}{'/'.join(str(x) for x in seq):<16}{a['mastery']:<9.1f}{a['band']:<12}{a['consistency']:<13.2f}{a['trend']:<8.2f}{', '.join(extra) or '-'}")


if __name__ == "__main__":
    main()
