"""Add `reference_paragraphs` to each question JSON: the text on the slides AFTER the answer table.

Most of it is pasted from paid sources (UpToDate, eTG ...) -> internal reference only, never shown.
Shape: [{"title": "Management overview of ..." or null, "text": "para 1\\npara 2\\n• bullet"}, ...]
Only links, [12] citation markers and emoji are dropped. No other JSON field is touched.

  python -I -X utf8 gp-prep/tools/extract_reference_paragraphs.py gp-prep-samples gp-prep-samples-json [--dry]
"""
import collections
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import pymupdf

MARK = re.compile(r"[✅❌✔✓✗✘]")
VERDICT_LINE = re.compile(r"(?m)^\s*[✅❌✔✓✗✘]?\s*(Incorrect|Correct|Partially correct)\b", re.I)
URL_START = re.compile(r"(https?\s?[:.]\s?//|www\.)\S*", re.I)
URL_PART = re.compile(r"(etgAccess|topicfile|guidelinename|guidelinePage|sectionId|toc_d1e|%20|[?&]\w+=|\.aspx|"
                      r"wp-content|\.(com|org|net|gov|edu)(\.au)?/)", re.I)
JUNK = re.compile(r"[\u2600-\u27BF\U0001F000-\U0001FAFF\uFE0F\uFFFD]")
CITE = re.compile(r"\s*\[\d+(?:\s*[,–-]\s*\d+)*\]")
DOT = r"•▪◦●○■□‣∙·\uf0b7\uf0a7"
BULLET = re.compile(rf"^([{DOT}]|[-–]\s|o\s(?=[A-Z])|\(?\d{{1,2}}[.)]\s?(?=[A-Z]))")
LONE = re.compile(rf"[{DOT}o–-]|\d{{1,2}}[.)]")
FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_LIGATURES & ~pymupdf.TEXT_PRESERVE_IMAGES
SPACE = {"text": " ", "size": 0, "flags": 0, "font": ""}


def tidy(t):
    t = CITE.sub("", JUNK.sub(" ", unicodedata.normalize("NFKC", t)))
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", t))
    return re.sub(r"\s+([.,;:])(?=\s|$)", r"\1", t).strip()


def page_lines(page):
    """Visual lines in reading order: text, size, all-bold, block number. Links removed."""
    out = []
    for bn, b in enumerate(page.get_text("dict", flags=FLAGS)["blocks"]):
        rows = []
        for ln in b.get("lines", []):  # pieces on one baseline are one visual line
            x0, y0, x1, y1 = ln["bbox"]
            last = rows[-1] if rows else None
            if last and min(y1, last["y1"]) - max(y0, last["y0"]) > 0.5 * min(y1 - y0, last["y1"] - last["y0"]):
                last["spans"] += ([SPACE] if x0 - last["x1"] > 1 else []) + ln["spans"]
                last["x1"] = x1
            else:
                rows.append({"y0": y0, "y1": y1, "x1": x1, "spans": list(ln["spans"])})
        in_url = False
        for r in rows:
            raw = "".join(s["text"] for s in r["spans"])
            m = URL_START.search(raw)
            if m:
                after = raw[m.end():]
                raw = raw[:m.start()] + (" " + after if len(after.split()) > 1 and not URL_PART.search(after) else "")
                in_url = True
            elif URL_PART.search(raw) or (in_url and len(raw.split()) == 1):
                continue
            else:
                in_url = False
            text = tidy(raw)
            if not re.search(r"\w", text) and not LONE.fullmatch(text):
                continue
            real = [s for s in r["spans"] if re.search(r"\w", s["text"])]
            out.append({"text": text, "size": max([s["size"] for s in real] or [0]), "block": bn,
                        "bold": bool(real) and all(s["flags"] & 16 or "bold" in s["font"].lower() for s in real)})
    return out


def table_end(texts):
    """Index of the last answer-table slide: last one with verdict lines (else with tick marks)."""
    hit = [i for i, t in enumerate(texts) if VERDICT_LINE.search(t) and (MARK.search(t) or "Rationale" in t)]
    hit = hit or [i for i, t in enumerate(texts) if len(VERDICT_LINE.findall(t)) > 1]
    hit = hit or [i for i, t in enumerate(texts) if MARK.search(t) or "Rationale" in t]
    return max(hit) if hit else None


