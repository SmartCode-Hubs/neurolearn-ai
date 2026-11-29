"""Load the educational content (JSON files) into the database."""
import json
from pathlib import Path

CONTENT_DIR = Path(__file__).with_name("content")


def seed_content(db) -> int:
    """Insert any subjects that are not in the database yet. Returns subjects added."""
    added = 0
    files = sorted(CONTENT_DIR.glob("*.json"))
    order = ["mathematics", "computer-science", "biology", "physics"]
    data = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    data.sort(key=lambda d: order.index(d["slug"]) if d["slug"] in order else 99)
    for position, subject in enumerate(data):
        if db.execute("SELECT 1 FROM subjects WHERE slug = ?", (subject["slug"],)).fetchone():
            continue
        cur = db.execute(
            "INSERT INTO subjects (slug, name, code, color, description, position) VALUES (?,?,?,?,?,?)",
            (subject["slug"], subject["name"], subject["code"], subject["color"],
             subject["description"], position))
        subject_id = cur.lastrowid
        for t_pos, topic in enumerate(subject["topics"]):
            cur = db.execute(
                "INSERT INTO topics (subject_id, slug, title, summary, minutes, position, recap, challenges) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (subject_id, topic["slug"], topic["title"], topic["summary"], topic["minutes"], t_pos,
                 topic["recap"], json.dumps(topic["challenges"], ensure_ascii=False)))
            topic_id = cur.lastrowid
            material_ids = []
            for m_pos, block in enumerate(topic["blocks"]):
                cur = db.execute(
                    "INSERT INTO materials (topic_id, position, title, body) VALUES (?,?,?,?)",
                    (topic_id, m_pos, block["title"], block["body"]))
                material_ids.append(cur.lastrowid)
            for q in topic["questions"]:
                db.execute(
                    "INSERT INTO questions (topic_id, material_id, text, options, correct_index, difficulty, explanation) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (topic_id, material_ids[q["concept"]], q["q"], json.dumps(q["options"], ensure_ascii=False),
                     q["answer"], q["difficulty"], q["explanation"]))
        added += 1
    db.commit()
    return added
