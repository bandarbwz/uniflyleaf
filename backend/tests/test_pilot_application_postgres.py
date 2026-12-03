"""Real application orchestration on native PostgreSQL, with a socket-free provider wire."""

from dataclasses import replace
from io import BytesIO
import ipaddress
import json
import socket
from types import SimpleNamespace
from urllib.error import HTTPError
from uuid import uuid4

import pytest
from PIL import Image

from test_pilot_admitted_knowledge_postgres import prepare
from test_pilot_audience_dialogue_postgres import LOCAL, QUERY
from test_pilot_knowledge_postgres import draft, original, permissions, send_knowledge
from test_pilot_knowledge_publication_postgres import confirm_scope, publish, reviewed, transition, version_path
from test_pilot_platform_postgres import action, balance, contract
from test_pilot_tenant_postgres import (
    CITY, CITY_STUDENT, GUEST, MERANTI, OPERATOR, ROOT_ROUTE, WORKER, chat, claims, client, db, db_cluster,
)
from university_api.pilot_chat import CONTEXT_RESUME
from university_api.pilot_provider_policy import GEMINI_35_FLASH_LITE, GROQ_GPT_OSS_120B
from university_api.pilot_runtime import ApplicationRuntime
from university_api.tenant_corpus import fixture_bundle, fixture_pdf


POLICY = "Students must complete studio orientation before they can attend a workshop."
QUESTION = "Can we attend a studio workshop before completing orientation?"
DISCLOSURE = ROOT_ROUTE + CITY + "/admin/ai-disclosure"


class WireResponse(BytesIO):
    headers = {}


@pytest.fixture
def native_app(client, db, monkeypatch):
    send, server = client
    db(f"insert into pilot_private.platform_owners values ('{OPERATOR['id']}')")
    db(f"delete from public.pilot_memberships where user_id='{GUEST['id']}'")
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    db(f"insert into pilot_private.inference_university_limits values ('{CITY}',50,300)")
    db("update pilot_private.inference_control set starts_per_minute=60")
    period = contract(send, allocation=4)
    # Public transport below goes only through this in-memory wire. Reject both
    # external DNS and outbound sockets even if a future regression swaps it.
    os_lookup, os_connect = socket.getaddrinfo, socket.socket.connect

    def local_dns(host, *args, **kwargs):
        assert host in {"127.0.0.1", "::1", "localhost"}
        return os_lookup(host, *args, **kwargs)

    def local_connect(sock, address):
        if isinstance(address, tuple):
            assert ipaddress.ip_address(address[0]).is_loopback
        return os_connect(sock, address)

    monkeypatch.setattr(socket, "getaddrinfo", local_dns)
    monkeypatch.setattr(socket.socket, "connect", local_connect)
    return send, server, period


def wire_runtime(server, expected, *, fail=None):
    observed = []
    models = {"groq": GROQ_GPT_OSS_120B, "gemini": GEMINI_35_FLASH_LITE}

    def transport(provider):
        def respond(request, *, timeout):
            assert request.full_url.startswith("https://") and 0 < timeout <= 30
            body = json.loads(request.data)
            packet = json.loads(body["messages"][-1]["content"] if provider == "groq"
                                else body["contents"][0]["parts"][0]["text"])
            observed.append((provider, packet))
            assert packet["language"] == "en"
            assert CONTEXT_RESUME not in str(packet) and CITY_STUDENT["id"] not in str(packet)
            evidence = packet["evidence"]
            if provider == fail:
                raise HTTPError(request.full_url, 503, "Synthetic unavailable", {}, BytesIO())
            source = next(alias for alias, (_, text) in evidence.items() if expected in text)
            if provider == "groq":
                response = {"model": models[provider], "usage": {"prompt_tokens": 80, "completion_tokens": 30,
                                                                 "total_tokens": 110}, "choices": [{
                    "message": {"content": json.dumps({"claims": [{"sources": [source], "text": expected}]})},
                    "finish_reason": "stop",
                }]}
            else:
                decisions = {"aspects": [{"id": part, "state": "supported", "text": expected,
                                          "citations": [source]} for part in packet["aspects"]]}
                response = {"modelVersion": models[provider], "usageMetadata": {"totalTokenCount": 130},
                            "candidates": [{"content": {"parts": [{"text": json.dumps(decisions)}]},
                                            "finishReason": "STOP"}]}
            return WireResponse(json.dumps(response).encode())
        return SimpleNamespace(open=respond)

    runtime = ApplicationRuntime.from_environment(environment={
        "PILOT_RUNTIME_MODE": "application", "PILOT_ALLOW_LIVE_PROVIDERS": "true",
        "PILOT_GROQ_MODEL": models["groq"], "PILOT_GEMINI_MODEL": models["gemini"],
        "GROQ_API_KEY": "gsk_LocalApplicationFixtureGroq01",
        "GEMINI_API_KEY": "LocalApplicationFixtureGemini01",
        "PILOT_USAGE_WORKER_SECRET": WORKER, "PILOT_GROQ_TOKENS": "320", "PILOT_GEMINI_TOKENS": "320",
    }, transport_factory=transport)
    assert runtime is not None
    server.pilot_application_runtime = runtime
    return runtime, observed


