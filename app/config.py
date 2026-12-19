"""Paths, site text and the shared template engine."""

import time
from functools import lru_cache
from pathlib import Path

from fastapi.templating import Jinja2Templates
from markupsafe import Markup

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
STATIC_DIR = BASE_DIR.parent / "static"

SITE_NAME = "GP Prep Australia"
SITE_TAGLINE = "Preparation for the RACGP Fellowship written exams - AKT & KFP"

# The exam switch. "both" shows AKT and KFP questions together.
EXAMS = {
    "akt": {"code": "AKT", "name": "Applied Knowledge Test"},
    "kfp": {"code": "KFP", "name": "Key Feature Problem"},
    "both": {"code": "Both", "name": "AKT and KFP"},
}


@lru_cache(maxsize=1)
def _newest_file(second: int) -> str:
    return str(max(int(f.stat().st_mtime) for f in STATIC_DIR.rglob("*") if f.is_file()))


def asset_version() -> str:
    """Changes whenever a static file changes. Added to css/js links as ?v=...
    because the server tells browsers to cache static files for years. Checked once a second."""
    return _newest_file(int(time.time()))


def icon(name: str, sprite: str = "ui") -> Markup:
    """An icon from static/img/ui.svg, or a subject icon from static/img/subjects.svg."""
    link = f"/static/img/{sprite}.svg?v={asset_version()}#{name}"
    return Markup('<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><use href="{}"/></svg>').format(link)


templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.globals.update(site_name=SITE_NAME, site_tagline=SITE_TAGLINE, exams=EXAMS, asset_version=asset_version, icon=icon)
