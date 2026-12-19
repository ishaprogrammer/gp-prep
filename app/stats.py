"""Works out every number on the dashboard from a student's answers.

An entry is one answered question, or one finished quiz in the sample data:
{quiz, title, when, subject_id, exam, questions, marks, seconds}. A question is worth 1 mark;
a KFP question gives part marks, so 2 of 3 key answers is 0.67.
"""

from datetime import date, datetime, timedelta

# RACGP AKT and KFP guide: 4 hours each, with 150 AKT questions and 70 KFP questions.
EXAM_PACE = {"AKT": 4 * 3600 / 150, "KFP": 4 * 3600 / 70}
WEEKS = 6
MIN_TO_RANK = 10  # fewer answers than this is too few to call a subject weak or strong


def nice_date(d: date) -> str:
    return f"{d.day} {d:%b}"


def duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 1:
        return "Under 1 min" if seconds else "0 min"
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def pace(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def total(entries: list[dict]) -> dict:
    questions = sum(e["questions"] for e in entries)
    seconds = sum(e["seconds"] for e in entries)
    return {
        "questions": questions,
        "quizzes": len({e["quiz"] for e in entries}),
        "seconds": seconds,
        "score": round(100 * sum(e["marks"] for e in entries) / questions) if questions else None,
        "pace": seconds / questions if questions else None,
    }


def _score_note(this_week: dict, last_week: dict) -> str:
    if this_week["score"] is None:
        return "No answers this week"
    note = f"{this_week['score']}% this week"
    if last_week["score"] is None:
        return note
    change = this_week["score"] - last_week["score"]
    if change == 0:
        return note + ", same as last week"
    return f"{note}, {'up' if change > 0 else 'down'} from {last_week['score']}%"


def _subjects(entries: list[dict], subjects: list[dict], live: dict) -> tuple[list[dict], list[dict]]:
    """(ranked weakest first, not ranked yet)"""
    ranked, unranked = [], []
    for s in subjects:
        t = total([e for e in entries if e["subject_id"] == s["id"]])
        row = {"id": s["id"], "name": s["name"], **t, "live": live.get(s["id"], 0)}
        (ranked if t["questions"] >= MIN_TO_RANK else unranked).append(row)
    ranked.sort(key=lambda r: (r["score"], -r["questions"]))
    unranked.sort(key=lambda r: -r["questions"])
    return ranked, unranked


def _recent(entries: list[dict], names: dict, today: date) -> list[dict]:
    quizzes: dict[str, list[dict]] = {}
    for e in entries:
        quizzes.setdefault(e["quiz"], []).append(e)
    rows = []
    for group in quizzes.values():
        when = max(e["when"] for e in group)
        days = (today - when.date()).days
        day = {0: "Today", 1: "Yesterday"}.get(days, nice_date(when.date()))
        clock = f"{when.hour % 12 or 12}:{when:%M} {'am' if when.hour < 12 else 'pm'}"
        t = total(group)
        rows.append({
            "when": when,
            "day": day,
            "clock": clock,
            "title": group[0]["title"] or names.get(group[0]["subject_id"], ""),
            "exams": sorted({e["exam"] for e in group}),
            "questions": t["questions"],
            "score": t["score"],
            "time": duration(t["seconds"]),
            "pace": pace(t["pace"]),
        })
    return sorted(rows, key=lambda r: r["when"], reverse=True)


def heartbeat(counts: list[int]) -> str:
    """The week drawn as a heartbeat, 40 units for each day. A taller beat means more questions; a flat line means none."""
    most = max(counts) or 1
    path = "M0 64"
    for n in counts:
        h = round(18 + 34 * n / most)
        path += f"h8q3-5 6 0h3l2 4l4-{h}l5 {h + 8}l4-12h8" if n else "h40"
    return path


def build_dashboard(student: dict, subjects: list[dict], questions: list[dict], now: datetime) -> dict:
    entries, today = list(student["entries"]), now.date()
    live: dict[str, int] = {}
    for q in questions:
        live[q["subject_id"]] = live.get(q["subject_id"], 0) + 1

    def days_ago(e: dict) -> int:
        return (today - e["when"].date()).days

    everything = total(entries)
    this_week = total([e for e in entries if days_ago(e) < 7])
    last_week = total([e for e in entries if 7 <= days_ago(e) < 14])

    # score for each 7-day block, oldest first; the last block ends today
    weeks = []
    for w in reversed(range(WEEKS)):
        block = [e for e in entries if days_ago(e) // 7 == w]
        end = today - timedelta(days=7 * w)
        week = {"label": nice_date(end), "range": f"{nice_date(end - timedelta(days=6))} to {nice_date(end)}"}
        for exam in EXAM_PACE:
            t = total([e for e in block if e["exam"] == exam])
            week[exam] = {"score": t["score"], "questions": t["questions"]}
        weeks.append(week)

    paces = []
    for exam, target in EXAM_PACE.items():
        mine = total([e for e in entries if e["exam"] == exam])["pace"]
        paces.append({
            "exam": exam,
            "seconds": mine,
            "mine": pace(mine) if mine else None,
            "target_seconds": target,
            "target": pace(target),
            "verdict": None if mine is None else "Within exam time" if mine <= target else f"{pace(round(mine) - round(target))} over exam time",
        })

    ranked, unranked = _subjects(entries, subjects, live)
    focus = next((r for r in ranked if r["live"]), None)
    per_day = [sum(e["questions"] for e in entries if days_ago(e) == n) for n in reversed(range(7))]
    goal = student["weekly_goal"]

    exam = None
    if student["exam_date"]:
        d = student["exam_date"]
        left = max((d - today).days, 0)
        exam = {
            "days": left,
            "date": f"{d:%A} {d.day} {d:%B %Y}",
            "iso": d.isoformat(),
            "to_go": round(goal * left / 7 / 10) * 10,
        }

    return {
        "today": f"{now:%A} {now.day} {now:%B}",
        "greeting": "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening",
        "empty": not entries,
        "tiles": [
            {"label": "Questions answered", "value": f"{everything['questions']:,}", "note": f"{this_week['questions']} this week"},
            {"label": "Quizzes done", "value": f"{everything['quizzes']:,}", "note": f"{this_week['quizzes']} this week"},
            {"label": "Average score", "value": "-" if everything["score"] is None else f"{everything['score']}%", "note": _score_note(this_week, last_week)},
            {"label": "Study time", "value": duration(everything["seconds"]), "note": f"{duration(this_week['seconds'])} this week"},
        ],
        "goal": {"done": this_week["questions"], "target": goal, "percent": min(100, round(100 * this_week["questions"] / goal))},
        "week_days": [
            {"letter": f"{today - timedelta(days=6 - i):%a}"[0], "name": f"{today - timedelta(days=6 - i):%A}", "count": count}
            for i, count in enumerate(per_day)
        ],
        "heartbeat": heartbeat(per_day),
        "focus": focus,
        "focus_is_lowest": bool(focus and focus is ranked[0]),
        "weeks": weeks,
        "paces": paces,
        "pace_scale": max([p["target_seconds"] for p in paces] + [p["seconds"] or 0 for p in paces]) * 1.12,
        # each subject with its place when sorted by lowest score; too few answers go last
        "progress": {r["id"]: {**r, "rank": n} for n, r in enumerate(ranked + unranked)},
        "min_to_rank": MIN_TO_RANK,
        "recent": _recent(entries, {s["id"]: s["name"] for s in subjects}, today),
        "exam": exam,
        "min_date": (today + timedelta(days=1)).isoformat(),
        "live_total": len(questions),
    }
