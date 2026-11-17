"""Confirmed Phase 1 boundary regressions; no live provider or production storage."""

import copy
import json

import pytest
from university_api.evidence_v2 import EvidenceIndex
from university_api.groq_client import GroqError
from university_api.groq_v3 import generation_failure, inactive_defaults
from university_api.grounded_chat import ANSWER_CONTRACT, GroundedChat, passages, verified_wording
from university_api.policy_application import assess_requests, compare_threshold
from university_api.policy_language import (
    coverage_for,
    gap_description,
    personal_facts,
    question_parts,
)


class Search:
    def __init__(self, units):
        self.units = units

    def select(self, *_args):
        return self.units


class Provider:
    def __init__(self, values):
        self.values = iter(values)
        self.calls = 0

    def complete(self, messages, json_schema, **_kwargs):
        self.calls += 1
        value = next(self.values)
        assert json_schema["schema"] == ANSWER_CONTRACT
        assert generation_failure(json.dumps(value), ANSWER_CONTRACT) == (
            "schema_generation_valid",
            "root",
        )
        return json.dumps(value)


def coverage(request, keys, *, kind="fact", supported=True, status="general", conditions=()):
    return {
        "request": request,
        "kind": kind,
        "supported": supported,
        "evidence": keys,
        "application": {"status": status, "circumstances": [], "conditions": list(conditions)},
    }


def wire(request, records, rows=None):
    return {
        "status": "answer",
        "responses": [{"source": k, "text": text} for k, text in records],
        "coverage": rows if rows is not None else [coverage(request, [k for k, _ in records])],
        "question": "",
        "search_query": "",
    }


def unit(quote):
    return {"id": "rule", "pdf_page": 12, "title": "Policy", "quote": quote}


def test_wire_pairs_sources_without_parallel_arrays_or_unresolved():
    q = "How many books may students borrow?"
    u = unit("Students may borrow two books.")
    value = wire(q, [("rule:1", "You may borrow two books.")])
    assert not {"selections", "answers", "limit", "unresolved"}.intersection(
        ANSWER_CONTRACT["properties"]
    )
    provider = Provider([copy.deepcopy(value), copy.deepcopy(value)])
    chat = GroundedChat(provider, Search([u]))
    a, b = chat.ask(q), chat.ask(q)
    assert a["text"] == b["text"] == "You may borrow two books. [PDF p. 12]"
    assert provider.calls == 2 and a["sources"] == b["sources"]


def test_bad_association_rejected_without_guessing_source():
    d = wire("How many books?", [("missing:1", "You may borrow two books.")])
    with pytest.raises(GroqError) as exc:
        GroundedChat().validate(d, [unit("Students may borrow two books.")])
    assert exc.value.rule == "source_membership"


def test_missing_inactive_values_agree_between_transport_and_validator():
    d = wire("How many books?", [("rule:1", "You may borrow two books.")])
    d.pop("question")
    d.pop("search_query")
    canonical = inactive_defaults(d)
    assert (
        generation_failure(json.dumps(canonical), ANSWER_CONTRACT)[0] == "schema_generation_valid"
    )
    GroundedChat().validate(d, [unit("Students may borrow two books.")])
    assert d["question"] == d["search_query"] == ""
    bad = dict(canonical)
    bad.pop("coverage")
    assert generation_failure(json.dumps(inactive_defaults(bad)), ANSWER_CONTRACT) == (
        "schema_required",
        "coverage",
    )


def test_general_refund_conditions_do_not_become_personal_uncertainty():
    u = EvidenceIndex().by_id["u32-00"]
    key, quote = next(
        (k, t) for k, t in passages(u).items() if t.startswith("Refunds in Exceptional")
    )
    q = "Can tuition fees be refunded in exceptional circumstances?"
    natural = "Exceptional circumstances may justify a full or partial refund of prepaid tuition if a student would not otherwise be eligible for a refund, subject to a decision by Financial & Business Services."
    assert verified_wording(natural, quote) == natural
    d = wire(
        q,
        [(key, natural)],
        [coverage(q, [key], conditions=["at the discretion of Financial & Business Services"])],
    )
    result = GroundedChat(Provider([d]), Search([u])).ask(q)
    assert (
        "circumstances you described" not in result["text"]
        and "Ask the university" not in result["text"]
    )
    assert result["sources"][0]["quote"] == quote and result["sources"][0]["pdf_page"] == 32
    assert natural in result["text"]


