-- NeuroLearn AI database schema (SQLite)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slug        TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    code        TEXT NOT NULL,
    color       TEXT NOT NULL,
    description TEXT NOT NULL,
    position    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS topics (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    slug       TEXT NOT NULL,
    title      TEXT NOT NULL,
    summary    TEXT NOT NULL,
    minutes    INTEGER NOT NULL DEFAULT 10,
    position   INTEGER NOT NULL DEFAULT 0,
    recap      TEXT NOT NULL,
    challenges TEXT NOT NULL,            -- JSON list of advanced exercises
    UNIQUE (subject_id, slug)
);

CREATE TABLE IF NOT EXISTS materials (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    title    TEXT NOT NULL,
    body     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS questions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id      INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    material_id   INTEGER REFERENCES materials(id) ON DELETE SET NULL,
    text          TEXT NOT NULL,
    options       TEXT NOT NULL,         -- JSON list of 4 strings
    correct_index INTEGER NOT NULL CHECK (correct_index BETWEEN 0 AND 3),
    difficulty    INTEGER NOT NULL CHECK (difficulty BETWEEN 1 AND 3),
    explanation   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic_id            INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    status              TEXT NOT NULL CHECK (status IN ('in_progress','completed')),
    total               INTEGER NOT NULL DEFAULT 0,
    correct             INTEGER,
    accuracy            REAL,
    mastery             REAL,
    band                TEXT,
    recent_accuracy     REAL,
    historical_accuracy REAL,
    consistency         REAL,
    trend               REAL,
    attempt_number      INTEGER,
    started_at          TEXT NOT NULL,
    completed_at        TEXT
);

CREATE TABLE IF NOT EXISTS attempt_answers (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id     INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    question_id    INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    position       INTEGER NOT NULL,
    selected_index INTEGER,
    is_correct     INTEGER,
    UNIQUE (attempt_id, question_id)
);

CREATE TABLE IF NOT EXISTS performance (
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic_id            INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    mastery             REAL NOT NULL,
    recent_accuracy     REAL NOT NULL,
    historical_accuracy REAL NOT NULL,
    consistency         REAL NOT NULL,
    trend               REAL NOT NULL,
    attempts            INTEGER NOT NULL,
    band                TEXT NOT NULL,
    interval_days       INTEGER NOT NULL,
    last_attempt_at     TEXT NOT NULL,
    PRIMARY KEY (user_id, topic_id)
);

CREATE TABLE IF NOT EXISTS recommendations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic_id   INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    attempt_id INTEGER REFERENCES attempts(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    title      TEXT NOT NULL,
    detail     TEXT NOT NULL,
    priority   INTEGER NOT NULL DEFAULT 5,
    is_active  INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS revisions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic_id      INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    attempt_id    INTEGER REFERENCES attempts(id) ON DELETE SET NULL,
    due_date      TEXT NOT NULL,
    interval_days INTEGER NOT NULL,
    reason        TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('pending','completed')),
    created_at    TEXT NOT NULL,
    completed_at  TEXT
);

CREATE TABLE IF NOT EXISTS material_progress (
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic_id        INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    first_viewed_at TEXT NOT NULL,
    last_viewed_at  TEXT NOT NULL,
    PRIMARY KEY (user_id, topic_id)
);

CREATE INDEX IF NOT EXISTS idx_attempts_user_topic ON attempts(user_id, topic_id, status);
CREATE INDEX IF NOT EXISTS idx_answers_attempt ON attempt_answers(attempt_id);
CREATE INDEX IF NOT EXISTS idx_recs_user ON recommendations(user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_rev_user ON revisions(user_id, status, due_date);
CREATE INDEX IF NOT EXISTS idx_questions_topic ON questions(topic_id);
