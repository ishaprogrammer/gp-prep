"""Conversational study support with Australian references for clinical topics."""
import logging
import os
import re
import secrets
import time
from collections import deque
from urllib.parse import urlsplit

from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import BASE_DIR
from app.data import load_notes, load_subjects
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
SCOPE = "I can’t help with that particular request. I can discuss a general study topic or help you prepare with practice material."
CLARIFY = "Could you tell me a little more about what you’d like help with?"
CAPABILITIES = ("I can explain concepts in plain English, help plan your revision and find Australian AKT and KFP resources. "
                "I can also answer everyday questions or help you draft a message. What would you like to start with?")
EMPTY = "I couldn’t verify an Australian reference for that. Which part would you like to focus on?"
UNAVAILABLE = "I can’t reach the study service right now. You can still choose a topic above for saved reading."
READING_TIPS = {
    "vertigo": "The RACGP guide focuses on the Epley manoeuvre. For a broader overview, start with the article on dizziness. Which one shall we discuss?",
    "migraine-in-teenagers": "Try comparing the headache guide with the migraine article. What clues would you look for in a case?",
    "testicular-torsion": "As you read the guide, pick out the clues that would change your next step. Want to discuss one of them?",
    "urinary-symptoms-in-men": "Start with the RACGP guide. Can you explain one self-management option in your own words?",
}
PRIVATE = re.compile(r"@|\d{6,}|\b(?:dob|date of birth|medicare number|my patient|my symptoms)\b", re.I)
FOREIGN = re.compile(r"\b(?:NHS|NICE guidelines?|CDC|(?-i:US)|USA|UK|American|British|United States|Canada|Canadian|India|Indian|New Zealand|NZ|overseas|international)\b", re.I)
FOREIGN_GUIDANCE = re.compile(r"\b(?:guidance|guidelines?|protocols?|medical advice|prescribing|NHS|CDC|NICE|clinical recommendations?)\b", re.I)
# A study timetable can mention weeks or hours. Clinical thresholds belong in the reading.
TIME_THRESHOLD = re.compile(r"\b\d+\s*(?:hours?|hrs?|days?|weeks?|months?)\b", re.I)
CLINICAL_DETAIL = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|µg|ml|mmol|mmhg)\b"
    r"|\b(?:rules? out|definitely (?:means|indicates)|you (?:must|should) (?:take|prescribe|stop taking)"
    r"|(?:need|require|start|stop|initiate|increase|decrease) [^.!?]{0,40}\b(?:treatment|therapy|medication))\b", re.I)
NEEDS_READING = re.compile(
    r"\b(?:diagnos(?:is|e|tic)|treatment|symptoms?|doses?|prescri(?:be|ption)|medications?|"
    r"contraindications?|(?:questions?|exams?) (?:will|always|require)|pass mark|"
    r"first.line (?:drug|therapy)|clinical features?|patients? with|medical advice)\b", re.I)


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=240)
    conversation: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


def small_talk(query, history):
    """Answer common short messages immediately, even without a live search."""
    text = re.sub(r"[^\w]+", " ", query.casefold()).strip()
    text = re.sub(r"\bu\b", "you", text)
    text = re.sub(r"^(?:david |please )|(?: david| please)$", "", text)
    if re.fullmatch(r"(hi+|hey+|hello+|hi there|hey there|g day|gday|good (morning|afternoon|evening))", text):
        if history:
            return "Hello again! How can I help?"
        return "Hello! I’m David. How can I help you today?"
    if re.fullmatch(r"(?:(?:hi|hello|hey) (?:david )?)?(how are you(?: doing)?|how s it going|how are u|how r u|what s up)", text):
        return "I’m ready to help, thanks for asking. How are you going today?"
    if text in {"thanks", "thank you", "thanks a lot", "thank you so much", "cheers", "thx"}:
        return "You’re welcome! I’m here if you have another question."
    if text in {"bye", "goodbye", "see you", "see you later"}:
        return "See you next time. Good luck with your revision!"
    if text in {"who are you", "who is david", "what is your name", "what s your name"}:
        return "I’m David, the AI assistant for GP Prep Australia. " + CAPABILITIES
    action = re.fullmatch(
        r"(?:how (?:do|can|should) i |can i |how to )(save|schedule) "
        r"(?:(?:a|an|the|my|this) )?(?:exam|paper|exam paper)(?: here| for later)?", text)
    if action:
        if action[1] == "save":
            return ("In Build an exam, set up your paper. Under Start time, choose Save for later, "
                    "then select Save plan. You’ll find it under My papers. The timer won’t start until you begin.")
        return ("In Build an exam, choose Schedule for later under Start time. "
                "Select the date and Sydney time, confirm them, then choose Schedule paper.")
    if re.fullmatch(
        r"(?:(?:hi+|hello|hey+) (?:david )?)?"
        r"(?:help|what (?:all )?can you (?:do(?: for (?:me|us))?|help(?: me| us)? with)"
        r"|how (?:can|could|do) you (?:help|assist|support)(?: me| us)?"
        r"|what (?:are your (?:features|capabilities)|do you do)|can you help(?: me)?)", text
    ):
        return CAPABILITIES
    if text in {"ok", "okay", "cool", "great", "nice", "sounds good"} and not history:
        return "What would you like to work on first?"
    return None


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


