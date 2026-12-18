"""Log in (demo, no password) and the student dashboard."""

from datetime import date

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import students
from app.config import templates
from app.data import load_questions, load_subjects, subjects_with_counts
from app.stats import build_dashboard, plural

router = APIRouter()
templates.env.filters["plural"] = plural
PRIVATE = {"Cache-Control": "no-store"}


def after_login(page: str) -> str:
    """Where to go after logging in: the practice page that was asked for, or the dashboard."""
    return page if page.startswith("/practice/") else "/dashboard"


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = ""):
    if students.current_student(request):
        return RedirectResponse(after_login(next), status_code=303)
    return templates.TemplateResponse(request, "login.html", {"next": after_login(next)}, headers=PRIVATE)


@router.post("/login")
def login(request: Request, student: str = "new", next: str = ""):
    students.log_out(request)
    response = RedirectResponse(after_login(next), status_code=303)
    response.set_cookie(
        students.COOKIE, students.log_in(student), httponly=True, samesite="lax", secure=request.url.scheme == "https"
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
    page = build_dashboard(student, load_subjects(), load_questions(), students.now())
    return templates.TemplateResponse(request, "dashboard.html", {"d": page, "subjects": subjects_with_counts()}, headers=PRIVATE)


@router.post("/dashboard/exam-date")
def exam_date(request: Request, value: date):
    student = students.current_student(request)
    if student is None:
        raise HTTPException(status_code=401, detail="Please log in again")
    if not students.set_exam_date(student, value):
        raise HTTPException(status_code=400, detail="Choose a date after today, within three years")
    return {"ok": True}
