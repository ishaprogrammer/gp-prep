"""Turn AcademiQ answer-slide PDFs (Keynote exports) into structured JSON samples.

Folder layout expected:  <root>/<AKT|KFP>/<quiz name>/<anything> - NNNN Patient Name.pdf

    python tools/extract_quiz_pdfs.py ../gp-prep-samples

Writes <root>/json/<TYPE>_<quiz>.json, <root>/json/all_questions.json and
<root>/json/extract_report.txt (questions that need a manual look).
"""

import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import pypdf

OPTION_ANCHOR = re.compile(r"^([A-Z])\.$")
ROW_LETTER = re.compile(r"^([A-Z])(?:\.?\s+(.*)|\.?)$")
MARK = re.compile(r"\s*\((\d+)\)\s*$")
MAX_MARK = re.compile(r"Max\.?\s*(\d+)", re.I)
TICKS = {"✅": "Correct", "✔": "Correct", "✓": "Correct", "❌": "Incorrect", "✗": "Incorrect", "✘": "Incorrect"}
VERDICT = re.compile(r"^\s*(✅|✔|✓|❌|✗|✘|Partially correct|Incorrect|Correct)", re.I)
ANY_VERDICT = re.compile(r"Correct|Incorrect|✅|✔|✓|❌|✗|✘")
HEADERS = ("Rationale", "Explanation", "Answer", "Option", "Letter")
URL = re.compile(r"https?://\S+")
SELECT_N = re.compile(r"\b(ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT)\s*\((\d+)\)", re.I)


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    # glyphs with no unicode mapping (curly quotes in these exports) arrive as U+FFFD
    return text.replace(" ", " ").replace("�", "'")


def page_fragments(page) -> list[tuple[float, float, str]]:
    """Text pieces with their position (x, y). y grows upwards in PDF space."""
    frags = []

    def visit(text, cm, tm, font_dict, font_size):
        if text and text.strip():
            m = pypdf.mult(tm, cm)
            frags.append((m[4], m[5], norm(text)))

    page.extract_text(visitor_text=visit)
    return frags


def join_lines(frags) -> str:
    """Join fragments top-to-bottom, left-to-right; same-line pieces are concatenated as-is
    (split ligatures such as 'de' + 'fi' + 'ciency' rejoin correctly)."""
    rows: list[list] = []
    for x, y, t in sorted(frags, key=lambda f: (-f[1], f[0])):
        if rows and abs(rows[-1][0] - y) < 3:
            rows[-1][1].append((x, t))
        else:
            rows.append([y, [(x, t)]])
    lines = ["".join(t for _, t in sorted(parts, key=lambda p: p[0])).strip() for _, parts in rows]
    return re.sub(r"\s+", " ", " ".join(l for l in lines if l)).strip()


def option_anchors(frags):
    return [(x, y, OPTION_ANCHOR.match(t.strip()).group(1)) for x, y, t in frags if OPTION_ANCHOR.match(t.strip())]


def owner(anchors, x, y):
    """The option anchor a text piece belongs to: nearest option column to its left,
    on the anchor's line or below it (whole lines, including pieces split by ligatures)."""
    cols = sorted({round(a[0]) for a in anchors})
    left = [c for c in cols if c < x - 2]
    if not left:
        return None
    col = left[-1]
    cands = [a for a in anchors if abs(round(a[0]) - col) <= 3 and a[1] - y > -4]
    return min(cands, key=lambda a: a[1] - y) if cands else None


def parse_question_page(frags):
    """Stem + options from a question slide."""
    anchors = option_anchors(frags)
    opt_frags = {a[2]: [] for a in anchors}
    stem = []
    for x, y, t in frags:
        if OPTION_ANCHOR.match(t.strip()):
            continue
        a = owner(anchors, x, y)
        if a:
            opt_frags[a[2]].append((x, y, t))
        else:
            stem.append((x, y, t))
    options = {k: MARK.sub("", join_lines(v)).rstrip(" .") for k, v in sorted(opt_frags.items())}
    return join_lines(stem), options


def parse_marks_page(frags):
    """KFP marked slide: '(1)' after correct options and 'Max.N'."""
    marks, max_marks = {}, None
    anchors = option_anchors(frags)
    for x, y, t in frags:
        mm = MAX_MARK.search(t)
        if mm:
            max_marks = int(mm.group(1))
        m = MARK.search(t)
        if m and not OPTION_ANCHOR.match(t.strip()):
            a = owner(anchors, x, y)
            if a:
                marks[a[2]] = int(m.group(1))
    return marks, max_marks


