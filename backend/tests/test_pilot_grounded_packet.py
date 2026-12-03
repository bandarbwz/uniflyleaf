"""Wire limits, controlled academic intent and immutable local citation identities."""
from io import BytesIO
import json

import pytest

from university_api.gemini_review import PilotGroq, prepare_grounded_draft, published_intent
from university_api.pilot_provider_contract import ProviderFailure
from university_api.pilot_provider_policy import GROQ_GPT_OSS_120B, GROQ_TOKEN_PACKET_LIMIT, guarded_token_estimate


def prepare(rows, locations):
    return prepare_grounded_draft(rows, "Academic policy.", "en", 768, GROQ_GPT_OSS_120B, locations)


def test_wire_size_and_duplicate_bindings_are_scoped(monkeypatch):
    rows = [{"source_id": f"c{i}_" + "x" * 235, "text": "The university accepts applications in March.", "pdf_page": 4}
            for i in range(6)]
    locations = {row["source_id"]: ("docA", 1) for row in rows}
    locations[rows[-2]["source_id"]] = ("docB", 1)
    locations[rows[-1]["source_id"]] = ("docA", 2)
    package, bindings = prepare(rows, locations)
    assert [row["source_id"] for row in package] == ["s1", "s2", "s3"]
    assert all(row["text"] == rows[0]["text"] and row["pdf_page"] == 4 for row in package)
    assert bindings == {"s1": [r["source_id"] for r in rows[:4]], "s2": [rows[4]["source_id"]],
                        "s3": [rows[5]["source_id"]]}

    captured = []
    class LocalTransport:
        def open(self, request, *, timeout):
            captured.append(request.data)
            return BytesIO(json.dumps({"model": GROQ_GPT_OSS_120B, "choices": [{
                "finish_reason": "stop", "message": {"content": '{"claims":[]}'}
            }]}).encode())
    monkeypatch.setenv("PILOT_GROQ_MODEL", GROQ_GPT_OSS_120B)
    adapter = PilotGroq(768, 1, grounded=True, opener=LocalTransport(), api_key="gsk_Fixture")
    adapter({"question": "Academic policy.", "language": "en", "evidence": package, "compact": True})
    assert len(captured) == 1
    definition = json.loads(captured[0])["response_format"]["json_schema"]
    assert definition["name"] == "pilot_bound_claims" and definition["strict"] is True
    assert set(definition["schema"]["properties"]["claims"]["items"]["required"]) == {"source_id", "text"}
    assert guarded_token_estimate(len(captured[0]), 768) <= GROQ_TOKEN_PACKET_LIMIT
    assert json.loads(json.loads(captured[0])["messages"][-1]["content"])["evidence"] == {
        row["source_id"]: [row["pdf_page"], row["text"]] for row in package
    }


def test_oversize_cannot_shed_a_material_qualifier():
    rows = [{"source_id": "source", "pdf_page": 1, "text": "A sufficiently long requirement. " * 80 + "Except in May."}]
    with pytest.raises(ProviderFailure, match="^provider_input_limit$"):
        prepare(rows, {"source": ("doc", 1)})


def test_small_package_keeps_the_exact_original_source_id():
    rows = [{"source_id": "original", "pdf_page": 7, "text": "The published university policy."}]
    assert prepare(rows, {"original": ("doc", 1)}) == (rows, {"original": ("original",)})


def test_controlled_intent_includes_only_requested_facets():
    english = published_intent("How many credits can I take as a full-time student? What if I want more?",
                               ["The course load is measured in credit hours."])
    assert "overload" in english
    arabic = published_intent("جدولي فيه مادتين بنفس الوقت، هل أقدر أقدم طلب إضافة وحذف وكم يأخذ؟",
                              ["A timetable clash is eligible."])
    assert "Timetable clash." in arabic and "Processing time." in arabic and "جدولي" not in arabic
    assert "Processing time." not in published_intent("How do I add or drop a subject?", ["Add or drop."])
