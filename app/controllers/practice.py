"""Practice pages: /practice/<subject>/<akt, kfp or both>, with ?topic=<topic> for one topic only.

/practice/all/<exam> is the quick quiz, mixed from every subject. Only for students who are logged in.
"""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.config import EXAMS, templates
from app.credits import price
from app.data import count_by_exam, load_questions, load_subjects, note_for_topic, topic_slug
from app.quick import sample
from app.stats import EXAM_PACE
from app.students import current_student, is_open, open_quiz, record_answer

router = APIRouter(prefix="/practice")

QUICK_QUIZ = {"id": "all", "name": "Quick quiz", "topics": []}


class Answer(BaseModel):
    question_id: str
    selected: list[str]
    quiz_id: str = Field("", max_length=40)
    seconds: int = Field(0, ge=0)


def find_quiz(subject_id: str, exam: str, topic: str | None, saved_ids=None) -> dict:
    """The subject, topic and questions for one practice page."""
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

    if saved_ids is None:
        questions = sample(in_scope, exam)
    else:
        by_id = {q["id"]: q for q in in_scope}
        if not set(saved_ids) <= by_id.keys():
            raise HTTPException(409, "A question in this quiz is no longer available.")
        questions = [by_id[i] for i in saved_ids]
    return {
        "subject": subject,
        "topic": topic_name,
        "topic_query": f"?topic={topic}" if topic else "",
        "exam": exam,
        "questions": questions,
        "price": price(questions),
        "counts": count_by_exam(in_scope),
        "subject_total": count_by_exam(in_subject)[exam],
    }


@router.get("/{subject_id}/{exam}", response_class=HTMLResponse)
def practice(request: Request, subject_id: str, exam: str, topic: str | None = None, quiz: str = ""):
    """The quiz, once it has been started. Before that, the page asks to use the credits."""
    student = current_student(request)
    if student is None:
        page = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse("/login?next=" + quote(page), status_code=303)
    opened = is_open(student, quiz, (subject_id, exam, topic))
    saved = student["open_quizzes"][quiz]["ids"] if opened else None
    page = find_quiz(subject_id, exam, topic, saved)
    page["quiz_id"] = quiz if opened else None
    page["exam_seconds"] = EXAM_PACE
    page["note"] = note_for_topic(subject_id, page["topic"]) if topic else None
    return templates.TemplateResponse(request, "practice.html", page)


@router.post("/{subject_id}/{exam}/start")
def start(request: Request, subject_id: str, exam: str, topic: str | None = None):
    """Use the credits and open the quiz."""
    student = current_student(request)
    if student is None:
        return RedirectResponse("/login", status_code=303)
    page = find_quiz(subject_id, exam, topic)
    address = f"/practice/{subject_id}/{exam}{page['topic_query']}"
    quiz_id = None
    if page["questions"]:
        quiz_id = open_quiz(student, page["topic"] or page["subject"]["name"], (subject_id, exam, topic), page["price"]["total"])
    if quiz_id:
        student["open_quizzes"][quiz_id]["ids"] = [q["id"] for q in page["questions"]]
        address += ("&" if topic else "?") + f"quiz={quiz_id}"
    return RedirectResponse(address, status_code=303)


@router.post("/check")
def check(request: Request, answer: Answer):
    """Mark one question. Answers are only sent after the user submits, so they are never in the page source."""
    student = current_student(request)
    if student is None:
        raise HTTPException(status_code=401, detail="Please log in again")
    opened = student["open_quizzes"].get(answer.quiz_id, {})
    if answer.question_id not in opened.get("ids", ()):
        raise HTTPException(403, "This question is not in the current quiz.")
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
        "solution": templates.get_template("solution.html").render(q=q, note=note_for_topic(q["subject_id"], q["topic"])),
    }
