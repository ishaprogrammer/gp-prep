"""Convert every AcademiQ answer PDF into one JSON file, in one pass.

  python -I gp-prep/tools/pdfs_to_json.py gp-prep-samples gp-prep-samples-json

Same folder layout as the source (AKT/..., KFP/...), <name>.pdf -> <name>.json.
Each JSON: question, options, correct answer(s), marks, rationale, source links
(each checked once: open / locked / dead / unclear), and PNG screenshots of the
question slide plus every slide that holds a real picture (charts, photos, ECGs, tables
drawn as images). Logos/backgrounds that repeat across many PDFs are ignored.
"""
import hashlib
import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

import pypdf  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402
import requests  # noqa: E402
from extract_quiz_pdfs import extract  # noqa: E402

URL_RE = re.compile(r"https?://[^\s<>\"']+")
CREDIT_RE = re.compile(r"[^.\n]{0,80}(©|\bCC[ -]BY\b|Creative Commons|Wikimedia|DermNet|Courtesy|Image source|Source:|Reproduced)[^.\n]{0,120}", re.I)
# paid / login-only sites (matched on the host name)
PAYWALLED = ("tgldcdp.tg.org.au", "app.tg.org.au", "www.tg.org.au", "amh.net.au", "uptodate.com", "mims.com.au",
             "bestpractice.bmj.com", "clinicalkey", "dynamed", "ebsco", "ovid", "mhmedical.com", "accessmedicine")
# free-to-read sites: if they block our automatic check (403 etc.) they are still open
FREE_SITES = (".gov.au", ".gov", "racgp.org.au", "australianprescriber", "nps.org.au", "rch.org.au", "healthdirect",
              "heartfoundation", "asthmahandbook", "ashm.org.au", "sti.guidelines", "diabetesaustralia", "cancer.org.au",
              "ncbi.nlm.nih.gov", "pubmed", "who.int", "nice.org.uk", "radiopaedia.org", "physio-pedia.com", "litfl.com",
              "dermnetnz.org", "austroads.com.au", "cancercouncil", "canceraustralia", "thoracic.org.au", "nhmrc",
              "beyondblue", "blackdoghealth", "orygen", "kidney.org.au", "osteoporosis.org.au", "arthritisaustralia",
              "wikipedia.org", "nature.com", "bmj.com", "thelancet", "nejm.org", "mja.com.au")
LOGIN_WORDS = re.compile(r"(log ?in|sign ?in|subscribe|subscription|purchase|paywall|members only|member login|access denied)", re.I)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}


def clean_url(u: str) -> str:
    return u.rstrip(").,;:]'\"")


def pdf_links(reader) -> list[str]:
    urls = set()
    for page in reader.pages:
        for a in page.get("/Annots") or []:
            try:
                uri = a.get_object().get("/A", {}).get("/URI")
                if uri:
                    urls.add(clean_url(str(uri)))
            except Exception:
                pass
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        urls.update(clean_url(m) for m in URL_RE.findall(text))
    return sorted(u for u in urls if urlparse(u).netloc)


def image_hashes(page) -> list[str]:
    """Image sizes on the page ('WxH'). The same watermark/logo is stored differently in each PDF,
    so template images are recognised by a size that repeats across many PDFs."""
    out = []
    try:
        xobjs = page["/Resources"].get("/XObject") or {}
        for name in xobjs:
            o = xobjs[name].get_object()
            w, h = int(o.get("/Width", 0)), int(o.get("/Height", 0))
            if o.get("/Subtype") == "/Image" and w * h >= 150 * 150:
                out.append(f"{w}x{h}")
    except Exception:
        pass
    return out


LAB_VALUE = re.compile(r"\d+(?:\.\d+)?\s*(?:g/L|mmol/L|µmol/L|umol/L|U/L|IU/L|mU/L|pmol/L|nmol/L|mg/L|x ?10|×10|%|bpm|/min|mmHg|mL/min)", re.I)


def classify(url: str, res: dict) -> dict:
    host = urlparse(url).netloc.lower()
    if any(p in host for p in PAYWALLED):
        return {"status": "locked", "why": "paid / login site"}
    if res["status"] in ("unclear", "locked") and any(host.endswith(f) or f in host for f in FREE_SITES):
        return {"status": "open", "why": "known free site (" + res["why"] + " on the automatic check)"}
    return res


