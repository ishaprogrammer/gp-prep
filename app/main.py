"""GP Prep Australia - subject tree for the RACGP written Fellowship exams (AKT & KFP)."""

import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR.parent / "data" / "subjects.json"

SITE_NAME = "GP Prep Australia"
SITE_TAGLINE = "Preparation for the RACGP Fellowship written exams - AKT & KFP"

app = FastAPI(title=SITE_NAME, docs_url=None, redoc_url=None)
# static/ sits at the project root: CloudPanel's nginx serves css/js/svg straight from the site folder.
app.mount("/static", StaticFiles(directory=BASE_DIR.parent / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def load_subjects() -> list[dict]:
    """Read the subject list on every request so edits to the JSON show without a restart."""
    with DATA_FILE.open(encoding="utf-8") as f:
        return json.load(f)["subjects"]


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    subjects = load_subjects()
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "site_name": SITE_NAME,
            "site_tagline": SITE_TAGLINE,
            "subjects": subjects,
            "topic_total": sum(len(s["topics"]) for s in subjects),
        },
    )


@app.get("/api/subjects")
def api_subjects():
    return load_subjects()


@app.get("/health")
def health():
    return {"status": "ok"}