def attest(db, runtime, *, expiry="clock_timestamp()+interval '1 hour'"):
    db(f"""insert into pilot_private.ai_runtime_policy (university_id,keyset_digest,groq_model,gemini_model,
          enabled,zero_spend_attested,attested_at,authorized_until,daily_requests_per_provider,
          groq_daily_estimated_tokens,gemini_daily_estimated_tokens) values
          ('{CITY}','{runtime.keyset_digest}','{GROQ_GPT_OSS_120B}','{GEMINI_35_FLASH_LITE}',true,true,
          clock_timestamp()-interval '1 day',{expiry},2,13000,32768)""")


def consent(send, document, allowed=True, *, account="city-owner", version=1):
    return send(DISCLOSURE, account, {"document":document, "version":version, "allowed":allowed,
                                    "reason":"Explicit synthetic test consent", "confirm":True})


def publish_asset(send, kind):
    if kind == "pdf":
        native = fixture_bundle(CITY).chunks
        raw = fixture_pdf("Synthetic campus orientation", [
            replace(native[0], translations=("The cafeteria closes after lunch.",) * 4),
            replace(native[1], translations=(POLICY,) * 4),
        ])
        doc = reviewed(send, "Campus workshop guide", upload=original("application/pdf", raw))
        assert publish(send, doc)[0] == 200
    else:
        image = BytesIO()
        Image.new("RGB", (12, 12), "navy").save(image, format="PNG")
        raw = image.getvalue()
        status, row, _ = draft(send, "Campus workshop poster", kind="image", upload=original("image/png", raw))
        assert status == 201, row
        doc = row["id"]
        assert send_knowledge(send, "/"+doc+"/ocr-correction", body={
            "page":1,"revision":1,"text":POLICY,"confirmed":True})[0] == 200
        assert confirm_scope(send, doc, 2)[0] == 200
        assert transition(send, doc, "submit", 3)[0] == 200
        assert transition(send, doc, "approve", 4)[0] == 200
        assert publish(send, doc, rev=5)[0] == 200
    return doc, raw