def check_link(url: str) -> dict:
    host = urlparse(url).netloc.lower()
    if any(p in host for p in PAYWALLED):
        return {"status": "locked", "why": "paid / login site"}
    try:
        r = requests.get(url, headers=UA, timeout=20, allow_redirects=True, stream=True)
        body = ""
        if "html" in r.headers.get("content-type", ""):
            body = r.raw.read(60000, decode_content=True).decode("utf-8", "ignore")
        r.close()
        final = r.url.lower()
        if r.status_code in (404, 410):
            return {"status": "dead", "why": f"HTTP {r.status_code}"}
        if r.status_code in (401, 402):
            return {"status": "locked", "why": f"HTTP {r.status_code}"}
        if r.status_code == 403:
            return {"status": "unclear", "why": "HTTP 403 (login wall or the site blocks automatic checks)"}
        if r.status_code >= 400:
            return {"status": "unclear", "why": f"HTTP {r.status_code}"}
        if re.search(r"/(login|signin|sign-in|sso|auth|account)\b", urlparse(final).path) and urlparse(final).netloc != host:
            return {"status": "locked", "why": "redirects to a login page"}
        if re.search(r"/(login|signin|sign-in)\b", urlparse(final).path):
            return {"status": "locked", "why": "redirects to a login page"}
        if body and len(LOGIN_WORDS.findall(body[:60000])) >= 6 and len(re.sub(r"<[^>]+>", " ", body)) < 15000:
            return {"status": "locked", "why": "page is mostly a login / subscribe wall"}
        return {"status": "open", "why": f"HTTP {r.status_code}"}
    except requests.exceptions.ConnectionError:
        return {"status": "dead", "why": "site not reachable"}
    except Exception as e:
        return {"status": "unclear", "why": type(e).__name__}


def main(src: Path, dst: Path):
    pdfs = sorted(p for top in ("AKT", "KFP") for p in (src / top).rglob("*.pdf"))
    print(f"{len(pdfs)} PDFs")

    # pass 1: read every PDF once (text, links, image hashes)
    items, hash_count = [], Counter()
    for p in pdfs:
        rel = p.relative_to(src)
        qtype = rel.parts[0]
        quiz = rel.parts[1] if len(rel.parts) > 2 else ""
        reader = pypdf.PdfReader(str(p))
        hashes = [image_hashes(pg) for pg in reader.pages]
        for h in {x for hs in hashes for x in hs}:  # count PDFs, not occurrences
            hash_count[h] += 1
        try:
            q = extract(p, qtype, quiz)
        except Exception as e:
            q = {"type": qtype, "topic": quiz or None, "issues": [f"could not parse: {e}"]}
        credits = {}
        for i, pg in enumerate(reader.pages):
            t = pg.extract_text() or ""
            c = [m.group(0).strip() for m in CREDIT_RE.finditer(t)]
            if c:
                credits[i + 1] = c
        items.append((p, rel, q, pdf_links(reader), hashes, credits))

    # pass 2: check every distinct link once, in parallel
    links = sorted({u for it in items for u in it[3]})
    cache_file = dst / "_link_check.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    todo = [u for u in links if u not in cache]
    print(f"{len(links)} distinct links - checking {len(todo)} new ones")
    with ThreadPoolExecutor(16) as ex:
        cache.update(zip(todo, ex.map(check_link, todo)))
    checked = {u: classify(u, cache[u]) for u in links}

    # pass 3: write JSON + screenshots
    # a real clinical picture belongs to one question (two if the question is repeated); sizes seen in 3+ PDFs are
    # the watermark, GP Academy logo, tick/cross icons and source-book covers/logos (TG, Murtagh, UpToDate ...)
    common = {h for h, n in hash_count.items() if n >= 3}
    common |= {h for h in hash_count if (lambda w, h_: w / h_ > 2.8 or h_ / w > 2.8)(*map(int, h.split("x")))}
    for p, rel, q, urls, hashes, credits in items:
        out = (dst / rel).with_suffix(".json")
        img_dir = out.parent / "images"
        out.parent.mkdir(parents=True, exist_ok=True)
        picture_pages = [i + 1 for i, hs in enumerate(hashes) if any(h not in common for h in hs)]
        # question slide only when it holds a picture or a results table (3+ lab values)
        table_q = len(LAB_VALUE.findall(q.get("stem") or "")) >= 3
        shot_pages = sorted({*picture_pages, *([1] if table_q else [])})
        doc = pdfium.PdfDocument(str(p))
        images = []
        for n in shot_pages:
            img_dir.mkdir(exist_ok=True)
            name = f"{p.stem}_slide{n}.png"
            doc[n - 1].render(scale=1.5).to_pil().save(img_dir / name, optimize=True)
            images.append({
                "file": f"images/{name}",
                "slide": n,
                "kind": "picture" if n in picture_pages else "results table",
                "credit_text": credits.get(n, []),
                "owner": "check" if credits.get(n) else "unknown - treat as GP Academy's unless a credit shows otherwise",
            })
        doc.close()
        q.pop("references", None)
        q.pop("image_slides", None)
        q["file"] = str(rel).replace("\\", "/")
        q["sources"] = [{"url": u, **checked[u]} for u in urls]
        q["images"] = images
        q["origin"] = "gp_academy (internal reference only - do not publish)"
        out.write_text(json.dumps(q, ensure_ascii=False, indent=2), encoding="utf-8")

    st = Counter(v["status"] for v in checked.values())
    cache_file.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    (dst / "_link_status.json").write_text(json.dumps(checked, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"done: {len(items)} JSON files -> {dst}")
    print("links:", dict(st))
    print("questions with pictures:", sum(1 for it in items if any(h not in common for hs in it[4] for h in hs)))
    print("template image sizes ignored:", sorted(common, key=lambda h: -hash_count[h])[:10])


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