def quick_reading(query):
    term = re.sub(r"^(akt|kfp)\s+", "", query.casefold()).strip(" .?")
    note_id = next((key for key, names in QUICK.items() if term in names), None)
    if not note_id:
        return None
    for note in load_notes():
        if note["id"] == note_id:
            links = [link for item in note["sources"]
                     if not item["url"].lower().endswith(".pdf")
                     and (link := source(item["url"], item["title"]))][:3]
            if links:
                return READING_TIPS[note_id], links
    return None


def study_subject(query):
    """Recognise a subject-only request without rewriting more specific questions."""
    term = re.sub(r"^(?:please )?(?:find (?:me )?)?(?:study )?(?:resources|links|materials) (?:for|on|about) ",
                  "", query.casefold()).strip(" .?!")
    term = re.sub(r"^(?:akt|kfp) ", "", term)
    if term == "resporatory":
        term = "respiratory"
    return next((s["name"] for s in load_subjects() if term == s["name"].casefold()), None)


def study_query(query):
    name = study_subject(query)
    if not name:
        return query
    focus = "respiratory health, asthma and COPD" if name == "Respiratory" else name
    return f"Find Australian GP revision links for {focus}. Search for the RACGP curriculum unit and clinical guides."


def respiratory_links(links):
    """Supplement a broad subject search with checked reading from two publishers."""
    reading = [
        source("https://www.rch.org.au/clinicalguide/guideline_index/Acute_asthma/",
               "Acute asthma in children"),
        source("https://australianprescriber.tg.org.au/articles/establishing-a-national-standard-to-achieve-better-outcomes-for-people-living-with-chronic-obstructive-pulmonary-disease.html",
               "National standards for COPD care"),
    ]
    unique = []
    for link in [*links, *reading]:
        if link and not any(link["url"] == x["url"] or link["title"] == x["title"] for x in unique):
            unique.append(link)
    return unique[:3]


def concise_reply(body, clinical=True):
    """Keep a short introduction. Leave detailed recommendations to the reading."""
    sentences = []
    length = 0
    limit = 540 if clinical else 1600
    for sentence in re.split(r"(?<=[.!?])\s+", body):
        length += len(sentence) + 1
        if length > limit + 1 or CLINICAL_DETAIL.search(sentence) or (clinical and TIME_THRESHOLD.search(sentence)):
            break
        sentences.append(sentence)
    return re.sub(r"\s+\d+\.$", "", " ".join(sentences))