@pytest.mark.parametrize(
    "fact",
    [
        "I reached the exam hall 20 minutes after the exam started.",
        "I got to the exam hall 20 minutes after the exam started.",
        "I arrive at the exam hall twenty minutes after the exam began.",
        "Exam start already, I arrive 20 minutes after it started lah, can sit or not?",
    ],
)
def test_equivalent_arrival_facts_have_the_same_deterministic_proof(fact):
    rule = "Students who arrive within the first thirty (30) minutes after the commencement of the examination will be allowed to take the examination."
    proof = compare_threshold(rule, [fact])
    assert proof and proof.satisfied and proof.fact.value == 20
    assert proof.rule.limit.value == 30


@pytest.mark.parametrize(
    "fact",
    [
        "I got to the exam hall about 20 minutes after the exam started.",
        "I did not get to the exam hall 20 minutes after the exam started.",
        "If I got to the exam hall 20 minutes after the exam started?",
    ],
)
def test_uncertain_or_negated_measurements_are_not_proved(fact):
    rule = "Students who arrive within 30 minutes after the exam started may take the exam."
    assert compare_threshold(rule, [fact]) is None


def test_paraphrased_graduation_request_is_not_discarded():
    q = "Can I repeat the failed subject, and will it affect my graduation?"
    rows = [
        coverage("Can I repeat the failed subject", ["rule:1"], kind="permission"),
        coverage("Will my graduation be delayed?", [], kind="consequence", supported=False),
    ]
    cited = {"rule:1": "Students must repeat failed subjects."}
    decisions = assess_requests(q, coverage_for(q, rows, cited), cited, set(), set())
    assert any(
        d.request == "Will my graduation be delayed?" and d.status == "unanswered"
        for d in decisions
    )


def test_three_requests_keep_the_answered_part_and_report_missing_parts():
    q = "Can I repeat the subject, when must I register, and will it effect my graduation?"
    u = unit("Students must repeat failed subjects.")
    d = wire(
        q,
        [("rule:1", u["quote"])],
        [coverage("Can I repeat the subject", ["rule:1"], kind="permission")],
    )
    result = GroundedChat(Provider([d]), Search([u])).ask(q)
    assert "must repeat failed subjects" in result["text"]
    assert "only part" in result["text"] and "effect my graduation" not in result["text"]
    assert len(result["sources"]) == 1


def test_fee_quote_does_not_establish_permission_or_graduation_outcome():
    q = "Can I repeat a subject, and will this delay graduation?"
    quote = "Repeat of subjects will be charged based on the rate per credit hours at the date of repeat."
    rows = [
        coverage("Can I repeat a subject", ["rule:1"], kind="permission"),
        coverage("Will this delay graduation?", ["rule:1"], kind="consequence"),
    ]
    checked = coverage_for(q, rows, {"rule:1": quote})
    assert not any(row["supported"] for row in checked)


def test_new_subject_resets_deferment_but_followups_keep_their_referent():
    chat = GroundedChat()
    chat.last_query = "Can I defer my studies?"
    assert chat.context_query("Can I add a subject?") == ""
    assert chat.context_query("Can I repeat a subject?") == ""
    assert chat.context_query("Okay, but what if I stay away longer?") == chat.last_query
    chat.last_query = "Can I withdraw from university?"
    assert chat.context_query("Will I get my fees back?") == chat.last_query


def test_context_switch_keeps_no_unrelated_topic_from_personal_intro():
    chat = GroundedChat()
    chat.last_query = "Can I defer my studies?"
    assert (
        chat.context_query("I'm an international student. How do I replace my lost matric card?")
        == ""
    )
    assert chat.context_query("I'm an international student.") == chat.last_query


def test_lossless_paraphrase_keeps_guard_and_actor_and_rejects_new_facts():
    source = "Students must submit an application before the deadline."
    natural = "Before the deadline, you must submit your application."
    assert verified_wording(natural, source) == natural
    for bad in [
        "You may submit an application before the deadline.",
        "You must submit an application after the deadline.",
        "You must submit an application before the deadline and pay RM50.",
    ]:
        assert verified_wording(bad, source) != bad
    source = "Students must pay the university."
    assert (
        verified_wording("The university must pay students.", source)
        != "The university must pay students."
    )


