"""Merge, verify and apply replacement links for locked / dead / unclear sources.

Work files live in gp-prep-samples-json/_link_replace_work/:
  _worklist_all.json      every question with a bad link; each bad link has a link_id "AKT-0008#L1"
  _batch_NN_in.json       the same, split into batches
  _batch_NN_out.json      found replacements per batch (link_ids -> new_url + verbatim proof)
  _verify_cache.json      fetch results per new_url (so re-runs don't re-fetch)

Commands (run from C:/Users/isha/ATPL):
  python -I gp-prep/tools/link_replacements.py merge gp-prep-samples-json
      -> checks every new_url loads and contains its proof sentence, writes
         gp-prep-samples-json/_link_replacements.json  (keyed by question key, then link)
         gp-prep-samples-json/_link_replacements.csv   (one row per old link, for review)
  python -I gp-prep/tools/link_replacements.py apply gp-prep-samples-json/AKT/0008\ Regina\ Ford.json
      -> prints the question's sources with replacements applied (dry run; never writes)

At DB insert time: import apply_replacements() and call it on each question dict.
Matching is by question key (TYPE-source_id) AND exact old url, so nothing else can be touched.
"""
import csv
import datetime as dt
import glob
import html
import io
import json
import os
import re
import sys
import unicodedata

