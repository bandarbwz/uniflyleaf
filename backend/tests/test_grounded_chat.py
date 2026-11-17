"""Exercise the normal dialogue path with fixed provider decisions and verified units."""

import json

import pytest
from university_api.evidence_v2 import EvidenceIndex
from university_api.groq_client import GroqError
from university_api.grounded_chat import GroundedChat, passages


class Provider:
    def __init__(self, actions):
        self.actions = iter(actions)
        self.contexts = []

    def complete(self, messages, **kwargs):
        payload = json.loads(messages[-1]["content"])
        self.contexts.append(payload["conversation"])
        return json.dumps(next(self.actions)(payload))


def select_anchor(anchor):
    def choose(payload):
        for u in payload["evidence"]:
            for key, text in u["passages"].items():
                if anchor.lower() in text.lower():
                    return {
                        "status": "answer",
                        "selections": [key],
                        "question": "",
                        "search_query": "",
                    }
        raise AssertionError("Expected source missing from prompt.")

    return choose


@pytest.fixture(scope="module")
def search():
    from university_api.hybrid_retrieval import HybridRetriever

    return HybridRetriever()


@pytest.mark.parametrize(
    "question,page,anchor",
    [
        ("When should I renew my student pass?", 18, "at least 3 months"),
        (
            "How much is the overdue fine for an open collection library book?",
            37,
            "RM 1.00 per day",
        ),
        (
            "I have submitted my subject form. Does changing a module incur a charge?",
            34,
            "after the submission",
        ),
    ],
)
def test_render_from_real_retrieval(question, page, anchor, search):
    chat = GroundedChat(Provider([select_anchor(anchor)]), search)
    result = chat.ask(question)
    source = result["sources"][0]
    original = search.by_id[source["id"].rsplit(":", 1)[0]]
    assert source["quote"] in original["quote"] and source["pdf_page"] == page
    expected = source["quote"] + f" [PDF p. {page}]"
    if page == 34:
        assert result["text"].endswith(expected)
        assert {s["pdf_page"] for s in result["sources"]} == {7, 34}
        assert "weeks of the semester" in result["text"]
    else:
        assert result["text"] == expected


def test_calculation_followup(search):
    client = Provider([select_anchor("cumulative grade point average")])
    chat = GroundedChat(client, search)
    assert chat.ask("how can i know my cgpa")["status"] == "clarification"
    answer = chat.ask("calculate")
    assert client.contexts[-1][-2]["content"].endswith("recorded result?")
    assert "32.01" not in answer["text"] and "portal" not in answer["text"].lower()


def test_only_real_selected_grade_row():
    unit = EvidenceIndex.payload(next(u for u in EvidenceIndex().units if "table" in u))
    key, row = next(iter(passages(unit).items()))
    draft = {"status": "answer", "selections": [key], "question": "", "search_query": ""}
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render("grade", {}, draft, [unit])
    assert result["sources"][0]["quote"] == row and unit["title"] in result["text"]
    for change in [
        {"selections": ["unknown"]},
        {"claims": ["shown in portal"]},
        {"question": ["invalid type"]},
    ]:
        with pytest.raises(GroqError):
            chat.validate({**draft, **change}, [unit])


def test_followup_ignores_inactive_fields(search):
    def recorded_reply(_):
        return {
            "question": "how can i know my cgpa",
            "search_query": "unused",
            "selections": ["u10-01:2"],
            "status": "answer",
        }

    chat = GroundedChat(Provider([recorded_reply]), search)
    chat.ask("how can i know my cgpa")
    result = chat.ask("calculate")
    assert result["text"] == result["sources"][0]["quote"] + " [PDF p. 10]"
    assert "total grade points" in result["text"]
    assert "how can i know" not in result["text"]


@pytest.mark.parametrize(
    "question,uid,expected",
    [
        ("Which IELTS score corresponds to CEFR High B2?", "lang-1-5", "6.5"),
        (
            "What happens after five days of clinical posting absence without permission?",
            "offence-15",
            "5 days barred",
        ),
        ("I am a new student withdrawing within 14 days. What is the refund?", "refund-new", "80%"),
    ],
)
def test_reviewed_rows_through_chat(search, question, uid, expected):
    def choose(payload):
        key = next(k for u in payload["evidence"] for k in u["passages"] if k.startswith(uid + ":"))
        return {"status": "answer", "selections": [key], "question": "", "search_query": ""}

    result = GroundedChat(Provider([choose]), search).ask(question)
    assert expected in result["text"]
    if uid == "refund-new":
        assert {s["pdf_page"] for s in result["sources"]} == {30, 31}
        assert "discretionary" in result["text"]


def test_context_changes_weight_explanation(search):
    choice = select_anchor("total credit hours")
    chat = GroundedChat(Provider([choice, choice]), search)
    chat.ask("How do I calculate CGPA?")
    result = chat.ask("My semesters have different credit hours.")
    assert "contributes more" in result["text"]
    assert any("total credit hours" in s["quote"].lower() for s in result["sources"])


