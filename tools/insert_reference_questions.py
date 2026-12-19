"""Insert the question JSONs into MongoDB gp-ref-material: AKT -> gp-akt-ques, KFP -> gp-kfp-ques.

  python -I -X utf8 gp-prep/tools/insert_reference_questions.py gp-prep-samples-json

Documents are the JSON files as they are (MongoDB adds _id). Stops if a collection is not empty.
"""
import json, os, re, sys
from pymongo import MongoClient

root = sys.argv[1]
SKIP = {"KFPREF-0112"}  # same question as KFPREF-0113, saved from a second quiz folder
env = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
uri = re.search(r"(?m)^\s*MONGO_URI\s*=\s*[\"']?([^\"'\s]+)", open(env, encoding="utf-8-sig").read())[1]
db = MongoClient(uri, serverSelectionTimeoutMS=15000)["gp-ref-material"]

docs = {"AKT": [], "KFP": []}
for r in json.load(open(os.path.join(root, "_reference_id_map.json"), encoding="utf-8")):
    if r["reference_id"] not in SKIP:
        d = json.load(open(os.path.join(root, r["file"]), encoding="utf-8"))
        assert d["reference_id"] == r["reference_id"] and "source_id" not in d
        docs[d["type"]].append(d)
cols = {"AKT": db["gp-akt-ques"], "KFP": db["gp-kfp-ques"]}
for c in cols.values():
    if c.count_documents({}):
        sys.exit(f"{c.name} is not empty - nothing inserted")
for t, c in cols.items():
    c.insert_many([dict(d) for d in docs[t]])
    back = {d["reference_id"]: d for d in c.find({}, {"_id": 0})}
    same = sum(back.get(d["reference_id"]) == d for d in docs[t])
    print(c.name, "in db:", c.count_documents({}), "| identical to file:", same, "of", len(docs[t]))
