"""Give every question our own reference_id (AKTREF-0001, KFPREF-0001) and remove the old source_id.

  python -I -X utf8 gp-prep/tools/add_reference_ids.py gp-prep-samples-json

Old -> new pairs are kept in _reference_id_map.json / .csv only. Re-running keeps ids already given.
File and image names are not touched (they point at real files on disk).
"""
import csv, glob, json, os, re, shutil, sys

root = sys.argv[1]
MAP, BACKUP = os.path.join(root, "_reference_id_map.json"), os.path.join(root, "_backup_before_reference_id_20261218")
rel = lambda f: os.path.relpath(f, root).replace(os.sep, "/")
load = lambda f: json.load(open(f, encoding="utf-8"))

qs = [(f, load(f)) for t in ("AKT", "KFP") for f in glob.glob(f"{root}/{t}/**/*.json", recursive=True)]
rows = load(MAP) if os.path.exists(MAP) else []
ids = {r["file"]: r["reference_id"] for r in rows}
if not os.path.exists(BACKUP):
    for f, _ in qs:
        dst = os.path.join(BACKUP, rel(f))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(f, dst)


def old_number(f, q):
    m = re.search(r"\d+", os.path.basename(f))
    return int(q.get("source_id") or (m.group() if m else 0))


for t in ("AKT", "KFP"):
    n = max([int(r["reference_id"][-4:]) for r in rows if r["reference_id"].startswith(t)], default=0)
    for f, q in sorted((x for x in qs if x[1]["type"] == t and rel(x[0]) not in ids),
                       key=lambda x: (old_number(*x), rel(x[0]))):
        n += 1
        ids[rel(f)] = f"{t}REF-{n:04d}"
        sid = q.get("source_id")
        rows.append({"reference_id": ids[rel(f)], "old_id": f"{t}-{sid}" if sid else None, "file": rel(f)})
json.dump(rows, open(MAP, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
with open(MAP[:-4] + "csv", "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.DictWriter(fh, ["reference_id", "old_id", "file"]); w.writeheader(); w.writerows(rows)

for f, q in qs:
    rid = ids[rel(f)]
    q.pop("source_id", None); q.pop("reference_id", None)
    q = {"reference_id": rid, **q}
    q["stem"] = re.sub(r"^\s*(?:AKT|KFP)-\d{4} · Rev \d{4}-\d\d-\d\d\s*", "", q["stem"] or "")
    for p in q["reference_paragraphs"]:
        p["text"] = re.sub(r"(?m)^(?:AKT|KFP) \d{4} · ", "", p["text"])
    for s in q["sources"]:
        if s.get("replaced"):
            s["replaced"]["link_id"] = rid + "#" + s["replaced"]["link_id"].split("#")[-1]
    with open(f + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(q, fh, ensure_ascii=False, indent=2)
    os.replace(f + ".tmp", f)
print(len(qs), "files,", len(set(ids.values())), "unique ids")
