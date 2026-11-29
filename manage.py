"""Management commands for NeuroLearn AI.

    python manage.py init-db        create tables and load the educational content
    python manage.py create-demo    create the demo student account (empty learning history)
    python manage.py reset-db       delete ALL data and start again (asks for confirmation)
"""
import os
import sqlite3
import sys
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

from neurolearn import create_app
from neurolearn.db import get_db

DEMO_EMAIL = "demo@neurolearn.ai"
DEMO_PASSWORD = "Demo@12345"


def main(argv):
    command = argv[1] if len(argv) > 1 else ""
    app = create_app()
    with app.app_context():
        db = get_db()
        if command == "init-db":
            print("Database ready:", app.config["DATABASE"])
            print("Subjects:", db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
                  "| Topics:", db.execute("SELECT COUNT(*) FROM topics").fetchone()[0],
                  "| Questions:", db.execute("SELECT COUNT(*) FROM questions").fetchone()[0])
        elif command == "create-demo":
            if db.execute("SELECT 1 FROM users WHERE email = ?", (DEMO_EMAIL,)).fetchone():
                print("Demo account already exists.")
            else:
                db.execute("INSERT INTO users (name, email, password_hash, created_at) VALUES (?,?,?,?)",
                           ("Demo Student", DEMO_EMAIL, generate_password_hash(DEMO_PASSWORD),
                            datetime.now(timezone.utc).replace(microsecond=0).isoformat()))
                db.commit()
                print(f"Demo account created.\n  Email:    {DEMO_EMAIL}\n  Password: {DEMO_PASSWORD}")
        elif command == "reset-db":
            if input("This deletes ALL students and results. Type YES to continue: ") == "YES":
                path = app.config["DATABASE"]
                db.close()
                for suffix in ("", "-wal", "-shm"):
                    if os.path.exists(path + suffix):
                        os.remove(path + suffix)
                print("Database deleted. Run `python manage.py init-db` to recreate it.")
            else:
                print("Cancelled.")
        else:
            print(__doc__)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
