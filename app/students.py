"""Who is logged in, and each student's answers.

There is no database yet. Answers are kept in memory, so they are cleared when the server restarts,
and the server must run one worker. To add a database, replace the functions below and keep the
same student dictionary. Usernames and passwords are in accounts.py.
"""

import json
import secrets
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Request

from app import credits
from app.config import DATA_DIR, templates

COOKIE = "gp_session"
MAX_SESSIONS = 500
MAX_QUIZZES = 200

try:
    SYDNEY = ZoneInfo("Australia/Sydney")
except ZoneInfoNotFoundError:  # Windows without time zone data: use the computer's own time
    SYDNEY = None

_sessions: dict[str, str] = {}  # cookie value -> username
_students: dict[str, dict] = {}  # username -> student


def now() -> datetime:
    return datetime.now(SYDNEY).replace(tzinfo=None)


def _new_student() -> dict:
    return {
        "name": "",
        "sample": False,
        "credits": credits.START,
        "weekly_goal": 100,
        "exam_date": None,
        "entries": [],
        "open_quizzes": {},
        "notes_read": set(),
    }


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
        "sample": True,
        "weekly_goal": sample["weekly_goal"],
        "exam_date": today + timedelta(days=sample["exam_in_days"]),
        "entries": entries,
    }


def log_in(account: dict) -> str:
    """Start a session and return its cookie value. Answers from earlier logins are kept, credits start again."""
    student = _sample_student() if account["sample"] else _new_student()
    student["name"] = account["name"]
    earlier = _students.get(account["username"])
    if earlier:
        student["entries"] += [e for e in earlier["entries"] if not e["quiz"].startswith("sample-")]
        student["open_quizzes"] = earlier["open_quizzes"]
        student["notes_read"] = earlier["notes_read"]
        student["exam_date"] = earlier["exam_date"]
    _students[account["username"]] = student
    while len(_sessions) >= MAX_SESSIONS:
        _sessions.pop(next(iter(_sessions)), None)
    token = secrets.token_urlsafe(32)
    _sessions[token] = account["username"]
    return token


def log_out(request: Request) -> None:
    _sessions.pop(request.cookies.get(COOKIE, ""), None)


def current_student(request: Request) -> dict | None:
    return _students.get(_sessions.get(request.cookies.get(COOKIE, ""), ""))


def open_quiz(student: dict, title: str, page: tuple, cost: int) -> str | None:
    """Pay for a quiz and return its id, or None without enough credits. Only answers from an opened quiz are recorded."""
    if cost > student["credits"]:
        return None
    student["credits"] -= cost
    quizzes = student["open_quizzes"]
    while len(quizzes) >= MAX_QUIZZES:
        quizzes.pop(next(iter(quizzes)), None)
    quiz_id = secrets.token_hex(8)
    quizzes[quiz_id] = {"title": title, "page": page, "answered": set()}
    return quiz_id


def is_open(student: dict, quiz_id: str, page: tuple) -> bool:
    """Whether this quiz has been paid for, so that reloading its page is free."""
    quiz = student["open_quizzes"].get(quiz_id)
    return quiz is not None and quiz["page"] == page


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
