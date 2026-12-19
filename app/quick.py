"""Short, random practice sessions. A timed exam uses its own plan instead."""
from random import SystemRandom

from app.credits import COST

LIMIT = 10


def split(akt: int, kfp: int, exam: str) -> tuple[int, int]:
    if exam == "akt":
        return min(akt, LIMIT), 0
    if exam == "kfp":
        return 0, min(kfp, LIMIT)
    # Keep a balanced mix, filling spare places from the larger pool.
    a = min(akt, max(LIMIT // 2, LIMIT - kfp))
    return a, min(kfp, LIMIT - a)


def options(questions):
    akt = sum(q["exam"] == "AKT" for q in questions)
    result = {}
    for key in ("akt", "kfp", "both"):
        a, k = split(akt, len(questions) - akt, key)
        result[key] = dict(akt=a, kfp=k, count=a+k, cost=a*COST["AKT"] + k*COST["KFP"])
    return result


def sample(questions, exam):
    rng = SystemRandom()
    akt = [q for q in questions if q["exam"] == "AKT"]
    kfp = [q for q in questions if q["exam"] == "KFP"]
    a, k = split(len(akt), len(kfp), exam)
    selected = rng.sample(akt, a) + rng.sample(kfp, k)
    rng.shuffle(selected)
    return selected