WORK = "_link_replace_work"
OUT_JSON = "_link_replacements.json"
OUT_CSV = "_link_replacements.csv"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def norm(s):
    s = unicodedata.normalize("NFKC", html.unescape(s or "")).lower()
    s = re.sub(r"[\u2018\u2019\u201a\u2032`]", "'", s)
    s = re.sub(r"[\u201c\u201d\u201e\u2033]", '"', s)
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)
    # dashes and quotes are dropped: pages served without a charset turn them into mojibake
    s = re.sub(r"[^a-z0-9%<>=.,;:()/+]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def page_text(resp):
    ctype = resp.headers.get("content-type", "").lower()
    if "pdf" in ctype or resp.content[:5] == b"%PDF-":
        from pypdf import PdfReader
        try:
            r = PdfReader(io.BytesIO(resp.content))
            return " ".join((p.extract_text() or "") for p in r.pages)
        except Exception:
            return ""
    if "charset" not in ctype:
        resp.encoding = "utf-8"
    t = resp.text
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", t)
    # inline tags join text ("B<sub>12</sub>" -> "B12"); block tags separate it
    # keep both readings, since agents copied proofs from different extractions
    joined = re.sub(r"(?i)</?(sub|sup|span|a|em|strong|i|b|u|abbr|small)\b[^>]*>", "", t)
    return re.sub(r"(?s)<[^>]+>", " ", joined) + "\n\n" + re.sub(r"(?s)<[^>]+>", " ", t)


def proof_on_page(proof, text):
    p, t = norm(proof), norm(text)
    if not p:
        return False
    if p in t:
        return True
    # tolerate small extraction differences: 90% of the proof's 6-word runs present
    w = p.split()
    if len(w) < 8:
        return False
    runs = [" ".join(w[i:i + 6]) for i in range(len(w) - 5)]
    return sum(r in t for r in runs) / len(runs) >= 0.9


def check_url(url, proofs, cache):
    import requests
    c = cache.get(url)
    if c is None:
        hdr = {"User-Agent": UA, "Accept-Language": "en-AU,en"}
        try:
            try:
                r = requests.get(url, headers=hdr, timeout=60, allow_redirects=True)
                cert = True
            except requests.exceptions.SSLError:
                # some AU sites (e.g. eyeandear.org.au) send an incomplete chain; browsers still open them
                import urllib3
                urllib3.disable_warnings()
                r = requests.get(url, headers=hdr, timeout=60, allow_redirects=True, verify=False)
                cert = False
            c = {"http": r.status_code, "final_url": r.url, "cert_ok": cert,
                 "text": page_text(r)[:2_000_000]}
        except Exception as e:  # noqa: BLE001
            c = {"http": None, "error": type(e).__name__, "text": ""}
        cache[url] = c
    out = {}
    for pr in proofs:
        if c.get("http") == 200 and proof_on_page(pr, c["text"]):
            out[pr] = "proof_found"
        elif c.get("http") == 200:
            out[pr] = "opens_proof_not_found"   # page loads; proof may be in JS-rendered text - check by eye
        elif c.get("http") in (401, 403, 406, 429, 503):
            out[pr] = "blocked_to_script"       # many gov/college sites refuse scripts; check by eye
        else:
            out[pr] = "failed"
    return out


def merge(root):
    wdir = os.path.join(root, WORK)
    work = json.load(open(os.path.join(wdir, "_worklist_all.json"), encoding="utf-8"))
    links = {}
    for q in work:
        for b in q["bad_links"]:
            links[b["link_id"]] = {"key": q["key"], "files": q["files"], **b}
    cache_path = os.path.join(wdir, "_verify_cache.json")
    cache = json.load(open(cache_path, encoding="utf-8")) if os.path.exists(cache_path) else {}

    rows, seen, problems = {}, {}, []
    for f in sorted(glob.glob(os.path.join(wdir, "_batch_*_out.json"))):
        for q in json.load(open(f, encoding="utf-8")):
            for kind in ("replacements", "unresolved"):
                for r in q.get(kind, []):
                    for lid in r["link_ids"]:
                        if lid not in links:
                            problems.append(f"{os.path.basename(f)}: unknown link_id {lid}")
                            continue
                        if lid in seen:
                            if rows[lid][0] == "unresolved":
                                pass  # a later retry batch may resolve a link an earlier batch could not
                            elif kind == "unresolved":
                                continue  # never let a later "unresolved" undo a replacement
                            else:
                                problems.append(f"{lid} appears twice ({seen[lid]} and {os.path.basename(f)})")
                        seen[lid] = os.path.basename(f)
                        rows[lid] = (kind, r)

    by_url = {}
    for kind, r in rows.values():
        if kind == "replacements":
            by_url.setdefault(r["new_url"], set()).add(r.get("proof", ""))
    checks = {}
    for i, (u, prs) in enumerate(sorted(by_url.items()), 1):
        checks[u] = check_url(u, prs, cache)
        if i % 25 == 0:
            print(f"  checked {i}/{len(by_url)} urls", flush=True)
            json.dump(cache, open(cache_path, "w", encoding="utf-8"))
    json.dump(cache, open(cache_path, "w", encoding="utf-8"))

    by_q, counts = {}, {}
    for lid, L in links.items():
        q = by_q.setdefault(L["key"], {"files": L["files"], "links": []})
        entry = {"link_id": lid, "old_url": L["old_url"], "old_status": L["status"]}
        if lid not in rows:
            entry["result"] = "not_done"
        else:
            kind, r = rows[lid]
            if kind == "unresolved":
                entry.update(result="unresolved", reason=r.get("reason", ""))
            else:
                chk = checks[r["new_url"]][r.get("proof", "")]
                entry.update(result="replaced", new_url=r["new_url"], title=r.get("title", ""),
                             publisher=r.get("publisher", ""), proof=r.get("proof", ""),
                             fact=r.get("fact", ""), check=chk,
                             same_as_open_link=bool(r.get("same_as_open_link")))
                counts["check:" + chk] = counts.get("check:" + chk, 0) + 1
        counts[entry["result"]] = counts.get(entry["result"], 0) + 1
        q["links"].append(entry)

    out = {
        "generated": dt.date.today().isoformat(),
        "how_to_apply": "For question key TYPE-source_id, replace each source whose url == old_url "
                        "with new_url (status 'open', proof as given). Use apply_replacements() in "
                        "gp-prep/tools/link_replacements.py. Only result == 'replaced' is applied.",
        "summary": {"questions": len(by_q), "links": len(links), **dict(sorted(counts.items()))},
        "problems": problems,
        "by_question": dict(sorted(by_q.items())),
    }
    json.dump(out, open(os.path.join(root, OUT_JSON), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(os.path.join(root, OUT_CSV), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["question_key", "link_id", "old_status", "old_url", "result", "new_url",
                    "publisher", "title", "check", "proof", "reason_if_unresolved"])
        for k, q in out["by_question"].items():
            for e in q["links"]:
                w.writerow([k, e["link_id"], e["old_status"], e["old_url"], e["result"],
                            e.get("new_url", ""), e.get("publisher", ""), e.get("title", ""),
                            e.get("check", ""), e.get("proof", ""), e.get("reason", "")])
    print(json.dumps(out["summary"], indent=1))
    for p in problems:
        print("PROBLEM:", p)


def question_key(question):
    """TYPE-source_id, e.g. AKT-0008. Three AKT files have no source_id
    (0805KT26mv, 972 Charlie Newsom, 973 Billy Sims): those use TYPE-file:<pdf name>."""
    if question.get("source_id"):
        return f"{question['type']}-{question['source_id']}"
    return f"{question['type']}-file:{os.path.splitext(os.path.basename(question['file']))[0]}"


def apply_replacements(question, repl):
    """Return a copy of question['sources'] with this question's replaced links swapped in.
    repl = the loaded _link_replacements.json. Duplicate new urls are collapsed."""
    key = question_key(question)
    m = {e["old_url"]: e for e in repl["by_question"].get(key, {}).get("links", [])
         if e["result"] == "replaced"}
    out, have = [], set()
    for s in question.get("sources", []):
        e = m.get(s["url"])
        if e:
            new = {"url": e["new_url"], "status": "open", "proof": e["proof"],
                   "title": e["title"], "publisher": e["publisher"],
                   "replaced": {"old_url": s["url"], "old_status": s["status"], "link_id": e["link_id"]}}
        else:
            new = dict(s)
        if new["url"] in have:
            continue
        have.add(new["url"])
        out.append(new)
    return out


if __name__ == "__main__":
    cmd, arg = sys.argv[1], sys.argv[2]
    if cmd == "merge":
        merge(arg)
    elif cmd == "apply":
        root = os.path.dirname(os.path.abspath(arg))
        while not os.path.exists(os.path.join(root, OUT_JSON)) and os.path.dirname(root) != root:
            root = os.path.dirname(root)
        repl = json.load(open(os.path.join(root, OUT_JSON), encoding="utf-8"))
        q = json.load(open(arg, encoding="utf-8"))
        print(json.dumps(apply_replacements(q, repl), indent=1, ensure_ascii=False))
