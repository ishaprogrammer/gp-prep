"""David returns Australian study links, never generated medical advice."""
import logging
import os
import re
import time
from collections import deque
from urllib.parse import urlsplit

from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import BASE_DIR
from app.data import load_notes
from app.students import current_student

router = APIRouter()
log = logging.getLogger(__name__)
PROMPT = (BASE_DIR / "prompts" / "david.txt").read_text(encoding="utf-8")
KEY = os.getenv("CLAUDE_API_KEY") or dotenv_values(BASE_DIR.parent / ".env", interpolate=False).get("CLAUDE_API_KEY")
MODEL = os.getenv("DAVID_MODEL", "claude-haiku-4-5-20251001")
# Only these exact hosts (and their www aliases) may leave the server as links.
PUBLISHERS = {
    "racgp.org.au": "RACGP",
    "www1.racgp.org.au": "Australian Journal of General Practice",
    "australianprescriber.tg.org.au": "Australian Prescriber",
    "rch.org.au": "Royal Children’s Hospital Melbourne",
    "immunisationhandbook.health.gov.au": "Australian Immunisation Handbook",
    "health.gov.au": "Australian Department of Health",
    "tga.gov.au": "Therapeutic Goods Administration",
    "pbs.gov.au": "Pharmaceutical Benefits Scheme",
    "safetyandquality.gov.au": "Australian Commission on Safety and Quality in Health Care",
    "sti.guidelines.org.au": "Australian STI Management Guidelines",
    "asthmahandbook.org.au": "Australian Asthma Handbook",
    "heartfoundation.org.au": "Heart Foundation Australia",
    "diabetesaustralia.com.au": "Diabetes Australia",
    "cancer.org.au": "Cancer Council Australia",
}
QUICK = {
    "vertigo": ("vertigo", "bppv", "dizziness", "epley manoeuvre"),
    "migraine-in-teenagers": ("migraine", "migraine in teenagers", "headache"),
    "testicular-torsion": ("testicular torsion", "acute scrotal pain"),
    "urinary-symptoms-in-men": ("luts", "lower urinary tract symptoms", "urinary symptoms in men"),
}
SCOPE = "I only find Australian AKT and KFP study resources. Try a topic such as vertigo."
EMPTY = "I couldn’t confirm a suitable Australian source. Try a more specific study topic."
UNAVAILABLE = "Live search is unavailable. Try one of the study topics above."
PRIVATE = re.compile(r"@|\d{6,}|\b(?:dob|date of birth|medicare number|my patient|my symptoms)\b", re.I)
FOREIGN = re.compile(r"\b(?:NHS|NICE guidelines?|CDC|(?-i:US)|USA|UK|American|British|United States|Canada|Canadian|India|Indian|New Zealand|NZ|overseas|international)\b", re.I)


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=240)


def source(url, title):
    if not isinstance(url, str) or not isinstance(title, str) or not title.strip():
        return None
    if re.search(r"[\s\\\x00-\x1f]", url) or len(url) > 1600:
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.netloc.lower().removeprefix("www.")
    if (parts.scheme != "https" or host not in PUBLISHERS or not parts.path.strip("/")
            or parts.query or re.search(r"/(redirect|out|login|search)(/|$)", parts.path, re.I)):
        return None
    return {"url": url, "title": title.strip()[:180], "publisher": PUBLISHERS[host]}


def quick_links(query):
    term = re.sub(r"^(akt|kfp)\s+", "", query.casefold()).strip(" .?")
    note_id = next((key for key, names in QUICK.items() if term in names), None)
    if not note_id:
        return []
    for note in load_notes():
        if note["id"] == note_id:
            return [link for item in note["sources"]
                    if not item["url"].lower().endswith(".pdf")
                    and (link := source(item["url"], item["title"]))][:3]
    return []


def cited_links(blocks):
    """Only trust URLs present in both tool results and Claude's native citations."""
    results, citations = {}, []
    for block in blocks:
        if block["type"] == "web_search_tool_result":
            items = block["content"]
            if not isinstance(items, list):
                raise ValueError("Web search unavailable")
            for item in items:
                if item["type"] == "web_search_result":
                    link = source(item["url"], item["title"])
                    if link:
                        results[link["url"]] = link
        elif block["type"] == "text":
            if block["text"].strip() == "OUT_OF_SCOPE":
                return SCOPE, []
            if block["text"].strip() == "NO_MATCH":
                return EMPTY, []
            citations.extend(c["url"] for c in block.get("citations") or []
                             if c["type"] == "web_search_result_location")
    links = [results[url] for url in dict.fromkeys(citations) if url in results][:3]
    return ("Australian study links for your revision." if links else EMPTY), links


async def search_claude(query):
    # Existing installations can still serve exams and quick links while upgrading.
    try:
        import httpx
    except ImportError:
        log.error("Install the packages in requirements.txt to enable David live search")
        raise HTTPException(503, UNAVAILABLE)
    payload = {
        "model": MODEL, "max_tokens": 650, "system": PROMPT,
        "messages": [{"role": "user", "content": query}],
        "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 1,
                   "allowed_domains": list(PUBLISHERS),
                   "user_location": {"type": "approximate", "country": "AU", "timezone": "Australia/Sydney"}}],
    }
    headers = {"x-api-key": KEY, "anthropic-version": "2023-06-01"}
    try:
        async with httpx.AsyncClient(timeout=18, follow_redirects=False) as client:
            response = await client.post("https://api.anthropic.com/v1/messages", json=payload, headers=headers)
            response.raise_for_status()
            return cited_links(response.json()["content"])
    except httpx.HTTPStatusError as exc:
        log.warning("David search HTTP status %d", exc.response.status_code)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        log.warning("David search failed or returned an unusable result")
    raise HTTPException(503, UNAVAILABLE)


@router.post("/api/david")
async def david(request: Request, search: Search):
    user = current_student(request)
    if not user:
        raise HTTPException(401, "Log in again to search.")
    query = " ".join(search.query.split())
    if not query or PRIVATE.search(query) or "://" in query:
        raise HTTPException(400, "Enter a study topic only. Leave out patient details and links.")
    if FOREIGN.search(query) or query.casefold() in {"hello", "hi", "hey", "thanks"}:
        message, links = SCOPE, []
    elif links := quick_links(query):
        message = "From your Australian study references."
    else:
        if not KEY:
            raise HTTPException(503, UNAVAILABLE)
        now = time.monotonic()
        searches = user.setdefault("david_searches", deque())
        while searches and searches[0] <= now - 60:
            searches.popleft()
        if len(searches) >= 6 or user.get("david_busy"):
            raise HTTPException(429, "Please wait a moment before searching again.")
        searches.append(now)
        user["david_busy"] = True
        try:
            message, links = await search_claude(query)
        finally:
            user["david_busy"] = False
    return JSONResponse({"message": message, "links": links}, headers={"Cache-Control": "no-store"})
