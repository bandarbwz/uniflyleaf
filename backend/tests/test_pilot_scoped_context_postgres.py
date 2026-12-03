"""Native route proves scope recognition never creates academic authority."""

from test_pilot_academic_postgres import confirm, model, send_accessor
from test_pilot_knowledge_postgres import permissions
from test_pilot_knowledge_publication_postgres import publish, reviewed
from test_pilot_tenant_postgres import CITY, CITY_STUDENT, ROOT_ROUTE, chat, client, db, db_cluster
from university_api.gemini_review import exact_mock

import pytest


def test_policy_details_clarify_missing_and_ambiguous_but_keep_confirmed_and_general_safe(client, db, model):
    send, server = client
    _, programme, intake, _, other, other_intake = model
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")

    own_text = "The robotics registration form is available at Cedar Desk."
    foreign_scope_text = "The robotics registration form for visiting design students is available at Juniper Desk."
    own = reviewed(send, "Synthetic robotics registration", text=own_text, targets=(programme,))
    assert publish(send, own)[0] == 200
    other_source = reviewed(send, "Synthetic visiting design registration", text=foreign_scope_text, targets=(other,))
    assert publish(send, other_source)[0] == 200
    wide_text = "Registration dates for all programmes are published on Monday."
    wide = reviewed(send, "Synthetic general registration calendar", text=wide_text)
    assert publish(send, wide)[0] == 200

    def forbidden(_payload):
        pytest.fail("An incomplete academic context must not reach any provider")

    server.pilot_providers = forbidden, forbidden
    en = "Where is the robotics registration form for my particular programme?"
    ar = "ما خطوات التسجيل للبرنامج المحدد تبعي؟"
    for question, expected_state, language in ((en, "missing", "en"), (ar, "ambiguous", "ar")):
        if expected_state == "ambiguous":
            assert confirm(send, programme, intake, [{"programme": other, "intake": other_intake}])[0] == 200
        status, result, _ = chat(send, question=question)
        assert status == 200 and result["status"] == "academic_context_required", result
        assert result["language"] == language and result["academic_context"]["state"] == expected_state
        assert result["sources"] == []
        assert "Cedar Desk" not in result["text"] and "Juniper Desk" not in result["text"]
        turn_path = f"{ROOT_ROUTE}{CITY}/conversations/{result['conversation_id']}"
        assert send(turn_path, "meranti")[0] == 403

    assert db(f"""select count(*) from pilot_private.inference_dispatches d
           join pilot_private.inference_requests r on r.id=d.reservation_id
           where r.university_id='{CITY}' and r.owner_id='{CITY_STUDENT['id']}'""") == "0"
    assert db(f"""select count(*) from pilot_private.inference_requests where university_id='{CITY}'
       and owner_id='{CITY_STUDENT['id']}' and coalesce(cardinality(evidence),0)=0 and not answer_credit""") == "2"

    observed = []

    def tracking(payload):
        observed.extend(item["text"] for item in payload["evidence"])
        return exact_mock(payload)

    server.pilot_providers = tracking, tracking
    status, general, _ = chat(send, question="When are registration dates for all programmes published?")
    assert status == 200 and general["status"] == "answered", general
    assert general["sources"] and {s["document_id"] for s in general["sources"]} == {wide}
    assert observed and all(text == wide_text for text in observed)
    observed.clear()

    assert confirm(send, programme, intake)[0] == 200
    status, result, _ = chat(send, question=en)
    assert status == 200 and result["status"] == "answered", result
    assert result["sources"] and {s["document_id"] for s in result["sources"]} == {own}
    assert observed and all(text == own_text for text in observed)
    assert send(result["sources"][0]["source_url"], "meranti")[0] == 403
