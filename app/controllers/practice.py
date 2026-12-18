"""Practice pages: /practice/<subject>/<akt, kfp or both>, with ?topic=<topic> for one topic only.

/practice/all/<exam> is the quick quiz, mixed from every subject. Only for students who are logged in.
"""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.config import EXAMS, templates
from app.data import count_by_exam, load_questions, load_subjects, topic_slug
from app.stats import EXAM_PACE
from app.students import current_student, open_quiz, record_answer

router = APIRouter(prefix="/practice")

QUICK_QUIZ = {"id": "all", "name": "Quick quiz", "topics": []}


class Answer(BaseModel):
    question_id: str
    selected: list[str]
    quiz_id: str = Field("", max_length=40)
    seconds: int = Field(0, ge=0)


@router.get("/{subject_id}/{exam}", response_class=HTMLResponse)
def practice(request: Request, subject_id: str, exam: str, topic: str | None = None):
    student = current_student(request)
    if student is None:
        page = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse("/login?next=" + quote(page), status_code=303)

    subject = QUICK_QUIZ if subject_id == "all" else next((s for s in load_subjects() if s["id"] == subject_id), None)
    if subject is None or exam not in EXAMS:
        raise HTTPException(status_code=404, detail="Page not found")

    in_subject = [q for q in load_questions() if subject_id in ("all", q["subject_id"])]
    in_scope, topic_name = in_subject, None
    if topic:
        topic_name = next((t for t in subject["topics"] if topic_slug(t) == topic), None)
        if topic_name is None:
            raise HTTPException(status_code=404, detail="Page not found")
        in_scope = [q for q in in_subject if q["topic"] == topic_name]

    return templates.TemplateResponse(
        request,
        "practice.html",
        {
            "quiz_id": open_quiz(student, topic_name or subject["name"]),
            "exam_seconds": EXAM_PACE,
            "subject": subject,
            "topic": topic_name,
            "topic_query": f"?topic={topic}" if topic else "",
            "exam": exam,
            "questions": [q for q in in_scope if exam in ("both", q["exam"].lower())],
            "counts": count_by_exam(in_scope),
            "subject_total": count_by_exam(in_subject)[exam],
        },
    )


@router.post("/check")
def check(request: Request, answer: Answer):
    """Mark one question. Answers are only sent after the user submits, so they are never in the page source."""
    student = current_student(request)
    if student is None:
        raise HTTPException(status_code=401, detail="Please log in again")
    q = next((q for q in load_questions() if q["id"] == answer.question_id), None)
    if q is None:
        raise HTTPException(status_code=404, detail="Question not found")
    selected = set(answer.selected)
    if not selected or len(selected) > q["select"] or not selected <= set(q["options"]):
        raise HTTPException(status_code=400, detail="Invalid selection")
    score = len(selected & set(q["correct"]))
    record_answer(student, answer.quiz_id, q, score / len(q["correct"]), min(answer.seconds, 3600))
    return {
        "score": score,
        "out_of": len(q["correct"]),
        "correct": q["correct"],
        "explanations": q["explanations"],
        "clues": [c["text"] for c in q["clues"]],
        "solution": templates.get_template("solution.html").render(q=q),
    }