def test_uncertainty_description_does_not_echo_informal_spelling():
    assert "effect my graduation" not in gap_description(
        "will it effect my graduation", "consequence"
    )


def test_personal_facts_are_not_invented_as_additional_subquestions():
    assert question_parts("I'm an international student. Can I apply for a refund?") == [
        "Can I apply for a refund"
    ]
    assert (
        len(
            question_parts("Something happened in my family. I need to pause studying temporarily.")
        )
        == 1
    )


def test_same_words_cannot_reverse_the_deadline_binding():
    quote = "Students must submit an application before the deadline."
    assert (
        verified_wording("Students must submit the deadline before an application.", quote)
        != "Students must submit the deadline before an application."
    )


def test_topic_switch_retains_only_explicit_personal_scope_and_latest_correction():
    history = [
        {"role": "user", "content": "I'm an international student. Can I defer my studies?"},
        {"role": "assistant", "content": "A previous policy answer."},
    ]
    assert personal_facts(history, "Can I add a subject?") == ["I'm an international student"]
    assert personal_facts(history, "Actually, I am a local student.") == ["I am a local student"]
    chat = GroundedChat()
    chat.history = history
    chat.last_query = history[0]["content"]
    payload = json.loads(chat._messages("Can I add a subject?", [])[-1]["content"])
    assert len(payload["conversation"]) == 1
    assert payload["student_facts"] == ["I'm an international student"]


def test_semantic_request_binding_does_not_add_a_false_missing_part():
    q = "How can I get my money back?"
    rows = [coverage("How do I request a refund?", ["rule:1"])]
    checked = coverage_for(q, rows, {"rule:1": "Students may submit a refund request."})
    assert len(checked) == 1
    assert checked[0]["supported"]


@pytest.mark.parametrize(
    "fact",
    [
        "I got to the exam hall 20 minutes after the exam started.",
        "Exam start already, I arrive 20 minutes after it started lah, can sit or not?",
    ],
)
def test_paired_contract_from_raw_json_through_final_http(monkeypatch, fact):
    from http.client import HTTPConnection
    from threading import Thread

    from university_api.groq_v3 import GroqV3
    from university_api.serve_chat import ChatServer

    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_testfixture")
    u = EvidenceIndex().by_id["u20-01"]
    pairs = passages(u)
    key, quote = next((k, t) for k, t in pairs.items() if "within the first thirty" in t)
    dependent = next(k for k, t in pairs.items() if "no additional time" in t)
    q = (
        fact
        if fact.endswith("?")
        else fact + " Can I sit the exam, and will I get additional time?"
    )
    parts = question_parts(q)
    d = wire(
        q,
        [(key, quote)],
        [
            coverage(part, [key, dependent], kind="permission", status="not_established")
            for part in parts
        ],
    )
    calls = []

    def complete(self, messages, json_schema, **kwargs):
        assert json_schema["schema"] == ANSWER_CONTRACT
        assert generation_failure(json.dumps(d), ANSWER_CONTRACT)[0] == "schema_generation_valid"
        calls.append(1)
        return json.dumps(d)

    monkeypatch.setattr(GroqV3, "complete", complete)
    with ChatServer(0) as server:
        server.retriever = Search([u])
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            c = HTTPConnection("127.0.0.1", server.server_port, timeout=30)
            c.request(
                "POST",
                "/api/chat",
                json.dumps({"question": q}),
                {"Content-Type": "application/json"},
            )
            response = c.getresponse()
            body = json.loads(response.read())
            c.close()
            assert response.status == 200
            assert "meets the rule" in body["text"] and "no additional time" in body["text"]
            assert "does not establish" not in body["text"]
            assert {s["pdf_page"] for s in body["sources"]} == {20}
            assert len(calls) == 1
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("fact", [
    "I arrive at the exam hall 20 minutes after the exam started, if my bus is on time.",
    "I arrive at the exam hall 20 minutes after the exam started, but that was not my actual arrival.",
    "Last year, I arrived at the exam hall 20 minutes after the exam started, can I enter today?",
])
def test_embedded_measurement_cannot_drop_a_qualifier_or_change_reference(fact):
    rule = "Students who arrive within 30 minutes after the exam started may take the exam."
    assert compare_threshold(rule, [fact]) is None
