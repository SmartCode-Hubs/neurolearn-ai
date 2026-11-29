# NeuroLearn AI

**An AI-Powered Adaptive Learning System Inspired by Neuroscience**

Team **BDTG FutureLab** · *National Neuroscience Technology and Mathematical Modelling Hackathon – NeuroTech with the North 2026*

![Dashboard](screenshots/12_dashboard.png)

---

## 1. Project overview

NeuroLearn AI is a working web application that analyses a student's **actual quiz performance**, calculates **topic mastery** with an explainable mathematical model, and generates **personalised recommendations, difficulty-adjusted quizzes and spaced-revision reminders**.

> **Honest scope statement.** NeuroLearn AI is an educational platform *inspired by* learning and memory principles (retrieval practice, spaced repetition, the forgetting curve). It does **not** measure brain activity and does **not** diagnose any neurological or learning condition. Its intelligence is **rule-based adaptive intelligence** (a transparent formula), **not a trained machine-learning model**.

## 2. Hackathon information

| | |
|---|---|
| Hackathon | National Neuroscience Technology and Mathematical Modelling Hackathon – NeuroTech with the North 2026 |
| Team | BDTG FutureLab |
| Team leader | Mohammed Ibrahim Musa |
| Members | Mohammed Ibrahim Musa, Iliyas Usman, Atiku Haruna |
| Supervisor | Dr Abel Shaba Idris |

## 3. Problem statement

Traditional education often applies similar teaching methods to students who differ in learning speed, understanding, performance and retention. Some students grasp a topic quickly while others need more explanation, practice and revision, yet conventional learning systems rarely adapt to individual performance.

## 4. Proposed solution

A platform that studies each student's real results and answers three questions for every topic: *How well do you know it? Is that improving? When will you start to forget it?* It then recommends the right next step: foundation review, targeted practice, advanced challenge exercises, or the next topic.

## 5. Objectives

1. Deliver study material and interactive quizzes for four subjects.
2. Calculate topic mastery from recent accuracy, historical accuracy, consistency and trend.
3. Generate recommendations that genuinely differ with performance.
4. Adapt the difficulty mix of each quiz to the student's current level.
5. Schedule spaced revision and estimate retention with a forgetting-curve model.
6. Present clear dashboards and analytics computed from stored results only (no fake statistics).

## 6. Key features

- Landing page, student registration and login (hashed passwords, CSRF protection, login throttling)
- 4 subjects · 12 topics · 36 study sections · **72 quiz questions** (easy / medium / hard)
- Interactive quizzes with automatic scoring and answer explanations
- **Adaptive engine**: mastery score, band, recommendations, revision schedule, retention estimate
- Difficulty-adaptive quiz selection (a student with high mastery receives more hard questions)
- Foundation recap for students who struggle and challenge exercises for those who excel
- Personalised dashboard, analytics page (5 interactive Chart.js charts) and revision plan
- Student profile with name and password change

## 7. Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.10+, Flask 3 |
| Database | SQLite (file `instance/neurolearn.db`) via the standard `sqlite3` module |
| Security | Werkzeug password hashing (scrypt), signed sessions, CSRF tokens, strict Content-Security-Policy |
| Frontend | HTML5, CSS3, JavaScript, Bootstrap 5 (bundled locally), Chart.js 4 (bundled locally), Inter font (bundled) |
| Testing | pytest (40 automated tests), Playwright (screenshots) |

The app runs fully **offline**: no CDN is required.

## 8. System architecture

```
Browser ── HTTP ──> Flask app (neurolearn/)
                     ├─ auth.py        registration, login, logout
                     ├─ views.py       pages, quiz flow, JSON analytics API
                     ├─ services.py    quiz lifecycle, mastery update, recommendations, revision, analytics queries
                     ├─ adaptive.py    pure mathematical engine (no Flask, no database)
                     ├─ security.py    CSRF, throttling, validation, headers
                     └─ db.py + schema.sql ──> SQLite
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for diagrams, the database schema and request flows.

## 9. Adaptive learning explanation and mathematical model

For each topic, the engine takes the list of quiz accuracies `s1 … sn` (each 0–1) and computes:

```
Recent accuracy      R = Σ wi·si / Σ wi         (last 5 attempts, wi = 0.6^(age))
Historical accuracy  H = mean(s1 … sn)
Consistency          C = 1 − min(1, RMS distance from the trend line / 0.30)    (0.5 if n < 3)
Trend                T = least-squares slope of the last 5 accuracies