def test_reported_interactive_sequence():
    chat = GroundedChat()
    exam = chat.ask(" how much I need to pay to join the exam?")
    assert exam["sources"][0]["pdf_page"] == 37 and "40%" not in exam["text"]
    late = chat.ask("Can I add subject after two weeks?")
    assert {source["pdf_page"] for source in late["sources"]} == {7, 34}
    assert chat.ask("What is the assessment fee?")["status"] == "clarification"
    assert chat.ask("special consideration")["sources"][0]["pdf_page"] == 35
    both = chat.ask("How can I calculate my Cgpa and Where can I see my gpa?")
    assert both["status"] == "answer" and "navigation" in both["text"] and chat.calls == 0


def test_assessment_options_preserve_fee_scope():
    for follow, page in [("final exam", 37), ("re-mark", 35)]:
        chat = GroundedChat()
        assert chat.ask("What is the assessment fee?")["status"] == "clarification"
        result = chat.ask(follow)
        assert result["sources"][0]["pdf_page"] == page
        if follow == "re-mark":
            assert "RM500.00" in result["sources"][0]["quote"]
        assert chat.calls == 0


def test_external_transfer_fee_cannot_answer_unscoped_payment():
    unit = {
        "id": "test-transfer",
        "pdf_page": 36,
        "title": "Credit transfer",
        "quote": "For any external transfer course: 40% of subject fee or exam fee of the subject whichever is higher the fee is not refundable.",
    }
    draft = {
        "status": "answer",
        "question": "",
        "search_query": "",
        "selections": ["test-transfer:1"],
    }
    chat = GroundedChat()
    for question, status in [
        ("What's the cost to enter the assessment hall?", "clarification"),
        ("How much does an external course transfer cost?", "answer"),
    ]:
        result = chat._render(question, {}, draft, [unit])
        assert result["status"] == status
        assert ("40%" in result["text"]) == (status == "answer")


def test_standalone_credit_comparison_and_personal_readiness():
    chat = GroundedChat()
    answer = chat.ask("My first semester had 12 credits and my second had 18. Which counts more?")
    assert "second semester" in answer["text"] and "60.0%" in answer["text"]
    passport = chat.ask("What exact day will my passport be ready?")
    assert "cannot see" in passport["text"] and passport["sources"][0]["pdf_page"] == 38


def test_registration_fee_needs_transaction():
    chat = GroundedChat()
    assert (
        chat.ask("I already submitted the registration form. Is there a charge?")["status"]
        == "clarification"
    )
    answer = chat.ask("I meant adding a subject.")
    assert (
        "RM100 per subject" in answer["text"]
        and "RM100.00 per subject" in answer["sources"][0]["quote"]
    )


