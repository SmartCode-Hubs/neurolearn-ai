import re

import pytest

from neurolearn import create_app, security
from neurolearn.db import get_db
from tests.conftest import csrf, login, register, take_quiz


def test_public_pages_load(client):
    for url in ("/", "/about", "/login", "/register"):
        assert client.get(url).status_code == 200


def test_protected_pages_redirect_to_login(client):
    for url in ("/dashboard", "/subjects", "/analytics", "/revision", "/profile", "/api/analytics", "/topics/1"):
        r = client.get(url)
        assert r.status_code == 302 and "/login" in r.headers["Location"], url


def test_registration_validation(client):
    bad = register(client, name="<script>alert(1)</script>")
    assert bad.status_code == 200 and b"Enter your name" in bad.data
    assert b"valid email" in register(client, email="not-an-email").data
    assert b"at least one letter and one number" in register(client, password="abcdefgh").data
    assert b"between 8 and 128" in register(client, password="a1").data
    r = client.post("/register", data={"csrf_token": csrf(client, "/register"), "name": "Ada Lovelace",
                                       "email": "ada@example.com", "password": "Passw0rd1", "confirm": "Different1"})
    assert b"do not match" in r.data


def test_registration_login_logout_flow(client):
    r = register(client)
    assert r.status_code == 302 and r.headers["Location"].endswith("/subjects")
    assert client.get("/dashboard").status_code == 200
    token = csrf(client, "/dashboard")
    client.post("/logout", data={"csrf_token": token})
    assert client.get("/dashboard").status_code == 302
    assert login(client).status_code == 302
    assert client.get("/dashboard").status_code == 200


def test_duplicate_email_rejected(client):
    register(client)
    client.post("/logout", data={"csrf_token": csrf(client, "/dashboard")})
    assert b"already exists" in register(client).data


def test_passwords_are_hashed(client, app):
    register(client, password="Passw0rd1")
    with app.app_context():
        stored = get_db().execute("SELECT password_hash FROM users").fetchone()[0]
    assert "Passw0rd1" not in stored and stored.split(":")[0] in ("scrypt", "pbkdf2")


def test_wrong_password_and_unknown_user_give_same_message(client):
    register(client)
    client.post("/logout", data={"csrf_token": csrf(client, "/dashboard")})
    a = login(client, password="WrongPass1")
    b = login(client, email="nobody@example.com")
    assert b"Incorrect email or password" in a.data and b"Incorrect email or password" in b.data


def test_login_throttling_after_repeated_failures(client):
    register(client)
    client.post("/logout", data={"csrf_token": csrf(client, "/dashboard")})
    for _ in range(5):
        login(client, password="WrongPass1")
    blocked = login(client, password="Passw0rd1")  # correct password, but locked out
    assert b"Too many failed attempts" in blocked.data


def test_csrf_required_on_post(client):
    assert client.post("/login", data={"email": "a@b.co", "password": "x"}).status_code == 400
    register(client)
    assert client.post("/topics/1/quiz/start", data={}).status_code == 400


def test_open_redirect_is_blocked(client):
    register(client)
    client.post("/logout", data={"csrf_token": csrf(client, "/dashboard")})
    r = client.post("/login?next=//evil.example.com", data={
        "csrf_token": csrf(client, "/login"), "email": "student@example.com", "password": "Passw0rd1"})
    assert r.headers["Location"].endswith("/dashboard")


def test_security_headers_present(client):
    r = client.get("/")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert "script-src 'self'" in r.headers["Content-Security-Policy"]


def test_content_loaded(app):
    with app.app_context():
        db = get_db()
        assert db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 4
        assert db.execute("SELECT COUNT(*) FROM topics").fetchone()[0] == 12
        assert db.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 72


def test_quiz_page_does_not_leak_answers(client):
    register(client)
    html = client.get(f"/quiz/{int(client.post('/topics/1/quiz/start', data={'csrf_token': csrf(client, '/topics/1')}).headers['Location'].split('/')[-1])}").get_data(as_text=True)
    assert "Why:" not in html and "correct_index" not in html
    assert html.count('type="radio"') == 20  # 5 questions x 4 options


def test_full_learning_workflow(client, app):
    register(client)
    assert client.get("/subjects/mathematics").status_code == 200
    assert client.get("/topics/1").status_code == 200            # study the materials
    attempt = take_quiz(client, app, 1, n_correct=2)              # 40 %
    page = client.get(f"/results/{attempt}").get_data(as_text=True)
    assert "2 / 5" in page and "Needs foundation" in page and "Rebuild the foundations" in page
    dash = client.get("/dashboard").get_data(as_text=True)
    assert "Quizzes completed" in dash and "Rebuild the foundations" in dash
    with app.app_context():
        db = get_db()
        assert db.execute("SELECT COUNT(*) FROM material_progress").fetchone()[0] == 1
        perf = db.execute("SELECT * FROM performance").fetchone()
        assert perf["band"] == "foundation" and perf["mastery"] == 38.0 and perf["attempts"] == 1
        rev = db.execute("SELECT * FROM revisions").fetchone()
        assert rev["status"] == "pending" and rev["interval_days"] == 1
    assert b"Rebuild the foundations" in client.get("/revision").data


def test_different_results_produce_different_recommendations(client, app):
    register(client)
    outcomes = {}
    for topic_id, n_correct in ((1, 2), (2, 3), (3, 4), (4, 5)):   # 40 %, 60 %, 80 %, 100 %
        attempt = take_quiz(client, app, topic_id, n_correct)
        with app.app_context():
            rows = get_db().execute("SELECT kind, title FROM recommendations WHERE attempt_id = ? ORDER BY priority", (attempt,)).fetchall()
            band = get_db().execute("SELECT band FROM attempts WHERE id = ?", (attempt,)).fetchone()[0]
        outcomes[n_correct] = (band, rows[0]["kind"], rows[0]["title"])
    assert [v[0] for v in outcomes.values()] == ["foundation", "developing", "proficient", "mastered"]
    assert [v[1] for v in outcomes.values()] == ["foundation", "practice", "advanced", "next_topic"]
    assert len({v[2] for v in outcomes.values()}) == 4


