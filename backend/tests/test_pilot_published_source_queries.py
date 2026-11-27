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
