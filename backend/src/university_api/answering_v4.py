"""Structured question understanding over the preserved, source-checked v3 engine."""

import re
from functools import lru_cache

from university_api.answering_v3 import Conversation as PreviousConversation
from university_api.answering_v3 import HandbookAnswerer as PreviousAnswerer
from university_api.understanding import interpret


class HandbookAnswerer(PreviousAnswerer):
    """Reuse verified evidence while separating missing context from missing facts."""

    def answer(self, question):
        """Retain the parent's input validation and safety gates before dispatch."""
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            return super().answer(question)
        parsed = interpret(question)
        result = super().answer(parsed.normalized)
        result["retrieval_version"] = "structured-v4"
        result["understanding"] = {"intent": parsed.intent, "grade": parsed.grade}
        return result

    def grade_answer(self, question):
        """The parent's dispatch calls this only after basic safety/current-policy checks."""
        parsed = interpret(question)
        if parsed.intent == "tuition_amount":
            card = self.by_id["tuition-exact"]
            return self.response(
                "unsupported",
                "You are asking how much tuition you need to pay. Tuition is calculated by credit hour and semester, but the handbook does not provide your exact programme price. I cannot calculate your bill from it alone.",
                card,
                reason="missing_source_amount",
                next_step="Request your programme fee structure and offer-letter breakdown from the Bursary. Include your programme, local/international status and registered credit hours. Foreign students have a separate advance-payment rule; do not assume a semester bill is the amount due.",
            )
        if parsed.intent == "passing_requirement":
            card = self.by_id["F046"]
            programme = self.programme(question)
            if re.search(r"\bresearch\b", question, re.IGNORECASE):
                return self.response(
                    "clarification",
                    "Is this a coursework subject or a research/thesis assessment? The numerical coursework tables must not be applied automatically to a research programme.",
                    card,
                    reason="missing_assessment_type",
                    next_step="Specify the programme and whether the assessment is coursework or research.",
                )
            if not programme:
                return self.response(
                    "clarification",
                    "You mean the minimum grade needed to pass a subject. Which programme are you studying: general undergraduate, engineering/nursing, architectural design, Master’s coursework, or DBA/EdD?",
                    card,
                    reason="missing_programme",
                    next_step="Reply with your programme so I can use the correct grading table.",
                )
            # These minima are read from the explicit Pass rows on handbook page 9.
            minima = {
                "undergraduate": ("D", 40),
                "engineering": ("C", 50),
                "architecture": ("C", 50),
                "master": ("B", 60),
                "dba": ("B", 70),
            }
            grade, mark = minima[programme]
            label = (
                "general undergraduate (excluding the separate engineering/nursing and architectural-design tables)"
                if programme == "undergraduate"
                else programme
            )
            text = f"The page 9 {label} table starts passing grades at {grade}, from {mark} marks."
            if programme in {"engineering", "architecture"}:
                text += " Page 10 also gives a general undergraduate D-and-above statement, which conflicts with this specific table. Ask your School to confirm the applicable requirement."
            return self.response(
                "answer",
                text,
                card,
                reason="programme_table",
                next_step="Confirm programme-specific assessment conditions with your School.",
            )
        if parsed.intent == "grade_lookup":
            # Keep all remaining text so marks, programme and conflicting grades survive.
            normalized = re.sub(
                r"\b([abcdf](?:[+-])?)\s+grade\b", r"grade \1", question, flags=re.IGNORECASE
            )
            return super().grade_answer(normalized)
        return super().grade_answer(question)


@lru_cache(maxsize=1)
def get_answerer():
    """Cache resources only; no shared conversation history."""
    return HandbookAnswerer()


def answer_question(question):
    """Use the same interpreter for HTTP and terminal questions."""
    return get_answerer().answer(question)


class Conversation(PreviousConversation):
    """Retain isolated programme clarification and grade follow-up behavior."""

    def __init__(self, answerer=None):
        super().__init__(answerer or get_answerer())
