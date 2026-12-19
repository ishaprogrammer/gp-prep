"""Study notes: the list of notes, one page for each note, and the search box. Only for students who are logged in."""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.config import templates
from app.data import load_notes, load_questions, load_subjects, search_items, topic_slug
from app.students import current_student

router = APIRouter()
PRIVATE = {"Cache-Control": "no-store"}


def to_login(request: Request) -> RedirectResponse:
    return RedirectResponse("/login?next=" + quote(request.url.path), status_code=303)


def find_note(subject_id: str, note_id: str) -> dict:
    note = next((n for n in load_notes() if (n["subject_id"], n["id"]) == (subject_id, note_id)), None)
    if note is None:
        raise HTTPException(status_code=404, detail="Page not found")
    return note


@router.get("/study", response_class=HTMLResponse)
def study(request: Request):
    student = current_student(request)
    if student is None:
        return to_login(request)
    notes = load_notes()
    groups = [{**s, "notes": [n for n in notes if n["subject_id"] == s["id"]]} for s in load_subjects()]
    page = {
        "ready": [g for g in groups if g["notes"]],
        "planned": [g for g in groups if not g["notes"]],
        "total": len(notes),
        "read": student["notes_read"],
    }
    return templates.TemplateResponse(request, "study.html", page, headers=PRIVATE)


@router.get("/study/{subject_id}/{note_id}", response_class=HTMLResponse)
def study_note(request: Request, subject_id: str, note_id: str):
    student = current_student(request)
    if student is None:
        return to_login(request)
    note = find_note(subject_id, note_id)
    questions = [q for q in load_questions() if (q["subject_id"], q["topic"]) == (subject_id, note["topic"])]
    page = {
        "note": note,
        "subject": next(s for s in load_subjects() if s["id"] == subject_id),
        "questions": len(questions),
        "practice_url": f"/practice/{subject_id}/both?topic={topic_slug(note['topic'])}",
        "is_read": note_id in student["notes_read"],
        "others": [n for n in load_notes() if n["id"] != note_id and n["subject_id"] == subject_id],
    }
    return templates.TemplateResponse(request, "study_note.html", page, headers=PRIVATE)


@router.post("/study/{subject_id}/{note_id}/read")
def mark_read(request: Request, subject_id: str, note_id: str, done: bool = True):
    student = current_student(request)
    if student is None:
        raise HTTPException(status_code=401, detail="Please log in again")
    find_note(subject_id, note_id)
    (student["notes_read"].add if done else student["notes_read"].discard)(note_id)
    return {"read": done}


@router.get("/api/search")
def search(request: Request):
    if current_student(request) is None:
        raise HTTPException(status_code=401, detail="Please log in again")
    return search_items()