def test_one_unsent_reservation_wait_keeps_payload(monkeypatch):
    from university_api.groq_client import GroqClient
    from university_api.groq_v3 import GroqV3

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    calls = []
    waits = []

    def send(self, messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            raise GroqError("Please wait 17 seconds; no request sent.")
        return "done"

    monkeypatch.setattr(GroqClient, "complete", send)
    monkeypatch.setattr("university_api.groq_v3.time.sleep", waits.append)
    payload = [{"role": "user", "content": "test"}]
    assert GroqV3().complete(payload) == "done"
    assert calls == [payload, payload] and waits == [17]

    def reject(*args, **kwargs):
        raise GroqError("Groq rate limit; provider received request.")

    monkeypatch.setattr(GroqClient, "complete", reject)
    with pytest.raises(GroqError):
        GroqV3().complete(payload)
    assert waits == [17]


def test_resource_fee_has_source_but_no_invented_amount():
    chat = GroundedChat()
    for question in ("What is the resource fee?", "How much is my resources fee?"):
        answer = chat.ask(question)
        assert answer["status"] == "answer"
        assert "does not give a fixed" in answer["text"]
        assert answer["sources"][0]["pdf_page"] == 32
        assert "these fees are not refundable" in answer["sources"][0]["quote"]
    assert chat.calls == 0


def test_fixed_provider_contract_and_visa_followup(search):
    client = Provider([select_anchor("at least 3 months"), select_anchor("One Stop Centre")])
    chat = GroundedChat(client, search)
    schema = chat.answer_schema([])
    unit = EvidenceIndex.payload(search.by_id["u32-00"])
    assert chat.answer_schema([unit]) == schema
    assert schema["schema"]["properties"]["responses"]["items"]["properties"] == {"source": {"type": "string"}, "text": {"type": "string"}}
    for question in ("When should I renew my visa?", "Where do I submit it?"):
        answer = chat.ask(question)
        assert answer["status"] == "answer"
        assert answer["sources"][0]["pdf_page"] == 18
    assert client.contexts[-1][0]["content"] == "When should I renew my visa?"


def test_generated_guidance_keeps_complete_condition_and_original_source():
    unit = {
        "id": "demo",
        "pdf_page": 7,
        "title": "Submission",
        "quote": "Students are required to submit the form prior to registration.",
    }
    chat = GroundedChat()
    for proposal, expected in [
        ("You must submit the form before registration.", "You must"),
        (
            "You may submit the form after registration.",
            "You must submit the form before registration.",
        ),
        ("You must pay RM100.", "You must submit the form before registration."),
    ]:
        draft = {
            "status": "answer",
            "selections": ["demo:1"],
            "answers": [proposal],
            "question": "",
            "search_query": "",
        }
        chat.validate(draft, [unit])
        result = chat._render("When do I submit the form?", {}, draft, [unit])
        assert result["text"].startswith(expected)
        assert result["sources"][0]["quote"] == unit["quote"]


@pytest.mark.parametrize(
    "question,uid,anchor,expected",
    [
        (
            "How many consecutive semesters can I defer my studies?",
            "u06-01",
            "two consecutive",
            "two consecutive semesters",
        ),
        (
            "Something unexpected happened and I need to stop studying temporarily.",
            "u06-01",
            "written application",
            "apply in writing",
        ),
        (
            "Would I have to start my degree all over again?",
            "u06-01",
            "two consecutive",
            "does not establish an automatic degree restart",
        ),
        (
            "Can I pay my tuition fees in installments?",
            "u29-00",
            "monthly equal",
            "does not establish a general tuition",
        ),
        (
            "Can you guarantee my scholarship will be renewed?",
            "u29-00",
            "guarantees payment",
            "cannot confirm scholarship renewal",
        ),
    ],
)
def test_student_guidance(question, uid, anchor, expected):
    unit = EvidenceIndex.payload(EvidenceIndex().by_id[uid])
    key = next(k for k, text in passages(unit).items() if anchor in text)
    chat = GroundedChat()
    draft = {
        "status": "answer",
        "selections": [key],
        "answers": ["Approval is guaranteed."],
        "question": "",
        "search_query": "",
    }
    chat.validate(draft, [unit])
    result = chat._render(question, {}, draft, [unit])
    assert expected in result["text"]
    assert "Approval is guaranteed" not in result["text"]
    for source in result["sources"]:
        assert source["quote"] == passages(unit)[source["id"]]


def test_deferment_followup_and_explicit_topic_switch():
    chat = GroundedChat()
    chat.last_query = "I need to stop studying temporarily."
    chat.history = [{"role": "user", "content": chat.last_query}]
    assert chat.context_query("Okay, but what if I stay away longer?") == chat.last_query
    new = "What about overdue library books?"
    assert chat.context_query(new) == ""
    payload = json.loads(chat._messages(new, [])[-1]["content"])
    assert payload["conversation"] == [{"role": "user", "content": new}]


@pytest.mark.parametrize("uid", ["u06-01", "u16-02"])
def test_indirect_break_with_either_source(uid):
    unit = EvidenceIndex.payload(EvidenceIndex().by_id[uid])
    draft = select_anchor("written application")({"evidence": [{"passages": passages(unit)}]})
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render("I need to stop studying temporarily.", {}, draft, [unit])
    assert "apply in writing" in result["text"] and "valid reason" in result["text"]
    assert all(
        s["pdf_page"] == unit["pdf_page"] and s["quote"] in unit["quote"] for s in result["sources"]
    )


def test_evidence_sufficiency_exception_and_multiple_pages():
    first = {
        "id": "a",
        "title": "Borrowing",
        "pdf_page": 1,
        "quote": "Students may borrow books. However, reference books cannot be borrowed.",
    }
    second = {
        "id": "b",
        "title": "Returns",
        "pdf_page": 2,
        "quote": "Return books at the library desk.",
    }
    question = "Can I borrow books and where do I return them?"
    draft = {
        "status": "answer",
        "selections": ["a:1", "b:1"],
        "answers": ["You may borrow books.", second["quote"]],
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, [first, second])
    result = chat._render(question, {}, draft, [first, second])
    assert [(s["pdf_page"], s["quote"]) for s in result["sources"]] == [
        (1, "Students may borrow books."),
        (2, second["quote"]),
        (1, "However, reference books cannot be borrowed."),
    ]
    assert "You may borrow books." in result["text"] and "cannot be borrowed" in result["text"]


def test_valid_but_unrelated_source_for_invented_claim():
    unit = {"id": "a", "title": "Borrowing", "pdf_page": 1, "quote": "Books are available on loan."}
    draft = {
        "status": "answer",
        "selections": ["a:1"],
        "answers": ["Scholarship renewal is guaranteed within 30 days."],
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render("Will my funding be extended?", {}, draft, [unit])
    assert result["status"] == "unsupported" and not result["sources"]


@pytest.mark.parametrize(
    "bad", ["You may renew within 90 days.", "Renewal is guaranteed.", "Renewal costs RM500."]
)
def test_model_cannot_erase_condition_or_add_policy(bad):
    from university_api.grounded_chat import verified_wording

    quote = "If approval is granted, international students are permitted to renew within 30 days."
    safe = verified_wording(bad, quote)
    assert safe == "If approval is granted, international students may renew within 30 days."
    reordered = "International students may renew within 30 days if approval is granted."
    assert verified_wording(reordered, quote) == reordered


def test_single_sufficient_citation_and_unsupported_source_free():
    unit = {"id": "a", "title": "Loans", "pdf_page": 1, "quote": "Students may borrow books."}
    chat = GroundedChat()
    draft = {
        "status": "answer",
        "selections": ["a:1"],
        "answers": ["You may borrow books."],
        "question": "",
        "search_query": "",
    }
    chat.validate(draft, [unit])
    result = chat._render("Can I borrow books?", {}, draft, [unit])
    assert result["text"] == "You may borrow books. [PDF p. 1]"
    assert [s["quote"] for s in result["sources"]] == [unit["quote"]]
    result = chat._render("When is graduation?", {}, draft, [unit])
    assert result["status"] == "unsupported" and result["sources"] == []


def test_correction_replaces_topic_but_conditions_keep_it():
    chat = GroundedChat()
    chat.last_query = "Can I pay tuition in instalments?"
    for question in (
        "Does that apply to international students?",
        "What if I cannot afford it?",
        "And what happens after that?",
    ):
        assert chat.context_query(question) == chat.last_query
    assert chat.context_query("Actually, I'm asking about library fees.") == ""


@pytest.mark.parametrize(
    "question",
    [
        "I'm an international student at City University. Something happened in my family, and I might need to stop studying for a few months. I don't want to lose my place or start my degree again. What are my options, and is there anything I need to be careful about?",
        "My family needs me at home for a term. Is there a way to take a break from my course without leaving for good?",
    ],
)
def test_supported_policy_survives_model_abstention(question, search):
    def abstain(_):
        return {
            "status": "unsupported",
            "selections": [],
            "answers": [],
            "limit": "none",
            "question": "",
            "search_query": "",
        }

    chat = GroundedChat(Provider([abstain]), search)
    result = chat.ask(question)
    assert result["status"] == "answer"
    assert "apply in writing" in result["text"] and "valid reason" in result["text"]
    assert "does not decide" in result["text"] and "automatically" in result["text"]
    assert all(
        s["pdf_page"] in (6, 16) and s["quote"] in search.by_id[s["id"].split(":")[0]]["quote"]
        for s in result["sources"]
    )


@pytest.mark.parametrize("bad_key", ["unknown:1", "c:1"])
def test_partial_library_answer_survives_bad_second_claim(bad_key):
    evidence = [
        {"id": "b", "pdf_page": 1, "title": "Borrowing", "quote": "Students may borrow books."},
        {
            "id": "c",
            "pdf_page": 2,
            "title": "Passports",
            "quote": "Passports require identification.",
        },
    ]
    draft = {
        "status": "answer",
        "selections": ["b:1", bad_key],
        "answers": ["You may borrow books.", "Funding is guaranteed."],
        "limit": "none",
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, evidence)
    result = chat._render("Can I borrow books and obtain funding?", {}, draft, evidence)
    assert result["status"] == "answer" and "only part" in result["text"]
    assert "You may borrow books." in result["text"] and "guaranteed" not in result["text"]
    assert [src["quote"] for src in result["sources"]] == [evidence[0]["quote"]]


def test_abstention_on_unrelated_topic_stays_source_free():
    unit = EvidenceIndex.payload(EvidenceIndex().by_id["u16-02"])
    draft = {
        "status": "unsupported",
        "selections": [],
        "answers": [],
        "limit": "none",
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    result = chat._render("How do I bake rye bread?", {}, draft, [unit])
    assert result["status"] == "unsupported" and not result["sources"]


def test_local_recovery_outside_deferment_preserves_exception():
    unit = {
        "id": "borrowing",
        "pdf_page": 37,
        "title": "Borrowing",
        "quote": "Students are permitted to borrow two library books at a time. However, reference books must remain in the library.",
    }
    chat = GroundedChat()
    result = chat._render(
        "Are students permitted to borrow two library books at a time?",
        {},
        {"status": "unsupported", "selections": [], "answers": []},
        [unit],
    )
    assert result["status"] == "answer"
    assert "You may borrow two library books at a time." in result["text"]
    assert "reference books must remain" in result["text"]
    assert [s["quote"] for s in result["sources"]] == list(passages(unit).values())


def test_scholarship_uncertainty_keeps_independent_answer():
    unit = {
        "id": "calendar",
        "pdf_page": 5,
        "title": "Calendar",
        "quote": "The academic year has three semesters.",
    }
    draft = {
        "status": "answer",
        "selections": ["calendar:1"],
        "answers": [unit["quote"]],
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render(
        "How many semesters are in the academic year, and is scholarship renewal guaranteed?",
        {},
        draft,
        [unit],
    )
    assert result["status"] == "answer" and "three semesters" in result["text"]
    assert "only part" in result["text"] and len(result["sources"]) == 1


def test_two_independent_questions_can_recover_two_rules_and_omit_unknown():
    units = [
        {
            "id": "a",
            "pdf_page": 12,
            "title": "Laboratory",
            "quote": "Students must wear safety glasses in the laboratory.",
        },
        {
            "id": "b",
            "pdf_page": 37,
            "title": "Borrowing",
            "quote": "Students may borrow two library books at a time.",
        },
    ]
    question = "Must students wear safety glasses in the laboratory? May students borrow two library books at a time? Who won the space race?"
    chat = GroundedChat()
    result = chat._render(
        question, {}, {"status": "unsupported", "selections": [], "answers": []}, units
    )
    assert result["status"] == "answer" and "only part" in result["text"]
    assert [s["quote"] for s in result["sources"]] == [u["quote"] for u in units]


@pytest.mark.parametrize("output", ["not JSON", '{"status":"answer","selections":[null]}'])
def test_malformed_output_only_recovers_with_independent_support(output):
    from unittest.mock import Mock

    unit = {
        "id": "lab",
        "title": "Laboratory",
        "pdf_page": 12,
        "quote": "Students must wear safety glasses in the laboratory.",
    }
    search = Mock()
    search.select.return_value = [unit]
    client = Mock()
    client.complete.return_value = output
    chat = GroundedChat(client, search)
    answer = chat.ask("Must students wear safety glasses in the laboratory?")
    assert "safety glasses" in answer["text"] and answer["sources"][0]["quote"] == unit["quote"]
    assert answer["sources"][0]["pdf_page"] == 12 and client.complete.call_count == 1
    with pytest.raises(GroqError) as caught:
        GroundedChat(client, search).ask("Which planets have rings?")
    assert caught.value.category == "model_validation"


def test_unresolved_concern_must_come_from_student():
    unit = {
        "id": "lab",
        "title": "Laboratory",
        "pdf_page": 12,
        "quote": "Students must wear safety glasses in the laboratory.",
    }
    q = "What must I wear in the laboratory, and will I receive an exemption?"
    draft = {
        "status": "answer",
        "selections": ["lab:1"],
        "answers": ["You must wear safety glasses in the laboratory."],
        "limit": "individual_decision",
        "unresolved": "will I receive an exemption",
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render(q, {}, draft, [unit])
    assert "will I receive an exemption” remains unconfirmed" in result["text"]
    assert result["sources"][0]["quote"] == unit["quote"]
    draft["unresolved"] = "Everyone qualifies for an exemption"
    assert "Everyone qualifies" not in chat._render(q, {}, draft, [unit])["text"]


def test_invalid_completion_with_reviewed_financial_conditions(search):
    from unittest.mock import Mock

    client = Mock()
    client.complete.return_value = "{broken"
    result = GroundedChat(client, search).ask("Can students pay tuition fees in instalments?")
    assert result["status"] == "answer" and "does not establish a general tuition" in result["text"]
    quotes = [s["quote"].lower() for s in result["sources"]]
    assert any("sponsorship or loan" in q for q in quotes) and any("6 months" in q for q in quotes)
    assert all(s["pdf_page"] == 29 for s in result["sources"]) and client.complete.call_count == 1


def test_every_original_prose_citation_is_a_contiguous_source_quote():
    for original in EvidenceIndex().units:
        unit = EvidenceIndex.payload(original)
        source = unit["reviewed_table"] if "reviewed_table" in unit else unit["quote"]
        for key, quote in passages(unit).items():
            assert quote in source, key


def test_equivalent_duration_preserves_unit_and_modality():
    from university_api.grounded_chat import verified_wording

    passage = "Students may apply within two weeks if approval is granted."
    equivalent = "You may apply within 2 weeks if approval is granted."
    assert verified_wording(equivalent, passage) == equivalent
    for wrong in (
        "You may apply within 2 days if approval is granted.",
        "You must apply within 2 weeks.",
        "You may apply within 12 weeks if approval is granted.",
    ):
        assert (
            verified_wording(wrong, passage)
            == "You may apply within two weeks if approval is granted."
        )


def test_shared_section_heading_cannot_justify_unrelated_extra_citation():
    unit = {
        "id": "services",
        "title": "Services: equipment loans and repairs",
        "pdf_page": 11,
        "quote": "Students may borrow equipment. The courtyard contains flowers.",
    }
    draft = {
        "status": "answer",
        "selections": ["services:1", "services:2"],
        "answers": ["You may borrow equipment.", "The courtyard contains flowers."],
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render("May I borrow equipment?", {}, draft, [unit])
    assert [s["quote"] for s in result["sources"]] == ["Students may borrow equipment."]
    assert "flowers" not in result["text"]


@pytest.mark.parametrize(
    "topic,question,quote",
    [
        (
            "Library",
            "Can you guarantee I can borrow a laptop tomorrow?",
            "Students may request a laptop loan.",
        ),
        ("Funding", "Is my grant renewal guaranteed?", "Students may apply for grant renewal."),
        (
            "Academic",
            "Does the university promise I will graduate?",
            "Students must complete all graduation requirements to graduate.",
        ),
    ],
)
def test_main_promise_cannot_be_hidden_by_relevant_procedure(topic, question, quote):
    unit = {"id": "rule", "title": topic, "pdf_page": 12, "quote": quote}
    draft = {
        "status": "answer",
        "selections": ["rule:1"],
        "answers": [quote],
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render(question, {}, draft, [unit])
    assert result["text"].startswith("The cited handbook policy does not confirm")
    assert "Ask the university" in result["text"] and result["sources"][0]["quote"] == quote


def test_coverage_tracks_independent_missing_information_without_fabrication():
    unit = {
        "id": "rule",
        "title": "Laboratory",
        "pdf_page": 12,
        "quote": "Students must wear safety glasses.",
    }
    question = "Must I wear safety glasses, and am I eligible for an exemption?"
    draft = {
        "status": "answer",
        "selections": ["rule:1"],
        "answers": ["You must wear safety glasses."],
        "question": "",
        "search_query": "",
        "coverage": [
            {
                "request": "Must I wear safety glasses",
                "kind": "obligation",
                "supported": True,
                "evidence": ["rule:1"],
            },
            {
                "request": "am I eligible for an exemption",
                "kind": "eligibility",
                "supported": True,
                "evidence": ["rule:1"],
            },
        ],
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render(question, {}, draft, [unit])
    assert (
        "am I eligible for an exemption" in result["text"] and "Still unconfirmed" in result["text"]
    )
    assert "You must wear safety glasses." in result["text"]


def test_fully_supported_fact_does_not_add_uncertainty():
    unit = {
        "id": "rule",
        "title": "Library",
        "pdf_page": 12,
        "quote": "Students may borrow two books.",
    }
    question = "How many books may students borrow?"
    draft = {
        "status": "answer",
        "selections": ["rule:1"],
        "answers": ["You may borrow two books."],
        "question": "",
        "search_query": "",
        "coverage": [
            {"request": question, "kind": "fact", "supported": True, "evidence": ["rule:1"]}
        ],
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    assert (
        chat._render(question, {}, draft, [unit])["text"] == "You may borrow two books. [PDF p. 12]"
    )


@pytest.mark.parametrize("support", [[], ["missing:1"]])
def test_coverage_cannot_use_missing_citations_as_proof(support):
    unit = {
        "id": "rule",
        "title": "Library",
        "pdf_page": 12,
        "quote": "Students may borrow two books.",
    }
    question = "How many books may I borrow, and where can I collect them?"
    draft = {
        "status": "answer",
        "selections": ["rule:1"],
        "answers": ["You may borrow two books."],
        "question": "",
        "search_query": "",
        "coverage": [
            {
                "request": "where can I collect them",
                "kind": "fact",
                "supported": True,
                "evidence": support,
            }
        ],
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render(question, {}, draft, [unit])
    assert "You may borrow two books." in result["text"]
    assert "Still unconfirmed: where can I collect them" in result["text"]
    assert len(result["sources"]) == 1


def test_general_explicit_eligibility_does_not_need_personal_disclaimer():
    unit = {
        "id": "rule",
        "title": "Library",
        "pdf_page": 12,
        "quote": "Registered students are eligible to borrow books.",
    }
    question = "Are registered students eligible to borrow books?"
    draft = {
        "status": "answer",
        "selections": ["rule:1"],
        "answers": [unit["quote"]],
        "question": "",
        "search_query": "",
        "coverage": [
            {"request": question, "kind": "eligibility", "supported": True, "evidence": ["rule:1"]}
        ],
    }
    chat = GroundedChat()
    chat.validate(draft, [unit])
    result = chat._render(question, {}, draft, [unit])
    assert "unconfirmed" not in result["text"]
    assert "Ask the university" not in result["text"]


def scope_reply(question, application, circumstances=(), conditions=(), supported=True):
    """Script the provider's applicability assessment using the normal answer contract."""

    def choose(payload):
        key, quote = next(
            (key, quote) for unit in payload["evidence"] for key, quote in unit["passages"].items()
        )
        return {
            "status": "answer",
            "selections": [key],
            "answers": [quote],
            "coverage": [
                {
                    "request": question,
                    "kind": "eligibility",
                    "supported": supported,
                    "evidence": [key],
                    "application": {
                        "status": application,
                        "circumstances": list(circumstances),
                        "conditions": list(conditions),
                    },
                }
            ],
            "question": "",
            "search_query": "",
        }

    return choose


class ScopedSearch:
    """Supply test passages while exercising real prompt, validation and rendering."""

    def __init__(self, quote):
        self.unit = {"id": "rule", "title": "Policy", "pdf_page": 12, "quote": quote}

    def select(self, *_args):
        return [self.unit]


@pytest.mark.parametrize(
    "quote,fact,question,assessment,conditions,expected",
    [
        (
            "If a borrowed device is accidentally lost or damaged, students must pay its price.",
            "My borrowed device was stolen.",
            "Do I have to pay for the device?",
            "not_established",
            ("accidentally lost or damaged",),
            "does not establish whether it applies",
        ),
        (
            "If a borrowed device is accidentally lost or damaged, students must pay its price.",
            "My borrowed device was stolen.",
            "Do I have to pay for the device?",
            "applies",
            ("accidentally lost",),
            "does not establish whether it applies",
        ),
        (
            "Students may claim a travel subsidy if they have written approval.",
            "I am travelling for an approved programme.",
            "Can I claim a travel subsidy?",
            "conditional",
            ("written approval",),
            "applies only if the stated conditions are met",
        ),
        (
            "Exchange students are not eligible for the housing subsidy.",
            "I am an exchange student.",
            "Can I receive the housing subsidy?",
            "excluded",
            ("exchange students",),
            None,
        ),
        (
            "Registered students may book a study room.",
            "I am a registered student.",
            "Can I book a study room?",
            "applies",
            ("registered students",),
            None,
        ),
        (
            "If students have paid the deposit and signed the agreement, they may collect their keys.",
            "I have paid the deposit and signed the agreement.",
            "Can I collect my keys?",
            "applies",
            ("paid the deposit", "signed the agreement"),
            None,
        ),
        (
            "If students have paid the deposit and signed the agreement, they may collect their keys.",
            "I have paid the deposit.",
            "Can I collect my keys?",
            "applies",
            ("paid the deposit",),
            "applies only if the stated conditions are met",
        ),
        (
            "If students have paid the deposit and signed the agreement, they may collect their keys.",
            "I have not paid the deposit, but I have signed the agreement.",
            "Can I collect my keys?",
            "applies",
            ("paid the deposit", "signed the agreement"),
            "does not establish whether it applies",
        ),
    ],
)
def test_policy_application_across_domains(quote, fact, question, assessment, conditions, expected):
    # A singular first-person case can match the generic policy's plural class.
    provider = Provider([scope_reply(question, assessment, [fact], conditions)])
    chat = GroundedChat(provider, ScopedSearch(quote))

    result = chat.ask(f"{fact} {question}")

    assert result["status"] == "answer"
    assert result["sources"][0]["quote"] == quote
    assert result["sources"][0]["pdf_page"] == 12
    assert len(provider.contexts) == 1
    if expected:
        assert expected in result["text"]
        assert "Ask the university" in result["text"]
    else:
        assert result["text"] == f"{quote} [PDF p. 12]"


def test_policy_application_uses_new_user_facts_on_followup():
    quote = "If students have paid the deposit, they may collect their keys."
    first = "Can I collect my keys?"
    fact = "I paid the deposit."
    followup = "Does that mean I can collect my keys now?"
    provider = Provider(
        [
            scope_reply(first, "conditional", conditions=["paid the deposit"]),
            scope_reply(followup, "applies", [fact], ["paid the deposit"]),
        ]
    )
    chat = GroundedChat(provider, ScopedSearch(quote))

    assert "only if" in chat.ask(first)["text"]
    assert chat.ask(f"{fact} {followup}")["text"] == f"{quote} [PDF p. 12]"
    assert provider.contexts[-1][0]["content"] == first
    assert len(provider.contexts) == 2


def test_policy_application_preserves_independent_answer_and_rejects_invented_scope():
    question = "When does the laboratory close, and can I enter after hours if I lost my pass?"
    evidence = [
        {
            "id": "hours",
            "title": "Laboratory hours",
            "pdf_page": 14,
            "quote": "The laboratory closes at 6 pm.",
        },
        {
            "id": "access",
            "title": "Laboratory access",
            "pdf_page": 15,
            "quote": "Students with a valid pass may enter the laboratory after hours.",
        },
    ]
    draft = {
        "status": "answer",
        "selections": ["hours:1", "access:1"],
        "answers": [evidence[0]["quote"], evidence[1]["quote"]],
        "coverage": [
            {
                "request": "When does the laboratory close",
                "kind": "fact",
                "supported": True,
                "evidence": ["hours:1"],
                "application": {"status": "general", "circumstances": [], "conditions": []},
            },
            {
                "request": "can I enter after hours if I lost my pass",
                "kind": "permission",
                "supported": True,
                "evidence": ["access:1"],
                "application": {
                    "status": "applies",
                    "circumstances": [question],
                    "conditions": ["lost my pass"],
                },
            },
        ],
        "question": "",
        "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, evidence)

    result = chat._render(question, {}, draft, evidence)

    assert result["text"].startswith("The laboratory closes at 6 pm. [PDF p. 14]")
    assert "does not establish whether it applies" in result["text"]
    assert [source["quote"] for source in result["sources"]] == [u["quote"] for u in evidence]


def test_stolen_book_returns_documented_costs_with_scope_uncertainty(search):
    question = "My backpack was stolen with a library book inside. What costs does the handbook say I would have to cover?"
    select = select_anchor("accidentally lost or damaged")

    def choose(payload):
        draft = select(payload)
        draft["coverage"] = [
            {
                "request": "What costs does the handbook say I would have to cover?",
                "kind": "obligation",
                "supported": False,
                "evidence": draft["selections"],
                "application": {
                    "status": "not_established",
                    "circumstances": ["My backpack was stolen with a library book inside."],
                    "conditions": ["accidentally lost or damaged"],
                },
            }
        ]
        return draft

    provider = Provider([choose])
    result = GroundedChat(provider, search).ask(question)

    assert result["status"] == "answer"
    assert result["text"].startswith("The cited handbook gives a related rule")
    assert "RM30 processing fee" in result["text"] and "outstanding fines" in result["text"]
    assert [source["pdf_page"] for source in result["sources"]] == [37]
    assert result["sources"][0]["quote"] in search.by_id["u37-03"]["quote"]
    assert len(provider.contexts) == 1


def test_policy_application_keeps_a_separately_stated_exception():
    rule = "If a resident paid the deposit and signed the agreement, they may collect their keys."
    exception = "However, residents with an open review may not collect keys."
    fact = "I paid the deposit and signed the agreement, and I have an open review."
    question = "Can I collect my keys?"

    def choose(payload):
        draft = scope_reply(question, "excluded", [fact], ["open review"])(payload)
        draft["selections"] = ["rule:2", "rule:1"]
        draft["answers"] = [exception, rule]
        draft["coverage"][0]["evidence"] = ["rule:2"]
        return draft

    provider = Provider([choose])
    result = GroundedChat(provider, ScopedSearch(f"{rule} {exception}")).ask(f"{fact} {question}")

    assert result["text"].splitlines() == [f"{exception} [PDF p. 12]", f"{rule} [PDF p. 12]"]
    assert [source["quote"] for source in result["sources"]] == [exception, rule]


@pytest.mark.parametrize(
    "question",
    ["Will I get my fees back?", "Then can get back the money ah?"],
)
def test_semantic_withdrawal_followup_preserves_history(question):
    chat = GroundedChat()
    chat.last_query = "Can I withdraw from university?"
    chat.history = [
        {"role": "user", "content": chat.last_query},
        {"role": "assistant", "content": "What would you like to know about withdrawal?"},
    ]
    assert chat.context_query(question) == chat.last_query
    payload = json.loads(chat._messages(question, [])[-1]["content"])
    assert payload["conversation"][0]["content"] == chat.last_query
    assert chat.context_query("Will I need to renew my passport?") == ""
    assert chat.context_query("What about overdue library books?") == ""


def test_full_conditional_rule_can_be_rephrased_without_changing_its_scope():
    from university_api.grounded_chat import verified_wording

    quote = "Students who arrive within 30 minutes after the start of the exam may take the exam."
    proposed = "If you arrive within 30 minutes after the start of the exam, you may take the exam."
    assert verified_wording(proposed, quote) == proposed
    for bad in (
        "You may take the exam.",
        "If you arrive within 40 minutes after the start of the exam, you may take the exam.",
        "If you arrive within 30 minutes before the start of the exam, you may take the exam.",
        "If you arrive within 30 minutes after the start of the exam, you must take the exam.",
    ):
        assert verified_wording(bad, quote) == proposed


@pytest.mark.parametrize(
    "question,page,anchor",
    [
        ("Exam start already, I arrive 20 minutes after it started lah, can sit or not?", 20, "within the first thirty"),
        ("book kena stolen with my bag, need pay how much ah?", 37, "accidentally lost or damaged"),
        ("i need stop study awhile cos family problem", 6, "written application"),
    ],
)
def test_informal_questions_reach_the_real_governing_evidence(search, question, page, anchor):
    chat = GroundedChat(retriever=search)
    evidence, content = chat.prepare(question, question)
    assert any(unit["pdf_page"] == page and anchor in unit["quote"] for unit in evidence)
    assert "Malaysian expressions" in content[0]["content"]


def test_answer_output_allowance_matches_packing(search):
    from university_api.groq_v3 import estimate

    class Capture:
        def complete(self, messages, max_tokens, json_schema):
            assert max_tokens == 2048
            assert estimate(messages, json_schema, max_tokens) <= 7200
            return '{"status":"clarification","selections":[],"answers":[],"question":"Which fee did you pay?","search_query":""}'

    result = GroundedChat(Capture(), search).ask("Could I request a refund for a university payment?")
    assert result["status"] == "clarification"
