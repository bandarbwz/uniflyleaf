"""Reviewed interpretations keyed by entire source propositions, independent of location."""

import os
import re
from functools import lru_cache

DEFERMENT_FACTS = {
    "Deferment of Study Students may submit a written application to the University for deferment of study only two weeks after the registration week.": (
        "application",
        "A temporary break is called deferment. You may apply in writing to the university only two weeks after registration week.",
    ),
    "At any one time, the maximum deferment of study is two consecutive semesters only.": (
        "consecutive",
        "You can defer for at most two consecutive semesters at a time.",
    ),
    "International students are not allowed to defer their study without any valid reason. [Please refer to Student Financial Handbook (Fees and Payment Schemes) clause 11.0].": (
        "international",
        "International students need a valid reason to defer.",
    ),
    "The maximum deferment of study is only for 6 semesters, which carries an additional 2 years to complete an undergraduate program.": (
        "total",
        "The overall deferment limit is six semesters.",
    ),
    "The maximum duration to complete an undergraduate programme is: • 1-year Foundation program – 2 years • 2-year Diploma & Degree program – 4 years • 3-year Diploma & Degree program – 5 years • 4-year Diploma & Degree program – 6 years Should there be any other conditions and requirements over and above these, students are advised to discuss them with the university’s counsellor.": (
        "guidance",
        "Discuss your circumstances and programme time limit with the university counsellor.",
    ),
    "The University reserves the right to terminate a student’s study if he/ she exceeds the maximum duration of s tudy prescribed in the program.": (
        "duration",
        "The university reserves the right to terminate studies if the programme time limit is exceeded.",
    ),
    "Deferment of Study Students may submit written applications to the University for deferment of study only two weeks after registration week.": (
        "application",
        "A temporary break is called deferment. You may apply in writing to the university only two weeks after registration week.",
    ),
    "Maximum deferment of study is only for 6 semesters which carries an additional 2 years to complete an undergraduate program.": (
        "total",
        "The overall deferment limit is six semesters.",
    ),
    "The maximum duration to complete an undergraduate programme is: 1- year Foundation programme – 2 years 2- year Diploma & Degree programme – 4 years 3- year Diploma & Degree program – 5 years 4- year Diploma & Degree program – 6 years It is advised to discuss with the university’s counsellor.": (
        "guidance",
        "Discuss your circumstances and programme time limit with the university counsellor.",
    ),
    "The University reserves the right to terminate a student’s study if he/ she exceeds the maximum duration of study prescribed in the program. 17.": (
        "duration",
        "The university reserves the right to terminate studies if the programme time limit is exceeded.",
    ),
}


# Student-facing descriptions of an existing reviewed policy, used only for
# relevance. They never supply factual claims or citation text.
BREAK_INTENT = "Taking a temporary break from studying, keeping my university place, and returning to finish my degree."


def _vectors(texts):
    """Encode bounded relevance views while preserving complete citation text."""

    if os.environ.get("HANDBOOK_RUNTIME") == "onnx":
        from university_api.onnx_retrieval import query_vectors as embed
    else:
        from university_api.semantic_v3 import encode as embed
    return embed([" ".join(text.split()[:90])[:620] for text in texts])


def similarities(question, candidates):
    vectors = _vectors([question, *candidates])
    return vectors[1:] @ vectors[0]


@lru_cache(maxsize=128)
def related_followup(question, previous):
    """Use semantic relatedness only to retain context, never to establish a policy."""
    if not previous or not re.match(
        r"^(?:will|would|can|could|do|does|am|is|are|then|so)\b", question, re.IGNORECASE
    ):
        return False
    return bool(similarities(question, [previous])[0] >= 0.30)


def recover_selection(question, lookup):
    """Return evidence for a limited answer, never infer a personal decision."""
    facts = {}
    for key, (_, text) in lookup.items():
        if text in DEFERMENT_FACTS:
            role, _ = DEFERMENT_FACTS[text]
            facts.setdefault(role, key)
    roles = ["application", "consecutive", "international", "guidance"]
    if all(role in facts for role in roles):
        score = similarities(question, [BREAK_INTENT])[0]
        first_unit = next(iter(lookup.values()))[0]["id"]
        leading_policy = lookup[facts["application"]][0]["id"] == first_unit
        if score >= 0.60 or (leading_policy and score >= 0.50):
            return [facts[role] for role in roles], "individual_decision"

    # For other topics, recover only a closely matching standalone rule.
    # Tables, dependent fragments and potentially conflicting financial rules
    # require the normal scoped selection path.
    candidates = [
        (k, t)
        for k, (u, t) in lookup.items()
        if "reviewed_table" not in u
        and 30 <= len(t) <= 450
        and re.match(
            r"^(?:Students?|International students|Local students|The University) ",
            t,
            re.IGNORECASE,
        )
        and not re.search(r"refund|instal+ment|tuition|fee|RM\s*\d|%", t, re.IGNORECASE)
    ]
    if not candidates:
        return [], "none"
    # Match each independent subquestion so a second unknown outcome cannot
    # drown out a supported request. Keep compound conditions together.
    parts = [
        part.strip()
        for part in re.split(
            r"\?\s+|\s+and\s+(?=(?:who|what|when|where|which|how)\b)", question, flags=re.IGNORECASE
        )
        if part.strip()
    ][:5]
    if not parts:
        return [], "none"
    vectors = _vectors([*parts, *(text for _, text in candidates)])
    scores = vectors[: len(parts)] @ vectors[len(parts) :].T
    keys = []
    for row in scores:
        best = int(row.argmax())
        key = candidates[best][0]
        if row[best] >= 0.76 and key not in keys:
            keys.append(key)
    return keys, "partial" if keys else "none"


def recovery_query(question):
    """Map an uncertain request back to a reviewed search question, never to an answer."""
    if similarities(question, [BREAK_INTENT])[0] >= 0.50:
        return "deferment of study written application consecutive semesters international student valid reason"
    # The validated, precomputed question index is shared between requests.
    index = _reviewed_index()
    if not index.questions:
        return ""
    scores = index.vectors @ _vectors([question])[0]
    best = int(scores.argmax())
    return index.questions[best] if scores[best] >= 0.76 else ""


@lru_cache(maxsize=1)
def _reviewed_index():
    from university_api.answering_v3 import HandbookAnswerer

    return HandbookAnswerer()
