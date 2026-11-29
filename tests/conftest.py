import re

import pytest

from neurolearn import create_app, security
from neurolearn.db import get_db


@pytest.fixture
def app(tmp_path):
    security.reset_throttle()
    return create_app({"DATABASE": str(tmp_path / "test.db"), "SECRET_KEY": "test-secret", "TESTING": True})


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client, url="/login"):
    html = client.get(url).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def register(client, name="Test Student", email="student@example.com", password="Passw0rd1"):
    return client.post("/register", data={"csrf_token": csrf(client, "/register"), "name": name, "email": email,
                                          "password": password, "confirm": password})


def login(client, email="student@example.com", password="Passw0rd1", token_url="/login"):
    return client.post("/login", data={"csrf_token": csrf(client, token_url), "email": email, "password": password})


def take_quiz(client, app, topic_id, n_correct):
    """Start a quiz for topic_id and answer exactly n_correct questions correctly (easiest first)."""
    token = csrf(client, f"/topics/{topic_id}")
    r = client.post(f"/topics/{topic_id}/quiz/start", data={"csrf_token": token})
    assert r.status_code == 302, r.status_code
    attempt_id = int(r.headers["Location"].rstrip("/").split("/")[-1])
    html = client.get(f"/quiz/{attempt_id}").get_data(as_text=True)
    qids = list(dict.fromkeys(int(x) for x in re.findall(r'name="q(\d+)"', html)))
    with app.app_context():
        db = get_db()
        correct = {r["id"]: r["correct_index"] for r in db.execute(
            "SELECT id, correct_index FROM questions WHERE id IN (%s)" % ",".join(map(str, qids)))}
    data = {"csrf_token": re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)}
    for i, qid in enumerate(qids):
        data[f"q{qid}"] = correct[qid] if i < n_correct else (correct[qid] + 1) % 4
    r = client.post(f"/quiz/{attempt_id}/submit", data=data)
    assert r.status_code == 302
    return attempt_id
