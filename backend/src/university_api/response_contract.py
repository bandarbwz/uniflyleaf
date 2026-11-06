"""Strict provider schema and small local intent hints; no university facts here."""

import re


def answer_schema(source_ids):
    """Constrain citation IDs to evidence actually supplied in this request."""
    return {"name": "handbook_answer", "strict": True, "schema": {
        "type": "object", "additionalProperties": False,
        "required": ["status", "claims", "message"],
        "properties": {
            "status": {"type": "string", "enum": ["answer", "clarification", "unsupported"]},
            "message": {"type": "string"},
            "claims": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["text", "id"], "properties": {
                    "text": {"type": "string"},
                    "id": {"type": "string", "enum": list(source_ids)},
                }},
            },
        },
    }}


def record_intent(question, pending=None):
    """Disambiguate calculating a result from locating an already recorded result."""
    text = question.lower()
    has_record = bool(re.search(r"\b(?:cgpa|gpa)\b", text))
    if not has_record and (not pending or len(text.split()) > 4):
        return "policy"
    if not has_record and not re.search(r"\b(?:cgpa|gpa)\b", pending.lower()):
        return "policy"
    if re.search(r"\b(?:calculate|compute|calculation|formula)\b", text):
        return "calculate_record"
    if re.search(r"\b(?:see|view|check|find|access|display|where)\b", text):
        return "locate_record"
    if re.search(r"\b(?:know|get)\b", text):
        return "ambiguous_record"
    return "policy"
