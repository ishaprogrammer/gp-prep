"""Paths, site text and the shared template engine."""

from pathlib import Path

from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
STATIC_DIR = BASE_DIR.parent / "static"

SITE_NAME = "GP Prep Australia"
SITE_TAGLINE = "Preparation for the RACGP Fellowship written exams - AKT & KFP"

# The exam switch. "both" shows AKT and KFP questions together.
EXAMS = {
    "akt": {"code": "AKT", "name": "Applied Knowledge Test", "hint": "Single best answer"},
    "kfp": {"code": "KFP", "name": "Key Feature Problem", "hint": "Case with several key answers"},
    "both": {"code": "Both", "name": "AKT and KFP", "hint": "Each question shows its exam"},
}


def asset_version() -> str:
    """Changes whenever a static file changes. Added to css/js links as ?v=...
    because the server tells browsers to cache static files for years."""
    return str(max(int(f.stat().st_mtime) for f in STATIC_DIR.rglob("*") if f.is_file()))


templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.globals.update(site_name=SITE_NAME, site_tagline=SITE_TAGLINE, exams=EXAMS, asset_version=asset_version)
