"""Account-owned exam plans, timed attempts and review."""
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from random import SystemRandom
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator

from app.config import DATA_DIR, templates
from app.credits import COST
from app.data import load_questions, load_subjects, note_for_topic
from app.students import current_student, record_answer, SYDNEY

router = APIRouter(prefix="/exams")
DB = DATA_DIR / "exams.sqlite3"
private = {"Cache-Control": "no-store"}


def sydney_time(epoch):
    return datetime.fromtimestamp(epoch, SYDNEY).strftime("%a %d %b %Y, %I:%M %p %Z")


templates.env.filters["sydney_time"] = sydney_time


class Plan(BaseModel):
    akt: int = Field(ge=0, le=500)
    kfp: int = Field(ge=0, le=500)
    minutes: int = Field(ge=1, le=1440)
    weights: dict[str, int]
    due: int = Field(default=0, ge=0, le=253402300799)


    @field_validator("due", mode="before")
    @classmethod
    def sydney_due(cls, value):
        if not isinstance(value, str):
            return value
        try:
            local = datetime.strptime(value, "%Y-%m-%dT%H:%M")
        except ValueError:
            raise ValueError("Enter a Sydney date and time.")
        # Reject skipped and repeated wall times at daylight saving transitions.
        times = {int(local.replace(tzinfo=SYDNEY, fold=fold).timestamp()) for fold in (0, 1)}
        valid = [t for t in times if datetime.fromtimestamp(t, SYDNEY).replace(tzinfo=None) == local]
        if len(valid) != 1:
            raise ValueError("This Sydney time is skipped or repeated when clocks change. Choose another time.")
        return valid[0]


class Answer(BaseModel):
    question: str
    choices: list[str]
    seconds: int = Field(ge=0, le=86400)


