"""Reads the subject list, questions and study notes. Read on every request, so edits to the JSON show without a restart."""

import json
import re

from app.config import DATA_DIR

READING_SPEED = 200  # words a minute


def _read(file_name: str, key: str) -> list[dict]:
    with (DATA_DIR / file_name).open(encoding="utf-8") as f:
        return json.load(f)[key]


def load_subjects() -> list[dict]:
    return _read("subjects.json", "subjects")


def load_questions() -> list[dict]:
    return _read("demo_questions.json", "questions")


def load_notes() -> list[dict]:
    """Study notes, each with its page address and reading time."""
    notes = _read("study_notes.json", "notes")
    for n in notes:
        words = len(re.findall(r"\w+", json.dumps([n["sections"], n["key_point"]], ensure_ascii=False)))
        n["url"] = f"/study/{n['subject_id']}/{n['id']}"
        n["minutes"] = max(1, round(words / READING_SPEED))
    return notes


def note_for_topic(subject_id: str, topic: str) -> dict | None:
    return next((n for n in load_notes() if (n["subject_id"], n["topic"]) == (subject_id, topic)), None)


def topic_slug(name: str) -> str:
    """Topic name as used in links: "Women's Health A" -> "womens-health-a"."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")


def count_by_exam(questions: list[dict]) -> dict:
    akt = sum(q["exam"] == "AKT" for q in questions)
    return {"akt": akt, "kfp": len(questions) - akt, "both": len(questions)}


def subjects_with_counts() -> list[dict]:
    """Subjects for the dashboard, with question counts and study notes for each topic."""
    questions, notes = load_questions(), load_notes()
    subjects = []
    for s in load_subjects():
        mine = [q for q in questions if q["subject_id"] == s["id"]]
        my_notes = {n["topic"]: n for n in notes if n["subject_id"] == s["id"]}
        topics = [
            {
                "name": t,
                "slug": topic_slug(t),
                "counts": count_by_exam([q for q in mine if q["topic"] == t]),
                "note": my_notes.get(t),
            }
            for t in s["topics"]
        ]
        subjects.append({**s, "topics": topics, "counts": count_by_exam(mine), "notes": list(my_notes.values())})
    return subjects


def search_items() -> list[dict]:
    """Everything the search box can open: study notes, topics and subjects."""
    items = []
    for s in subjects_with_counts():
        here = f"/dashboard#{s['id']}"
        items.append({"name": s["name"], "kind": "Subject", "detail": f"{len(s['topics'])} topics" if s["topics"] else "Coming soon", "url": here, "ready": bool(s["topics"])})
        for t in s["topics"]:
            if t["note"]:
                items.append({"name": t["note"]["title"], "kind": "Study notes", "detail": s["name"], "url": t["note"]["url"], "ready": True})
            n = t["counts"]["both"]
            items.append({
                "name": t["name"],
                "kind": "Questions" if n else "Coming soon",
                "detail": s["name"],
                "url": f"/practice/{s['id']}/both?topic={t['slug']}" if n else here,
                "ready": bool(n),
            })
    return items