Mastery = 100 · (0.6·R + 0.4·H) · (0.9 + 0.1·C)  +  50 · clamp(T, −0.1, +0.1)     (limited to 0–100)
```

| Mastery | Band | What the student receives |
|---|---|---|
| below 50 | Needs foundation | Foundation recap, re-read the weak sections, easier quiz mix, revise in 1 day |
| 50 – 74 | Developing | Targeted practice on missed concepts, balanced quiz, revise in 3 days |
| 75 – 89 | Proficient | Advanced challenge exercises, harder quiz mix, next topic, revise in 7 days |
| 90 – 100 | Mastered | Move to the next topic, stretch exercises, revise in 14 days |

Full derivation, worked examples and parameter justification: [ADAPTIVE_ALGORITHM.md](ADAPTIVE_ALGORITHM.md).

## 10. Installation

Requirements: **Python 3.10 or newer** and `pip`.

**Windows (PowerShell)**
```powershell
cd NeuroLearn_AI
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux**
```bash
cd NeuroLearn_AI
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 11. Database setup

The database is created and filled with the educational content **automatically on first start**. You can also do it explicitly:

```bash
python manage.py init-db        # create tables + load 4 subjects, 12 topics, 72 questions
python manage.py create-demo    # optional: create the demo account
python manage.py reset-db       # optional: delete everything (asks for confirmation)
```

The schema is in `neurolearn/schema.sql`; the content is in `neurolearn/content/*.json`.

## 12. How to run the application

```bash
python run.py
```
Open **http://127.0.0.1:5000** in a browser.

Production-style run (any WSGI server):
```bash
pip install waitress
# set APP_ENV=production and a SECRET_KEY first (see .env.example)
waitress-serve --port=8000 --call neurolearn:create_app
```

## 13. How to use the application

1. Open the home page and click **Get started** (or **Sign in**).
2. Register with a name, email and a password of 8+ characters with a letter and a number.
3. Choose a subject, then a topic, and read the study sections.
4. Click **Take the quiz**, answer all five questions, and click **Submit answers**.
5. The results page shows your score, topic mastery, how it was calculated, personalised recommendations, the answer review and your scheduled revision date.
6. Open **Dashboard**, **Analytics** and **Revision** to see everything update from your real results.
7. Take more quizzes: the difficulty mix, mastery, recommendations and revision interval change with your results.

Full walkthrough with screenshots: [USER_GUIDE.md](USER_GUIDE.md).

## 14. Demo account instructions

```bash
python manage.py create-demo
```
| | |
|---|---|
| Email | `demo@neurolearn.ai` |
| Password | `Demo@12345` |

The demo account starts with **no history** on purpose: every number evaluators see is produced by the quizzes they take. Evaluators may also register their own account.

**Suggested 5-minute demo:** sign in → Mathematics → *Percentages and Ratios* → study → quiz (answer about 2 correctly) → read the results → retake the quiz (answer 4–5 correctly) → compare the two results, the recommendations and the dashboard.

## 15. Testing instructions

```bash
pip install -r requirements-dev.txt
python -m pytest -v                      # 40 automated tests
python scripts/demo_scenarios.py         # shows different scores -> different recommendations
python scripts/capture_screenshots.py    # regenerates the screenshots with a real browser
```
Recorded results: [TESTING.md](TESTING.md) and `docs/test_results/`.

## 16. Current limitations

- The adaptive engine is **rule-based**; its parameters were chosen for explainability and have **not** been fitted on real student data or validated in a learning-outcomes study.
- Quizzes have 5 questions, so a single score is a coarse measure (0, 20, 40, 60, 80 or 100 %).
- Content covers 12 topics; there is no teacher or admin interface for adding content yet (content is edited in JSON).
- SQLite and in-memory login throttling suit a single server; there is no email verification or password-reset flow.
- Retention is a **model estimate**, not a measurement of any student's memory.

## 17. Future improvements

Teacher dashboard and content editor · larger question banks with item-difficulty calibration from real responses · fitting the model parameters on data and comparing against a trained model · email verification and password reset · multilingual content (including Hausa) · offline/PWA mode for low-connectivity schools · accessibility audit and screen-reader testing.

## 18. Team

| Name | Role |
|---|---|
| Mohammed Ibrahim Musa | Team leader |
| Iliyas Usman | Team member |
| Atiku Haruna | Team member |
| Dr Abel Shaba Idris | Project supervisor |

---
Project layout: `neurolearn/` application · `tests/` automated tests · `scripts/` demo and screenshot tools · `docs/` test results · `screenshots/` genuine screenshots · `presentation/` PowerPoint and speech script.
