"""Bounded question interpretation: intent and slots, never university facts."""

import re
from dataclasses import dataclass

from university_api.answering_v3 import clean


@dataclass(frozen=True)
class Understanding:
    """Keep the original question and an auditable interpretation separate."""

    original: str
    normalized: str
    intent: str = "retrieval"
    grade: str | None = None


def interpret(question):
    """Normalize known chat noise conservatively; preserve numbers/signs/negation."""
    q = clean(question)
    aliases = {
        "semaster": "semester",
        "semster": "semester",
        "semestre": "semester",
        "tuiton": "tuition",
        "tution": "tuition",
        "tuation": "tuition",
        "grdae": "grade",
        "gardes": "grades",
        "sub": "subject",
        "subs": "subjects",
        "payed": "paid",
        "pymt": "payment",
    }
    q = re.sub(r"\b[a-z]+\b", lambda m: aliases.get(m[0].lower(), m[0]), q, flags=re.IGNORECASE)
    # 'Mush' can be a real word: only correct it in the interrogative phrase.
    q = re.sub(r"\bhow\s+mush\b", "how much", q, flags=re.IGNORECASE)
    text = q.lower()
    # These requests need the existing safety/source checks, not a table shortcut.
    excluded = re.search(
        r"\b(visa|passport|blood|scholarship|refund(?:ed|s)?|guarantee|guaranteed|definitely|why|registration|penalty|hostel|loan|renewal|credit transfer|probation|graduation|dean)\b",
        text,
    )
    if excluded:
        return Understanding(question, q)
    academic = bool(
        re.search(r"\b(grade|grades|subject|subjects|module|marks|mark|score|class|course)\b", text)
    )
    # Personal grades and marks need table lookup, not a generic pass threshold.
    specific_grade = re.search(
        r"\d|\b[a-f][+-](?!\w)|\bgrade\s+[a-f]\b|\b[b-f]\s+grade\b|\b(?:is|does|with|got)\s+[a-f]\b",
        text,
    )
    if academic and re.search(r"\b(pass|passing)\b", text) and not specific_grade:
        return Understanding(question, q, "passing_requirement")
    grades = re.findall(r"\b([abcdf](?:[+-])?)\s+(?:grade|points?)\b", text)
    grades += re.findall(r"\bgrade\s+([abcdf](?:[+-])?)(?!\w)", text)
    # Exclude the article in 'a grade'; accept it only as an explicit letter request.
    grades = [
        g
        for g in grades
        if g != "a" or re.search(r"\b(?:much|is|for|about|grade)\s+a(?:\s+grade|[?.!]|$)", text)
    ]
    unique = list(dict.fromkeys(g.upper() for g in grades))
    if academic and len(unique) == 1:
        return Understanding(question, q, "grade_lookup", unique[0])
    money = bool(re.search(r"\b(pay|payment|cost|costs|fee|fees|tuition|price)\b", text))
    tuition = bool(re.search(r"\b(tuition|semester|term)\b", text))
    amount = bool(re.search(r"how much|amount|cost|price", text))
    if (
        money
        and tuition
        and amount
        and not re.search(r"\b(not|except|instead|don't|time|days|weeks|deadline)\b", text)
    ):
        return Understanding(question, q, "tuition_amount")
    return Understanding(question, q)