def page_sections(lines):
    chars = collections.Counter()
    for ln in lines:
        chars[round(ln["size"])] += len(ln["text"])
    body = chars.most_common(1)[0][0]
    out, cur, head_size, block = [], None, None, None
    for i, ln in enumerate(lines):
        t = ln["text"]
        bullet = BULLET.match(t) or LONE.fullmatch(t)
        head = (not bullet and len(t) < 160 and ln["size"] >= body - 0.5 and not re.search(r"[.;,]$", t)
                and (ln["bold"] or ln["size"] > body + 1.5) and i + 1 < len(lines))
        if head and cur and not cur["paras"] and head_size and abs(head_size - ln["size"]) < 1:
            cur["title"] += " " + t  # heading wrapped over two lines
        elif head:
            cur = {"title": t, "paras": []}
            out.append(cur)
            head_size = ln["size"]
        else:
            if cur is None:
                cur = {"title": None, "paras": []}
                out.append(cur)
            p = cur["paras"]
            runs_on = p and not bullet and (ln["block"] == block or (t[0].islower() and p[-1][-1] not in ".:;?!"))
            if p and (LONE.fullmatch(p[-1]) or runs_on):
                p[-1] += " " + t
            else:
                p.append(t)
        block = ln["block"]
    return out


def extract(pdf):
    """Returns (sections, words lost); words lost is None when the PDF has no answer table."""
    doc = pymupdf.open(pdf)
    end = table_end([p.get_text() for p in doc])
    if end is None:
        return [], None
    out, want = [], collections.Counter()
    for i in range(end + 1, len(doc)):
        lines = page_lines(doc[i])
        if not lines:
            continue
        want.update(w for ln in lines for w in re.findall(r"\w+", ln["text"]))
        for s in page_sections(lines):
            text = "\n".join(s["paras"])
            if out and s["title"] and out[-1]["title"] == s["title"]:
                out[-1]["text"] += "\n" + text
            else:
                out.append({"title": s["title"], "text": text})
    got = collections.Counter(re.findall(r"\w+", " ".join(f"{s['title'] or ''} {s['text']}" for s in out)))
    repeated = {w for s in out for w in re.findall(r"\w+", s["title"] or "")}
    lost = sum(c for w, c in (want - got).items() if w not in repeated)
    for s in out:  # a bold sentence wrapped over lines is text, not a heading
        if s["title"] and len(s["title"]) > 60 and s["text"][:1].islower():
            s["title"], s["text"] = None, s["title"] + " " + s["text"]
    return [s for s in out if is_paragraph(s)], lost


def is_paragraph(s):
    """False for a slide that is only a caption or source label ("AFP", "CHECK SLEEP 2020, P.15")."""
    n = len(s["text"].split())
    return n >= 15 or (n >= (5 if BULLET.match(s["text"]) else 8) and (s["title"] or re.search(r"[a-z)][.;](\s|$)", s["text"])) and "=" not in s["text"][:2])


def main():
    src, dst, dry = Path(sys.argv[1]), Path(sys.argv[2]), "--dry" in sys.argv
    n = has = 0
    for pdf in sorted(src.rglob("*.pdf")):
        js = dst / pdf.relative_to(src).with_suffix(".json")
        if not js.exists():
            print("NO JSON", pdf)
            continue
        secs, lost = extract(pdf)
        if lost is None:
            print("no answer table, skipped:", pdf.name)
        elif lost:
            print(f"lost {lost} words:", pdf.name)
        n += 1
        has += bool(secs)
        if not dry:
            q = json.loads(js.read_text(encoding="utf-8"))
            q["reference_paragraphs"] = secs
            tmp = js.with_suffix(".tmp")
            tmp.write_text(json.dumps(q, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, js)  # an interrupted run can never leave half a file
    print(f"{n} JSON files {'checked' if dry else 'updated'}, {has} have reference paragraphs")


if __name__ == "__main__":
    main()
