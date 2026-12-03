"""Source scoping and complete policy evidence for natural question variants."""

from types import SimpleNamespace
import pytest

from university_api.pilot_question_intent import published_intent, review_aspects, source_question
from university_api.tenant_corpus import Chunk, LANGUAGES, select_evidence

TITLE = "Example University International Student Handbook"
EXAM = (
    "Students who arrive during the first thirty minutes may take the examination.",
    "However, no additional time will be given to these students.",
    "Students who arrive after thirty minutes cannot take the examination.",
)


def chunk(key, text, *, title=TITLE, page=20, position=0):
    return Chunk("campus", title, 1, key, page, title, "managed:" + title, key, "deadline",
                 (text,) * len(LANGUAGES), "managed_pdf", False, position)


def select(question, rows):
    chosen = {row.id: row for row in rows}

    def rank(*args, **kwargs):
        excluded = kwargs.get("exclude_candidates", ())
        return [{"id": key} for key in chosen if key not in excluded]

    return select_evidence("campus", [{"effective_at": "known"}], {}, question, "", set(),
                           owner_publications_only=True, prepared=(chosen, SimpleNamespace(rank=rank)))


@pytest.mark.parametrize("question", [
    "What does the International Student Handbook say about arriving late to an exam? "
    "Will I get extra time to finish? Please cite the handbook page.",
    "According to the International Student Handbook, can I arrive late to the exam? Do I get more time?",
])
def test_natural_exam_variants_scope_the_source_and_keep_the_complete_rule(question):
    rows = [
        chunk("wrong-audience", EXAM[0], title="Example University Local Student Handbook"),
        chunk("loose", "The examination appeal application has a processing time.", page=37, position=11),
        chunk("entry", EXAM[0], position=41), chunk("time", EXAM[1], position=42),
        chunk("denial", EXAM[2], position=43),
        chunk("unrelated", "Students may request assessment appeals within seven days.", position=44),
    ]
    selected = select(question, rows)
    assert {c.id for c in selected} == {"entry", "time", "denial"}
    desc = published_intent(question, [c.wording("en") for c in selected], published_titles=[TITLE])
    assert desc and "International Student Handbook" not in desc
    assert "What is the exam entry cutoff and what happens after it?" in review_aspects(desc).values()
    assert "Is additional time available in this situation?" in review_aspects(desc).values()


def test_source_selector_is_general_and_never_substitutes_an_unauthorized_document():
    title = "Example University Student Finance Guide"
    req = "According to the Student Finance Guide, how do I request a tuition refund? Please cite the page."
    assert source_question(req, [title]) == ("how do I request a tuition refund", title.lower())
    assert source_question(req, [TITLE]) == ("", None)
    assert source_question("What does the handbook say about library hours? Please cite the handbook page.", [TITLE]) == (
        "library hours", None)


def test_policy_request_framing_does_not_require_the_literal_word_rules_in_the_source():
    question = ("According to the International Student Handbook, what are the rules for "
                "arriving late to the examination?")
    desc = published_intent(question, EXAM, published_titles=[TITLE])
    assert review_aspects(desc) == {"a1": "What is the exam entry cutoff and what happens after it?"}


def test_registration_deadline_uses_published_window_not_processing_time():
    from university_api.pilot_procedure import procedure_request
    from university_api.pilot_disclosure_privacy import bound_passages_clear

    window = chunk("dated-window", "Adding and Dropping Subject Students may add or drop subjects "
                   "within the second (2) weeks of the semester.", page=7, position=80)
    process = chunk("processing", "Students may submit the add or drop form through the portal. "
                    "The academic staff will process each form within five working days.", page=9, position=83)
    q = ("How long after the semester starts can I add or drop a subject? "
         "Please cite the page in the International Student Handbook.")
    assert procedure_request(source_question(q, [TITLE])[0]) is None
    assert procedure_request("How long does the office take to process an add or drop request?")
    assert select(q, [process, window]) == (window,)
    view = published_intent(q, [window.wording("en")], published_titles=[TITLE])
    assert "Term start." in view and "Processing time." not in view
    assert any("registration window" in v for v in review_aspects(view).values())
    assert bound_passages_clear((window,), "en")
    named = chunk("named", "Maria Smith Dropping Subject Students may add or drop subjects "
                  "within the second (2) weeks of the semester.", page=7, position=81)
    assert not bound_passages_clear((named,), "en")


def test_suffix_source_filter_is_generic_and_authorization_preserving():
    title = "Example University Library Guide"
    q = "When does the library open? Please cite the page in the Library Guide."
    assert source_question(q, [title]) == ("When does the library open", title.lower())
    assert source_question(q, [TITLE]) == ("", None)
    direct = "How many classes do I have to attend at minimum? Please cite the International Student Handbook."
    assert source_question(direct, [TITLE]) == ("How many classes do I have to attend at minimum", TITLE.lower())
    assert source_question(direct, ["University Local Student Handbook"]) == ("", None)
    view = published_intent(direct, ["Students are expected to attend a minimum of 85% of all classes."],
                            published_titles=[TITLE])
    assert view and "Minimum." in view and "International Student Handbook" not in view


@pytest.mark.parametrize("suffix", (
    "Please cite the exact page in the {title}.",
    "Show me the original PDF page from the {title}.",
    "Please provide a relevant page reference from the {title}.",
    "Please cite the corresponding section of the {title}.",
))
def test_citation_format_never_becomes_part_of_source_identity(suffix):
    gen = suffix.format(title="International Student Handbook")
    assert source_question("What are the course requirements? " + gen, [TITLE]) == (
        "What are the course requirements", TITLE.lower())
    blocked = suffix.format(title="Local Student Handbook")
    assert source_question("What are the course requirements? " + blocked, [TITLE]) == ("", None)
    named = "According to the Student Finance Guide, what are the course requirements? " + gen
    assert source_question(named, [TITLE, "Student Finance Guide"]) == ("", None)


def test_percentage_is_an_objective_without_copying_tenant_or_student_wording():
    campus = "Example University"
    q = ("What percentage of my classes do I need to attend as an international student at Example University? "
         "Please cite the exact page in the International Student Handbook.")
    text = "Students are expected to attend a minimum of 77% of all classes."
    intent = published_intent(q, [text], published_titles=[TITLE], institution=campus)
    assert "Percentage." in intent and "International student scope." in intent
    assert campus not in intent and "77" not in intent
    assert any("percentage" in goal for goal in review_aspects(intent).values())
    assert published_intent(q.replace(campus, "Another University"), [text],
                            published_titles=[TITLE], institution=campus) is None
    assert published_intent(q.replace(campus, campus + " my private email is person@example.invalid"), [text],
                            published_titles=[TITLE], institution=campus) is None
    e = chunk("threshold", text, page=16, position=5)
    unrelated = chunk("visa", "Visa students must achieve a minimum of 92% attendance.", page=13, position=3)
    assert select(q, [unrelated, e]) == (e,)


def test_percentage_semantics_are_not_limited_to_attendance():
    text = "The scholarship covers 40% of tuition fees."
    intent = published_intent("What percentage of tuition fees does the scholarship cover? "
                              "Please cite the exact page.", [text])
    assert intent and "Percentage." in intent
    assert any("percentage" in goal for goal in review_aspects(intent).values())
