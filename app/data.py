"""Reads the subject list and questions. Read on every request, so edits to the JSON show without a restart."""

import json
import re

from app.config import DATA_DIR


def load_subjects() -> list[dict]:
    with (DATA_DIR / "subjects.json").open(encoding="utf-8") as f:
        return json.load(f)["subjects"]


def load_questions() -> list[dict]:
    with (DATA_DIR / "demo_questions.json").open(encoding="utf-8") as f:
        return json.load(f)["questions"]


def topic_slug(name: str) -> str:
    """Topic name as used in links: "Women's Health A" -> "womens-health-a"."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")


def count_by_exam(questions: list[dict]) -> dict:
    akt = sum(q["exam"] == "AKT" for q in questions)
    return {"akt": akt, "kfp": len(questions) - akt, "both": len(questions)}


def subjects_with_counts() -> list[dict]:
    """Subjects for the dashboard, with question counts for each subject and each topic."""
    questions = load_questions()
    subjects = []
    for s in load_subjects():
        mine = [q for q in questions if q["subject_id"] == s["id"]]
        topics = [
            {"name": t, "slug": topic_slug(t), "counts": count_by_exam([q for q in mine if q["topic"] == t])}
            for t in s["topics"]
        ]
        subjects.append({"id": s["id"], "name": s["name"], "topics": topics, "counts": count_by_exam(mine)})
    return subjects