def parse_rationale_page(frags):
    """Answer table: letter column (letter may carry the option text), option column, rationale column."""
    verdict_x = [x for x, y, t in frags if VERDICT.match(t)]
    if not verdict_x:
        return {}
    # most verdicts start the rationale column; an option that begins with "Correct ..." must not move it
    med = sorted(verdict_x)[len(verdict_x) // 2]
    rat_x = min(x for x in verdict_x if abs(x - med) <= 15)
    # when the ❌/✅ mark is its own piece just left of "Incorrect ...", wrapped lines start under the mark
    marks_x = [x for x, y, t in frags if t.strip() in TICKS and rat_x - 30 <= x < rat_x]
    if marks_x:
        rat_x = min(marks_x)
    header_y = max((y for x, y, t in frags if t.strip() in HEADERS), default=None)
    letters = []
    for x, y, t in frags:
        m = ROW_LETTER.match(t.strip())
        if m and x < rat_x - 150 and (header_y is None or y < header_y - 2):
            letters.append((x, y, m.group(1), m.group(2) or ""))
    if len(letters) < 2:
        return {}
    # row letters share one column; stray capitals ("Q fever", "O2") sit further right
    first_x = min(l[0] for l in letters)
    letters = [l for l in letters if l[0] - first_x <= 25]
    letter_x = max(l[0] for l in letters)
    rows = {l[2]: {"option": [(l[0] + 30, l[1], l[3])] if l[3] else [], "rationale": []} for l in letters}
    top = header_y - 2 if header_y is not None else max(l[1] for l in letters) + 80
    bottom = min(l[1] for l in letters) - 80
    letter_pos = {(l[0], l[1]) for l in letters}
    # verdict lines (top line of each explanation cell), each tied to the nearest row letter
    verdict_rows = []
    for vx, vy, vt in frags:
        if VERDICT.match(vt) and rat_x - 5 <= vx <= rat_x + 40 and bottom < vy < top and not any(abs(vy - r[0]) < 4 for r in verdict_rows):
            verdict_rows.append((vy, min(letters, key=lambda l: abs(l[1] - vy))[2]))
    for x, y, t in frags:
        s = t.strip()
        if (x, y) in letter_pos or URL.match(s) or s in HEADERS:
            continue
        if (header_y is not None and y >= header_y - 2) or not (bottom < y < top) or x <= letter_x + 5:
            continue
        if x >= rat_x - 5:
            # an explanation cell starts with its verdict (❌/✅/Correct/Incorrect): a wrapped line belongs to
            # the closest verdict above it, whether the row letter is centred or top-aligned
            above = [v for v in verdict_rows if v[0] >= y - 3]
            row = above and min(above, key=lambda v: v[0])[1]
            rows[row or min(letters, key=lambda l: abs(l[1] - y))[2]]["rationale"].append((x, y, t))
        else:
            rows[min(letters, key=lambda l: abs(l[1] - y))[2]]["option"].append((x, y, t))
    out = {}
    for letter, parts in rows.items():
        rationale = join_lines(parts["rationale"])
        v = VERDICT.match(rationale)
        verdict = None
        if v:
            word = v.group(1)
            verdict = TICKS.get(word) or word.capitalize()
            if word in TICKS:
                rationale = rationale[v.end():].strip()
                rationale = re.sub(r"^(Correct|Incorrect)\s*[–—:.\-]?\s*", "", rationale, flags=re.I)
        out[letter] = {
            "option": MARK.sub("", join_lines(parts["option"])).rstrip(" ."),
            "verdict": verdict,
            "rationale": rationale,
        }
    return out


def extract(pdf: Path, qtype: str, quiz: str) -> dict:
    reader = pypdf.PdfReader(str(pdf))
    pages = [page_fragments(p) for p in reader.pages]
    m = re.search(r"(\d{4})[\s_]+(.+?)\s*\.pdf$", pdf.name)
    qid, patient = (m.group(1), m.group(2).replace("_", " ").strip()) if m else (None, pdf.stem)

    stem, options = parse_question_page(pages[0])
    if len(options) < 3:  # options on the next slide ("options from the list (next slide)")
        for frags in pages[1:]:
            _, later = parse_question_page(frags)
            if len(later) >= 3:
                options = later
                break

    marks, max_marks, rationale = {}, None, {}
    for frags in pages[1:]:
        text = " ".join(t for _, _, t in frags)
        # the table can run over several slides; continuation slides may have no header row
        if ANY_VERDICT.search(text) and (rationale or any(h in text for h in ("Rationale", "Explanation"))):
            for letter, row in parse_rationale_page(frags).items():
                rationale.setdefault(letter, row)
        if qtype == "KFP" and not marks and MAX_MARK.search(text):
            marks, max_marks = parse_marks_page(frags)

    # some tables skip or repeat a letter: re-key rows by matching the option text they repeat
    relabelled = False
    if options and rationale and set(rationale) != set(options):
        keyed = {}
        for letter, row in rationale.items():
            best, score = None, 0.0
            for ol, ot in options.items():
                r = SequenceMatcher(None, row["option"].lower(), ot.lower()).ratio()
                if r > score:
                    best, score = ol, r
            if best and score >= 0.8 and best not in keyed:
                keyed[best] = row
        if len(keyed) >= len(options) - 1:
            rationale, relabelled = keyed, True

    # options only shown inside the answer table
    if not options and rationale:
        options = {k: v["option"] for k, v in rationale.items() if v["option"]}

    references = sorted({URL.match(t.strip()).group(0) for f in pages for _, _, t in f if URL.match(t.strip())})
    image_slides = [i + 1 for i, f in enumerate(pages) if sum(len(t) for _, _, t in f) < 80]
    correct = sorted(k for k, v in rationale.items() if v["verdict"] == "Correct")
    sel = SELECT_N.search(stem)

    issues = []
    if not options:
        issues.append("no options found")
    if not rationale:
        issues.append("no answer table found (may be an image)")
    elif set(rationale) != set(options):
        issues.append(f"answer-table letters {''.join(sorted(rationale))} != options {''.join(sorted(options))}")
    if relabelled:
        issues.append("source table letters were wrong; rows matched to options by text (check)")
    if rationale and not correct:
        issues.append("no option marked Correct")
    if qtype == "AKT" and correct and len(correct) != 1:
        issues.append(f"AKT with {len(correct)} correct options")
    if qtype == "KFP":
        if marks and correct and sorted(marks) != correct:
            issues.append(f"marked {''.join(sorted(marks))} != Correct in table {''.join(correct)}")
        if sel and max_marks and int(sel.group(2)) != max_marks:
            issues.append(f"asks for {sel.group(2)} but Max.{max_marks}")

    return {
        "source_id": qid,
        "patient": patient,
        "type": qtype,
        "topic": quiz or None,
        "stem": stem,
        "select": int(sel.group(2)) if sel else (1 if qtype == "AKT" else None),
        "options": options,
        "correct": correct,
        "marks": marks or None,
        "max_marks": max_marks,
        "rationale": {k: {"verdict": v["verdict"], "text": v["rationale"]} for k, v in rationale.items()},
        "references": references,
        "image_slides": image_slides,
        "slides": len(pages),
        "file": f"{qtype}/{quiz}/{pdf.name}",
        "issues": issues,
    }


def main(root: Path):
    out_dir = root / "json"
    out_dir.mkdir(exist_ok=True)
    everything, report = [], []
    for qtype_dir in sorted(p for p in root.iterdir() if p.is_dir() and p.name in ("AKT", "KFP")):
        # PDFs straight in AKT/ or KFP/ (codename quizzes) plus one level of topic folders (AKT/Respiratory/)
        groups = [(qtype_dir, "")] + [(d, d.name) for d in sorted(qtype_dir.iterdir()) if d.is_dir()]
        for folder, topic in groups:
            items = []
            for pdf in sorted(folder.glob("*.pdf")):
                rel = f"{qtype_dir.name}/{topic + '/' if topic else ''}{pdf.name}"
                try:
                    q = extract(pdf, qtype_dir.name, topic)
                    q["file"] = rel
                except Exception as e:  # keep going, report it
                    q = {"file": rel, "issues": [f"failed: {e!r}"]}
                items.append(q)
                if q["issues"]:
                    report.append(f"{q['file']}: {'; '.join(q['issues'])}")
            if items:
                name = f"{qtype_dir.name}_{topic or 'general'}"
                (out_dir / f"{name}.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"{qtype_dir.name}/{topic or '(no topic)'}: {len(items)} questions")
            everything.extend(items)

    seen, unique = set(), []
    for q in everything:
        key = (q.get("type"), q.get("source_id"))
        if q.get("source_id") and key in seen:
            continue
        seen.add(key)
        unique.append(q)
    (out_dir / "all_questions.json").write_text(json.dumps(unique, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "extract_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"Total {len(everything)} files, {len(unique)} unique questions, {len(report)} need a look")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "."))
