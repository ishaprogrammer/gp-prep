"""Home page for visitors. Students who are logged in go straight to their dashboard."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.config import templates
from app.data import load_subjects
from app.students import current_student

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def index(request: Request):
    if current_student(request):
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse(request, "index.html", {"subjects": load_subjects()}, headers={"Cache-Control": "no-store"})


@router.get("/api/subjects")
def api_subjects():
    return load_subjects()


@router.get("/health")
def health():
    return {"status": "ok"}
