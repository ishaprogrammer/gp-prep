"""GP Prep Australia - exam preparation site for the RACGP written Fellowship exams (AKT & KFP)."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import SITE_NAME, STATIC_DIR
from app.controllers import dashboard, home, practice, study, exams, david

app = FastAPI(title=SITE_NAME, docs_url=None, redoc_url=None)
# static/ sits at the project root: CloudPanel's nginx serves css/js/svg straight from the site folder.
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(home.router)
app.include_router(practice.router)
app.include_router(dashboard.router)
app.include_router(study.router)
app.include_router(exams.router)
app.include_router(david.router)
