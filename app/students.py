"""Demo student accounts.

There is no password or database yet. Each visitor who logs in gets a private copy of a student,
kept in memory and found by a random cookie. It is cleared when the server restarts.
To move to real accounts, replace the functions below and keep the same student dictionary.
"""

import json
import secrets
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Request

from app.config import DATA_DIR, templates

COOKIE = "gp_session"
MAX_SESSIONS = 500
MAX_QUIZZES = 200

try:
    SYDNEY = ZoneInfo("Australia/Sydney")
except ZoneInfoNotFoundError:  # Windows without time zone data: use the computer's own time
    SYDNEY = None

_sessions: dict[str, dict] = {}


def now() -> datetime:
    return datetime.now(SYDNEY).replace(tzinfo=None)


def _new_student() -> dict:
    return {"name": "New student", "sample": False, "weekly_goal": 100, "exam_date": None, "entries": [], "open_quizzes": {}}


def _sample_student() -> dict:
    with (DATA_DIR / "demo_student.json").open(encoding="utf-8") as f:
        sample = json.load(f)
    today = now().date()
    entries = []
    for i, q in enumerate(sample["quizzes"]):
        # dates are stored as "days ago" so the sample always looks recent
        when = datetime.combine(today - timedelta(days=q["days_ago"]), time.fromisoformat(q["time"]))
        entries.append({**q, "quiz": f"sample-{i}", "when": when, "seconds": q["minutes"] * 60, "title": None})
    return {
        **_new_student(),
        "name": sample["name"],
        "sample": True,
        "weekly_goal": sample["weekly_goal"],
        "exam_date": today + timedelta(days=sample["exam_in_days"]),
        "entries": entries,
    }


def log_in(kind: str) -> str:
    """Start a session and return its cookie value."""
    while len(_sessions) >= MAX_SESSIONS:
        _sessions.pop(next(iter(_sessions)), None)
    token = secrets.token_urlsafe(32)
    _sessions[token] = _sample_student() if kind == "sample" else _new_student()
    return token


def log_out(request: Request) -> None:
    _sessions.pop(request.cookies.get(COOKIE, ""), None)


def current_student(request: Request) -> dict | None:
    return _sessions.get(request.cookies.get(COOKIE, ""))


def open_quiz(student: dict, title: str) -> str:
    """Called when a practice page is opened. Only answers from an opened quiz are recorded."""
    quizzes = student["open_quizzes"]
    while len(quizzes) >= MAX_QUIZZES:
        quizzes.pop(next(iter(quizzes)), None)
    quiz_id = secrets.token_hex(8)
    quizzes[quiz_id] = {"title": title, "answered": set()}
    return quiz_id


def record_answer(student: dict, quiz_id: str, question: dict, marks: float, seconds: int) -> None:
    """Save one answer. Only the first try at a question in each quiz counts."""
    quiz = student["open_quizzes"].get(quiz_id)
    if quiz is None or question["id"] in quiz["answered"]:
        return
    quiz["answered"].add(question["id"])
    student["entries"].append({
        "quiz": quiz_id,
        "title": quiz["title"],
        "when": now(),
        "subject_id": question["subject_id"],
        "exam": question["exam"],
        "questions": 1,
        "marks": marks,
        "seconds": seconds,
    })


def set_exam_date(student: dict, value: date) -> bool:
    today = now().date()
    if not today < value <= today + timedelta(days=3 * 365):
        return False
    student["exam_date"] = value
    return True


# base.html uses this to show "Log in" or the student's menu
templates.env.globals["current_student"] = current_student
