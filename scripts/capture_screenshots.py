"""Capture genuine screenshots of the running NeuroLearn AI application.

A real browser (Playwright/Chromium) registers a student and completes quizzes through the
actual user interface. Answers are chosen to produce different scores so that different
recommendations are shown. Nothing is mocked: every number on screen is calculated by the app.

    pip install playwright && playwright install chromium
    python scripts/capture_screenshots.py
"""
import json
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from neurolearn import create_app  # noqa: E402

OUT = ROOT / "screenshots"
OUT.mkdir(exist_ok=True)
PORT = 5057
BASE = f"http://127.0.0.1:{PORT}"


def correct_index(db_path, qid):
    con = sqlite3.connect(db_path)
    try:
        return con.execute("SELECT correct_index FROM questions WHERE id = ?", (qid,)).fetchone()[0]
    finally:
        con.close()


def take_quiz(page, db_path, topic_id, n_correct, shots=None):
    """Open the topic, start the quiz and answer exactly n_correct questions correctly."""
    page.goto(f"{BASE}/topics/{topic_id}")
    page.locator("form[action$='/quiz/start'] button").click()
    page.wait_for_url("**/quiz/*")
    qids = page.eval_on_selector_all("input[type=radio]", "els => [...new Set(els.map(e => e.name))]")
    for i, name in enumerate(qids):
        qid = int(name[1:])
        right = correct_index(db_path, qid)
        choice = right if i < n_correct else (right + 1) % 4
        page.locator(f'input[name="{name}"][value="{choice}"]').locator("xpath=..").click()
    if shots:
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / shots), full_page=False)
    page.locator("#quiz-submit").click()
    page.wait_for_url("**/results/*")
    page.wait_for_timeout(1300)


def main():
    tmp = tempfile.mkdtemp()
    db_path = str(Path(tmp) / "screens.db")
    app = create_app({"DATABASE": db_path, "SECRET_KEY": "screenshot-run"})
    server = make_server("127.0.0.1", PORT, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    problems = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1366, "height": 820}, device_scale_factor=1)
        page = ctx.new_page()
        page.on("console", lambda m: problems.append(f"console {m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))

        def snap(name, full=False):
            page.wait_for_timeout(1300)
            page.screenshot(path=str(OUT / name), full_page=full)

        page.goto(BASE + "/"); snap("01_homepage.png", full=True)
        page.goto(BASE + "/register"); snap("02_register.png")
        page.goto(BASE + "/login"); snap("03_login.png")

        page.goto(BASE + "/register")
        page.fill("#name", "Amina Yusuf"); page.fill("#email", "amina@example.com")
        page.fill("#password", "Learn2026"); page.fill("#confirm", "Learn2026")
        page.click("button[type=submit]")
        page.wait_for_url("**/subjects"); snap("04_subject_selection.png")
        page.goto(BASE + "/dashboard"); snap("05_dashboard_empty.png")
        page.goto(BASE + "/subjects/mathematics"); snap("06_topic_list.png")
        page.goto(BASE + "/topics/1"); snap("07_learning_material.png", full=True)

        # Topic 1 (Percentages): first attempt 2/5 = 40 %  -> foundation
        take_quiz(page, db_path, 1, 2, shots="08_quiz_interface.png")
        snap("09_results_foundation.png", full=True)
        # Different topics, different outcomes
        take_quiz(page, db_path, 2, 3)   # 60 % developing
        take_quiz(page, db_path, 3, 5)   # 100 % mastered
        take_quiz(page, db_path, 4, 4)   # 80 % proficient (Computer Science)
        snap("10_results_proficient.png", full=True)
        take_quiz(page, db_path, 7, 2)   # Biology cell structure 40 %
        # Improvement on Topic 1: 4/5 then 5/5 -> trend, revised recommendations
        take_quiz(page, db_path, 1, 4)
        take_quiz(page, db_path, 1, 5)
        snap("11_results_improved.png", full=True)

        page.goto(BASE + "/dashboard"); snap("12_dashboard.png", full=True)
        page.goto(BASE + "/analytics"); snap("13_analytics.png", full=True)
        page.goto(BASE + "/revision"); snap("14_revision_plan.png", full=True)
        page.goto(BASE + "/profile"); snap("15_profile.png")
        browser.close()
    server.shutdown()
    (OUT / "capture_log.json").write_text(json.dumps({"browser_problems": problems}, indent=2))
    print("Saved", len(list(OUT.glob("*.png"))), "screenshots to", OUT)
    print("Browser console problems:", problems or "none")


if __name__ == "__main__":
    main()