def allocate(plan, bank):
    """Round by largest remainder, then respect both format and subject quotas."""
    n = plan.akt + plan.kfp
    w = plan.weights
    names = {s["id"]: s["name"] for s in load_subjects()}
    if not n or not w.keys() <= names.keys() or min(w.values(), default=0) < 0 or sum(w.values()) != 100:
        raise HTTPException(422, "Choose questions and set subject percentages to total 100%.")
    counts = {s: n * w[s] // 100 for s in names if w.get(s)}
    for s in sorted(counts, key=lambda s: -(n * w[s] % 100))[:n - sum(counts.values())]:
        counts[s] += 1
    pools = {s: {"AKT": [], "KFP": []} for s in counts}
    for q in bank:
        if q["subject_id"] in pools:
            pools[q["subject_id"]][q["exam"]].append(q["id"])
    low, high, issues = {}, {}, []
    for s, count in counts.items():
        a, k = (len(pools[s][fmt]) for fmt in ("AKT", "KFP"))
        low[s] = max(0, count - k)
        high[s] = min(count, a)
        available = min(a, plan.akt) + min(k, plan.kfp)
        if count > available:
            issues.append(f"{names[s]} needs {count} questions. Only {available} fit this mix.")
    if not issues and not sum(low.values()) <= plan.akt <= sum(high.values()):
        issues.append(f"These subjects allow {sum(low.values())} to {sum(high.values())} AKT questions. Adjust the mix.")
    cost = plan.akt * COST["AKT"] + plan.kfp * COST["KFP"]
    result = dict(counts=counts, issues=issues, cost=cost)
    if issues:
        return result, []
    split = low.copy()
    for _ in range(plan.akt - sum(low.values())):
        s = max((s for s in counts if split[s] < high[s]), key=lambda s: counts[s]*plan.akt - split[s]*n)
        split[s] += 1
    ids = []
    rng = SystemRandom()
    for s in counts:
        ids.extend(rng.sample(pools[s]["AKT"], split[s]))
        ids.extend(rng.sample(pools[s]["KFP"], counts[s] - split[s]))
    rng.shuffle(ids)
    return result, ids


@contextmanager
def database():
    db = sqlite3.connect(DB)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS papers (id TEXT PRIMARY KEY, owner TEXT, body TEXT)")
            db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def save(db, user, p):
    db.execute("INSERT OR REPLACE INTO papers VALUES (?,?,?)", (p["id"], user["username"], json.dumps(p)))


def read(db, user, key):
    row = db.execute("SELECT body FROM papers WHERE id=? AND owner=?", (key, user["username"])).fetchone()
    if not row:
        raise HTTPException(404, "Paper not found.")
    return json.loads(row[0])


def require(request):
    user = current_student(request)
    if not user:
        raise HTTPException(401, "Please log in again.")
    return user


def papers(user):
    with database() as db:
        rows = db.execute("SELECT body FROM papers WHERE owner=? ORDER BY rowid DESC", (user["username"],))
        items = [json.loads(r[0]) for r in rows]
        for p in items:
            if p["end"] and not p["finished"] and time.time() >= p["end"]:
                try:
                    bank = questions(p)
                except HTTPException:
                    continue
                finish(db, user, p, bank)
        return items


def next_paper(user):
    if not DB.exists():
        return None
    active = [p for p in papers(user) if not p["finished"] and (p["end"] or p["plan"]["due"])]
    return min(active, key=lambda p: (not p["end"], p["end"] or p["plan"]["due"]), default=None)


@router.get("")
def builder(request: Request):
    user = current_student(request)
    if not user:
        return RedirectResponse("/login?next=/exams", 303)
    bank = load_questions()
    subjects = [dict(id=s["id"], name=s["name"], **{
        fmt: sum(q["subject_id"] == s["id"] and q["exam"] == fmt for q in bank)
        for fmt in COST}) for s in load_subjects()]
    items = papers(user)
    by_id = {q["id"]: q for q in bank}
    for p in items:
        if p["finished"] and "result" not in p and set(p["ids"]) <= by_id.keys():
            # Older attempts have the final percentage but no breakdown.
            p["result"] = mark_paper(p, [by_id[i] for i in p["ids"]])
    return templates.TemplateResponse(request, "exams.html", dict(subjects=subjects, papers=items), headers=private)


@router.post("/preview")
def preview(request: Request, plan: Plan):
    require(request)
    return {**allocate(plan, load_questions())[0], "due": plan.due, "display": sydney_time(plan.due) if plan.due else ""}


@router.post("")
def create(request: Request, plan: Plan):
    user = require(request)
    result, ids = allocate(plan, load_questions())
    if plan.due and plan.due <= time.time():
        raise HTTPException(422, "Choose a future date and time.")
    p = dict(id=secrets.token_hex(12), plan=plan.model_dump(), ids=ids, answers={}, end=0, finished=False, **result)
    with database() as db:
        save(db, user, p)
    return {"id": p["id"]}


@router.delete("/{key}")
def cancel(request: Request, key: str):
    user = require(request)
    with database() as db:
        if read(db, user, key)["end"]:
            raise HTTPException(409, "This paper has already started.")
        db.execute("DELETE FROM papers WHERE id=?", (key,))
    return {"ok": True}


@router.post("/{key}/start")
def start(request: Request, key: str):
    user = require(request)
    with database() as db:
        p = read(db, user, key)
        if not p["end"]:
            if p["plan"]["due"] > time.time():
                raise HTTPException(409, "This paper is scheduled for later.")
            bank = load_questions()
            if not p["ids"]:
                result, p["ids"] = allocate(Plan(**p["plan"]), bank)
                p.update(result)
            if not p["ids"] or not set(p["ids"]) <= {q["id"] for q in bank}:
                raise HTTPException(409, "The question bank cannot fill this paper yet. Adjust the plan.")
            if user["credits"] < p["cost"]:
                raise HTTPException(409, "Not enough demo credits. Choose a smaller paper.")
            p["end"] = int(time.time()) + p["plan"]["minutes"] * 60
            save(db, user, p)
            user["credits"] -= p["cost"]
    return {"url": "/exams/" + key}


def mark_paper(p, bank):
    """Keep fractional KFP marks until the final percentage is calculated."""
    marks, outcomes, formats = [], [], {}
    for q in bank:
        picked = p["answers"].get(q["id"], {}).get("choices", [])
        score = len(set(picked) & set(q["correct"])) / len(q["correct"])
        marks.append(score)
        outcomes.append("unanswered" if not picked else "right" if score == 1 else "part" if score else "wrong")
        group = formats.setdefault(q["exam"], {"earned": 0, "total": 0})
        group["earned"] += score
        group["total"] += 1
    return dict(marks=marks, outcomes=outcomes, formats=formats, earned=sum(marks))


def finish(db, user, p, bank):
    p["finished"] = True
    p["finished_at"] = min(p["end"], int(time.time()))
    result = p["result"] = mark_paper(p, bank)
    user["open_quizzes"][p["id"]] = {"answered": set(), "title": "Custom exam", "page": None}
    for q, score in zip(bank, result["marks"]):
        record_answer(user, p["id"], q, score, p["answers"].get(q["id"], {}).get("seconds", 0))
    user["open_quizzes"].pop(p["id"], None)
    p["score"] = round(100 * result["earned"] / len(bank))
    save(db, user, p)


def questions(p):
    by_id = {q["id"]: q for q in load_questions()}
    if not set(p["ids"]) <= by_id.keys():
        raise HTTPException(409, "A question in this paper is no longer available.")
    return [by_id[i] for i in p["ids"]]


@router.get("/{key}")
def paper(request: Request, key: str):
    user = current_student(request)
    if not user:
        return RedirectResponse("/login?next=/exams/" + key, 303)
    with database() as db:
        p = read(db, user, key)
        if not p["end"]:
            return RedirectResponse("/exams", 303)
        bank = questions(p)
        if not p["finished"] and time.time() >= p["end"]:
            finish(db, user, p, bank)
        if p["finished"] and "result" not in p:
            p["result"] = mark_paper(p, bank)
    context = dict(p=p, bank=bank, remaining=max(0, p["end"]-time.time()), note_for_topic=note_for_topic)
    return templates.TemplateResponse(request, "paper.html", context, headers=private)


@router.post("/{key}/answer")
def answer(request: Request, key: str, answer: Answer):
    user = require(request)
    with database() as db:
        p = read(db, user, key)
        if p["finished"] or time.time() >= p["end"]:
            raise HTTPException(409, "Time is up.")
        q = next((q for q in questions(p) if q["id"] == answer.question), None)
        if not q or len(answer.choices) > q["select"] or not set(answer.choices) <= q["options"].keys():
            raise HTTPException(422, "Invalid response.")
        p["answers"][answer.question] = answer.model_dump()
        save(db, user, p)
    return {"remaining": p["end"] - time.time()}


@router.post("/{key}/finish")
def submit(request: Request, key: str):
    user = require(request)
    with database() as db:
        p = read(db, user, key)
        if not p["end"]:
            raise HTTPException(409, "Start this paper first.")
        if not p["finished"]:
            finish(db, user, p, questions(p))
    return {"ok": True}

