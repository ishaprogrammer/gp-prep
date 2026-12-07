"""GP Prep Australia - exam preparation site for the RACGP written Fellowship exams (AKT & KFP)."""

import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR.parent / "data" / "subjects.json"
STATIC_DIR = BASE_DIR.parent / "static"

SITE_NAME = "GP Prep Australia"
SITE_TAGLINE = "Preparation for the RACGP Fellowship written exams - AKT & KFP"

app = FastAPI(title=SITE_NAME, docs_url=None, redoc_url=None)
# static/ sits at the project root: CloudPanel's nginx serves css/js/svg straight from the site folder.
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def asset_version() -> str:
    """Changes whenever a static file changes. Added to css/js links as ?v=...
    because the server tells browsers to cache static files for years."""
    return str(max(int(f.stat().st_mtime) for f in STATIC_DIR.rglob("*") if f.is_file()))


def load_subjects() -> list[dict]:
    """Read the subject list on every request so edits to the JSON show without a restart."""
    with DATA_FILE.open(encoding="utf-8") as f:
        return json.load(f)["subjects"]


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "site_name": SITE_NAME,
            "site_tagline": SITE_TAGLINE,
            "subjects": load_subjects(),
            "v": asset_version(),
        },
    )


@app.get("/api/subjects")
def api_subjects():
    return load_subjects()


@app.get("/health")
def health():
    return {"status": "ok"}