def cited_links(blocks):
    """Keep prose separate from source cards, which require matching search citations."""
    results, citations, parts = {}, [], []
    search_failed = False
    searched = False
    for block in blocks:
        if block["type"] == "web_search_tool_result":
            # Discard any preamble before a tool call, but keep earlier cited results.
            if not searched:
                parts.clear()
            searched = True
            items = block["content"]
            if not isinstance(items, list):
                # A failed follow-up must not erase citations from the first search.
                search_failed = True
                continue
            for item in items:
                if item["type"] == "web_search_result":
                    link = source(item["url"], item["title"])
                    if link:
                        results[link["url"]] = link
        elif block["type"] == "text":
            text = block["text"]
            if text.strip() == "OUT_OF_SCOPE":
                return SCOPE, []
            if text.strip() == "NO_MATCH":
                return (EMPTY if searched else CLARIFY), []
            parts.append(text)
            citations.extend(c["url"] for c in block.get("citations") or []
                             if c["type"] == "web_search_result_location")
    links = [results[url] for url in dict.fromkeys(citations) if url in results][:3]
    if search_failed and not links:
        raise ValueError("Web search unavailable")
    reply = " ".join("".join(parts).replace("**", "").split())
    label = re.match(r"^(CHAT|STUDY|(?i:chat|study)(?=\s*[:–—]))(?:\s*[:–—]\s*|\s+)", reply)
    kind = label[1].upper() if label else None
    body = reply[label.end():].strip() if label else reply
    # Plain replies are valid for conversation. A search or citation always requires
    # the full source validation below, even if the model labels it as chat.
    conversation = not searched and not citations and kind != "STUDY"
    # Never expose raw tool output, invented URLs or markup in chat.
    body = concise_reply(body, clinical=not conversation)
    usable = body and not re.search(
        r"https?:|www\.|\w+\.(?:org|gov|com|net|au)\b|[<>\[\]`]|OUT_OF_SCOPE|NO_MATCH", body, re.I)
    if usable and conversation:
        if NEEDS_READING.search(body):
            return "I’d like to check that against Australian guidance. Which clinical topic or exam should I look up?", []
        return body, []
    if links:
        shown = {link["url"] for link in links}
        if usable and kind == "STUDY" and set(citations) <= shown:
            return body, links
        return "Here’s some Australian reading. Which part would you like to discuss?", links
    return (CLARIFY if conversation else EMPTY), []


async def search_claude(query, history=()):
    # Existing installations can still serve exams and quick links while upgrading.
    try:
        import httpx
    except ImportError:
        log.error("Install the packages in requirements.txt to enable David live search")
        raise HTTPException(503, UNAVAILABLE)
    payload = {
        "model": MODEL, "max_tokens": 650, "system": PROMPT,
        "messages": [*history, {"role": "user", "content": study_query(query)}],
        "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 2,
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
        raise HTTPException(400, "Please leave out personal details and links. We can discuss the general study topic.")
    # The browser keeps only a random ID for the current page. Never trust client-supplied chat history.
    now = time.monotonic()
    chats = user.setdefault("david_chats", {})
    for key in list(chats):
        if now - chats[key][0] > 1200:
            del chats[key]
    chat_id = search.conversation if search.conversation in chats else secrets.token_hex(16)
    history = chats.get(chat_id, (now, []))[1]
    foreign = FOREIGN.search(query) and FOREIGN_GUIDANCE.search(query)
    if foreign:
        message, links = "I use Australian guidance for exam prep. Tell me the topic and I’ll help find Australian reading.", []
    elif greeting := small_talk(query, history):
        message, links = greeting, []
    elif reading := quick_reading(query):
        message, links = reading
    else:
        if not KEY:
            raise HTTPException(503, UNAVAILABLE)
        searches = user.setdefault("david_searches", deque())
        while searches and searches[0] <= now - 60:
            searches.popleft()
        if len(searches) >= 6 or user.get("david_busy"):
            raise HTTPException(429, "Please wait a moment before searching again.")
        searches.append(now)
        user["david_busy"] = True
        try:
            message, links = await search_claude(query, history)
            if message != SCOPE and study_subject(query) == "Respiratory":
                links = respiratory_links(links)
                if message == EMPTY:
                    message = "We can start with childhood asthma or COPD. Which would you like to explore first?"
        finally:
            user["david_busy"] = False
    if message not in (SCOPE, EMPTY) and not foreign:
        # Keep the last three turns per chat, including the order of the reading cards.
        titles = [f"{i}. {link['publisher']} – {link['title']}" for i, link in enumerate(links, 1)]
        turn = [{"role": "user", "content": query},
                {"role": "assistant", "content": "\n".join([message, *titles])}]
        chats.pop(chat_id, None)
        chats[chat_id] = (now, history[-4:] + turn)
        if len(chats) > 4:
            del chats[next(iter(chats))]
    return JSONResponse({"message": message, "links": links, "conversation": chat_id},
                        headers={"Cache-Control": "no-store"})
