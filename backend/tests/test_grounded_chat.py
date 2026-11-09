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
    assert schema["schema"]["properties"]["selections"]["items"] == {"type": "string"}
    for question in ("When should I renew my visa?", "Where do I submit it?"):
        answer = chat.ask(question)
        assert answer["status"] == "answer"
        assert answer["sources"][0]["pdf_page"] == 18
    assert client.contexts[-1][0]["content"] == "When should I renew my visa?"