def test_repeat_attempts_update_mastery_and_revision(client, app):
    register(client)
    take_quiz(client, app, 1, 2)
    take_quiz(client, app, 1, 4)
    with app.app_context():
        db = get_db()
        perf = db.execute("SELECT * FROM performance WHERE topic_id = 1").fetchone()
        assert perf["attempts"] == 2 and perf["trend"] > 0
        revisions = db.execute("SELECT status FROM revisions WHERE topic_id = 1 ORDER BY id").fetchall()
        assert [r[0] for r in revisions] == ["completed", "pending"]
        assert db.execute("SELECT COUNT(*) FROM recommendations WHERE topic_id=1 AND is_active=1").fetchone()[0] >= 3


def test_adaptive_quiz_difficulty_changes_with_mastery(client, app):
    register(client)
    take_quiz(client, app, 1, 5)    # mastered -> next quiz is harder
    token = csrf(client, "/topics/1")
    client.post("/topics/1/quiz/start", data={"csrf_token": token})
    with app.app_context():
        levels = [r[0] for r in get_db().execute(
            "SELECT q.difficulty FROM attempt_answers aa JOIN questions q ON q.id = aa.question_id "
            "JOIN attempts a ON a.id = aa.attempt_id WHERE a.status='in_progress'")]
    assert sorted(levels) == [1, 2, 2, 3, 3]


def test_unanswered_and_tampered_answers_count_as_wrong(client, app):
    register(client)
    token = csrf(client, "/topics/1")
    r = client.post("/topics/1/quiz/start", data={"csrf_token": token})
    attempt_id = int(r.headers["Location"].split("/")[-1])
    html = client.get(f"/quiz/{attempt_id}").get_data(as_text=True)
    qids = list(dict.fromkeys(re.findall(r'name="q(\d+)"', html)))
    data = {"csrf_token": token_from(html), f"q{qids[0]}": "99", f"q{qids[1]}": "abc"}
    client.post(f"/quiz/{attempt_id}/submit", data=data)
    with app.app_context():
        assert get_db().execute("SELECT correct FROM attempts WHERE id=?", (attempt_id,)).fetchone()[0] == 0


def token_from(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def test_cannot_submit_twice(client, app):
    register(client)
    attempt = take_quiz(client, app, 1, 3)
    token = csrf(client, "/dashboard")
    client.post(f"/quiz/{attempt}/submit", data={"csrf_token": token})
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM attempts WHERE status='completed'").fetchone()[0] == 1


def test_students_cannot_open_each_others_attempts(client, app):
    register(client)
    attempt = take_quiz(client, app, 1, 3)
    client.post("/logout", data={"csrf_token": csrf(client, "/dashboard")})
    register(client, name="Other Student", email="other@example.com")
    assert client.get(f"/results/{attempt}").status_code == 404
    assert client.get(f"/quiz/{attempt}").status_code == 404
    assert client.post(f"/quiz/{attempt}/submit", data={"csrf_token": csrf(client, "/dashboard")}).status_code == 404
    data = client.get("/api/analytics").get_json()
    assert data["attempts"] == [] and data["summary"]["quizzes_completed"] == 0


def test_analytics_api_returns_real_results(client, app):
    register(client)
    take_quiz(client, app, 1, 4)
    data = client.get("/api/analytics").get_json()
    assert data["summary"]["quizzes_completed"] == 1
    assert data["attempts"][0]["accuracy"] == 80 and data["topics"][0]["band"] == "proficient"
    assert [d["level"] for d in data["difficulty"]] == ["Easy", "Medium", "Hard"]
    assert 0 < data["topics"][0]["retention"] <= 100
    assert b"Mastery breakdown" in client.get("/analytics").data


def test_data_persists_across_app_restarts(client, app, tmp_path):
    register(client)
    take_quiz(client, app, 1, 3)
    security.reset_throttle()
    app2 = create_app({"DATABASE": app.config["DATABASE"], "SECRET_KEY": "test-secret", "TESTING": True})
    c2 = app2.test_client()
    assert login(c2).status_code == 302
    assert c2.get("/api/analytics").get_json()["summary"]["quizzes_completed"] == 1


def test_profile_name_and_password_change(client):
    register(client)
    token = csrf(client, "/profile")
    client.post("/profile", data={"csrf_token": token, "action": "update_name", "name": "New Name"})
    assert b"New Name" in client.get("/profile").data
    bad = client.post("/profile", data={"csrf_token": token, "action": "change_password", "current_password": "nope",
                                        "new_password": "NewPassw0rd", "confirm_password": "NewPassw0rd"})
    assert b"current password is incorrect" in bad.data
    ok = client.post("/profile", data={"csrf_token": token, "action": "change_password", "current_password": "Passw0rd1",
                                       "new_password": "NewPassw0rd", "confirm_password": "NewPassw0rd"})
    assert ok.status_code == 302
    client.post("/logout", data={"csrf_token": csrf(client, "/dashboard")})
    assert login(client, password="Passw0rd1").status_code == 200
    assert login(client, password="NewPassw0rd").status_code == 302


def test_unknown_pages_and_ids_return_friendly_404(client):
    assert client.get("/nope").status_code == 404
    register(client)
    assert client.get("/topics/9999").status_code == 404
    assert client.get("/subjects/unknown").status_code == 404
