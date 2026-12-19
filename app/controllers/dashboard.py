"""Log in, log out, the student dashboard and the progress page."""

import random
from datetime import date
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import accounts, students
from app.controllers.exams import next_paper
from app.quick import options, LIMIT
from app.config import templates
from app.data import load_notes, load_questions, load_subjects, subjects_with_counts
from app.stats import build_dashboard, plural

router = APIRouter()
templates.env.filters["plural"] = plural
PRIVATE = {"Cache-Control": "no-store"}


def after_login(page: str) -> str:
    """Where to go after logging in: the page that was asked for, or the dashboard."""
    return page if page.startswith(("/practice/", "/study", "/progress", "/exams", "/quick-quiz")) else "/dashboard"


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = ""):
    if students.current_student(request):
        return RedirectResponse(after_login(next), status_code=303)
    return show_login(request, next)


def show_login(request: Request, next: str, username: str = "", error: str = "", status: int = 200):
    tip = random.choice([n for n in load_notes() if n.get("on_login_page")])
    subjects = {s["id"]: s["name"] for s in load_subjects()}
    page = {"next": after_login(next), "username": username, "error": error, "tip": tip["key_point"], "tip_subject": subjects[tip["subject_id"]]}
    return templates.TemplateResponse(request, "login.html", page, status_code=status, headers=PRIVATE)


async def login_details(request: Request) -> tuple[str, str]:
    """The username and password from the form."""
    body = await request.body()
    form = parse_qs(body[:4000].decode("utf-8", "replace"))
    return form.get("username", [""])[0].strip().lower()[:60], form.get("password", [""])[0][:200]


@router.post("/login", response_class=HTMLResponse)
def login(request: Request, details: tuple[str, str] = Depends(login_details), next: str = ""):
    if students.current_student(request):
        return RedirectResponse(after_login(next), status_code=303)
    username, password = details
    # the live site is behind Cloudflare, which sends the visitor's real address in this header
    address = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "")
    if accounts.too_many_tries(address):
        return show_login(request, next, username, "Too many wrong tries. Please wait five minutes, then try again.", 429)
    account = accounts.check_password(username, password)
    if account is None:
        accounts.note_wrong_try(address)
        return show_login(request, next, username, "Wrong username or password. Please try again.", 401)
    students.log_out(request)
    response = RedirectResponse(after_login(next), status_code=303)
    response.set_cookie(
        students.COOKIE, students.log_in(account), httponly=True, samesite="lax", secure=request.url.scheme == "https"
    )
    return response


@router.post("/logout")
def logout(request: Request):
    students.log_out(request)
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(students.COOKIE)
    return response


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    student = students.current_student(request)
    if student is None:
        return RedirectResponse("/login", status_code=303)
    upcoming = next_paper(student)
    bank = load_questions()
    page = build_dashboard(student, load_subjects(), bank, students.now())
    subjects = subjects_with_counts()
    # study notes for the subject to work on next, if there are any
    notes = next((s["notes"] for s in subjects if page["focus"] and s["id"] == page["focus"]["id"]), [])
    page = {"d": page, "upcoming": upcoming, "subjects": subjects, "focus_note": notes[0] if notes else None}
    return templates.TemplateResponse(request, "dashboard.html", page, headers=PRIVATE)


@router.get("/quick-quiz", response_class=HTMLResponse)
def quick_quiz(request: Request):
    if not students.current_student(request):
        return RedirectResponse("/login?next=/quick-quiz", 303)
    context = {"quick": options(load_questions()), "limit": LIMIT}
    return templates.TemplateResponse(request, "quick_quiz.html", context, headers=PRIVATE)


@router.get("/progress", response_class=HTMLResponse)
def progress(request: Request):
    student = students.current_student(request)
    if student is None:
        return RedirectResponse("/login?next=/progress", status_code=303)
    page = build_dashboard(student, load_subjects(), load_questions(), students.now())
    return templates.TemplateResponse(request, "progress.html", {"d": page}, headers=PRIVATE)


@router.post("/dashboard/exam-date")
def exam_date(request: Request, value: date):
    student = students.current_student(request)
    if student is None:
        raise HTTPException(status_code=401, detail="Please log in again")
    if not students.set_exam_date(student, value):
        raise HTTPException(status_code=400, detail="Choose a date after today, within three years")
    return {"ok": True}
