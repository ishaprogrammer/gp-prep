"""Demonstration credits: they show how paid access could work. No money is involved.

Every login starts with START credits. Starting a quiz uses them up by exam style.
"""

from app.config import templates

START = 100
COST = {"AKT": 1, "KFP": 2}  # credits for one question


def price(questions: list[dict]) -> dict:
    """What a quiz costs: the total, and one line for each exam style in it."""
    lines = []
    for exam, cost in COST.items():
        count = sum(q["exam"] == exam for q in questions)
        if count:
            lines.append({"exam": exam, "count": count, "credits": count * cost})
    return {"total": sum(line["credits"] for line in lines), "lines": lines}


templates.env.globals.update(credit_start=START, credit_cost=COST)