@pytest.mark.parametrize("kind", ["pdf", "image"])
def test_application_with_existing_history_and_one_student_uses_guarded_live_wire(native_app, db, kind):
    send, server, period = native_app
    document, original_file = publish_asset(send, kind)
    # Prior controlled history and a roster of only one student cannot block an
    # ordinary application runtime. There is no acceptance manifest or receipt.
    assert chat(send, question="Hello")[0] == 200
    assert db(f"select count(*) from pilot_private.inference_requests where university_id='{CITY}'") == "1"
    assert db(f"select count(*) from public.pilot_memberships where university_id='{CITY}' "
              "and status='active' and role='student'") == "1"
    runtime, observed = wire_runtime(server, POLICY)
    assert send(ROOT_ROUTE+CITY+"/usage", "city")[1]["provider_mode"] == "unknown"
    assert chat(send, question=QUESTION)[1]["code"] == "provider_disclosure_withheld"
    attest(db, runtime)
    assert send(ROOT_ROUTE+CITY+"/usage", "city")[1]["provider_mode"] == "live"
    path = version_path(document, 1)
    assert send_knowledge(send, path+"/download", body={"allow_download":True})[0] == 200
    def assert_no_vendor_disclosure():
        code, result, _ = chat(send, question=QUESTION)
        assert code == 200, result
        if kind == "image":
            assert result["review"] == "published_image" and POLICY in result["text"]
            assert result["sources"][0]["document_id"] == document
        else:
            assert result["status"] == "unverified" and result["sources"] == []
            assert result["verification"]["stage"] == "provider_admission"

    assert_no_vendor_disclosure()
    assert consent(send, document, account="city-admin")[0] == 403
    assert consent(send, document, account="meranti-admin")[0] == 403
    assert consent(send, document, version=2)[0] == 404
    assert not observed and balance(db, period)["consumed"] == 0
    assert consent(send, document)[1] == {"allowed":True,"version":1}
    key = str(uuid4())
    status, answer, _ = chat(send, key=key, question=QUESTION)
    assert status == 200 and answer["status"] == "answered" and answer["review"] == "reviewed", answer
    assert answer["text"] == POLICY+" [1]"
    ref, = answer["sources"]
    assert (ref["document_id"], ref["version"], ref["pdf_page"]) == (document,1,2 if kind=="pdf" else None)
    original_url = ref["pdf_url" if kind=="pdf" else "image_url"]
    assert send(original_url, "city")[:2] == (200, original_file)
    assert send(original_url, "meranti")[0] == 403
    assert chat(send, key=key, question=QUESTION)[1] == answer
    assert [p for p, _ in observed] == ["groq", "gemini"]
    assert consent(send, document, False)[0] == 200
    assert_no_vendor_disclosure()
    assert [p for p, _ in observed] == ["groq", "gemini"]
    assert balance(db, period)["consumed"] == 1 and balance(db, period)["reserved"] == 0
    assert db("select count(*) from pilot_private.ai_runtime_egress") == "2"
    assert db(claims(CITY_STUDENT,"select * from pilot_private.ai_runtime_egress"), check=False).returncode


def test_application_technical_failure_never_charges_commercial_answer_credit(native_app, db):
    send, server, period = native_app
    document, _ = publish_asset(send, "pdf")
    runtime, observed = wire_runtime(server, POLICY, fail="gemini")
    attest(db, runtime)
    assert consent(send, document)[0] == 200
    status, response, _ = chat(send, question=QUESTION)
    assert status == 503 and response["code"] == "required_review_unavailable"
    assert [p for p, _ in observed] == ["groq", "gemini"]
    assert balance(db, period)["consumed"] == 0 and balance(db, period)["reserved"] == 0
    assert db("select count(*) from pilot_private.ai_runtime_egress") == "2"
    assert db("select count(*) from pilot_private.final_answers") == "0"


def test_confirmed_academic_resume_uses_owned_root_and_charges_once(native_app, db):
    send, server, period = native_app
    document = prepare(send, "Domestic full-time enrollment", LOCAL, "local")
    assert publish(send, document)[0] == 200
    runtime, observed = wire_runtime(server, LOCAL)
    attest(db, runtime)
    assert consent(send, document)[0] == 200
    status, pending, _ = chat(send, question=QUERY)
    assert status == 200 and pending["status"] == "academic_context_required", pending
    owned = pending["conversation_id"]
    mutation = ROOT_ROUTE + CITY + "/admin/students/" + CITY_STUDENT["id"] + "/eligibility"
    assert chat(send, question=CONTEXT_RESUME, resume_context=True,
                conversation_id=owned)[1]["code"] == "academic_context_unconfirmed"
    assert chat(send, tenant=MERANTI, account="meranti", question=CONTEXT_RESUME, resume_context=True,
                conversation_id=owned)[0] in (403,404)
    assert not observed and balance(db, period)["consumed"] == 0
    assert send(mutation,"city-owner",{"audience":"local"})[0] == 200
    key = str(uuid4())
    options = {"key":key,"question":CONTEXT_RESUME,"resume_context":True,"conversation_id":owned}
    status, answer, _ = chat(send, **options)
    assert status == 200 and answer["review"] == "reviewed" and LOCAL in answer["text"], answer
    assert answer["conversation_id"] == owned and answer["sources"][0]["document_id"] == document
    assert chat(send, **options)[1] == answer
    assert chat(send, **{**options,"key":str(uuid4())})[1]["code"] == "conversation_changed"
    assert [p for p, _ in observed] == ["groq", "gemini"]
    assert balance(db, period)["consumed"] == 1 and balance(db, period)["reserved"] == 0
    assert action(send,"suspend",CITY,{})[0] == 200
    assert chat(send, question=QUERY)[0] == 403
    assert action(send,"reactivate",CITY,{})[0] == 200
    assert send(ROOT_ROUTE+CITY+"/usage","city")[0] == 200
