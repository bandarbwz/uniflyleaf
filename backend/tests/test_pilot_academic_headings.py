"""Extra proposals from complete reviewed programme headings (only synthetic text)."""
from university_api.pilot_academic import academic_candidates

TEXT = """Heads of Programme
1. Bachelor of Applied Robotics (BAR)
Unit contact listed privately
2 Bachelor of Computer Science (Systems) / Bachelor of Automation Engineering (BAE)
Do not extract random cells with Bachelor of Applied Physics embedded.
Bachelor of Computer Science (AI)
Bachelor of Engineering 987654321
Bachelor of Workshop Operators contact@example.invalid
Faculty of Synthetic Engineering (FSE)
"""


def sample(text=TEXT, kind="image", status="published", method="administrator_verified"):
    return {"pages":[{"page":1,"text":text,"method": method}],"body":"","kind":kind,
            "status":status,"extraction":"extracted"}


def test_never_invents_aliases_and_uses_single_printed_faculty_only():
    candidates = academic_candidates(sample())
    assert {c["name"] for c in candidates} == {
        "Faculty of Synthetic Engineering","Bachelor of Applied Robotics","Bachelor of Computer Science (Systems)",
        "Bachelor of Automation Engineering","Bachelor of Computer Science (AI)",
    }
    assert all(c["page"]==1 for c in candidates)
    assert all(c["proposed_parent"]=="Faculty of Synthetic Engineering" for c in candidates if c["kind"]=="programme")
    assert any("(BAR)" in c["supporting_text"] for c in candidates)
    assert not any("contact@example.invalid" in c["supporting_text"] or "987654321" in c["supporting_text"]
                   for c in candidates)
    ambiguous = academic_candidates(sample(TEXT + "Faculty of Applied Sciences\n"))
    assert all(c["proposed_parent"] is None for c in ambiguous if c["kind"]=="programme")


def test_no_formal_programme_suggestion_before_authorized_review_and_publication():
    for invalid in [
        sample(method="unverified_ocr"),sample(status="draft"),sample(status="withdrawn"),
        sample(kind="pdf"),{**sample(),"extraction":"ocr_pending"},
    ]:
        assert not any(c["kind"]=="programme" for c in academic_candidates(invalid))



def test_ingested_handbook_dotted_form_and_policy_prose_are_not_academic_entries():
    sample = {"pages":[
        {"page":18,"text":"Program: Students will be awarded a degree subject to the following criteria: i."},
        {"page":59,"text":"Programme: ………………………………… (University may change the conditions)."},
        {"page":2,"text":"Faculty: Engineering. Programme: Applied Robotics. Intake: March 2030."},
    ]}
    result = academic_candidates(sample)
    assert {(entry["page"],entry["name"]) for entry in result} == {
        (2,"Engineering"),(2,"Applied Robotics"),(2,"March 2030"),
    }



def test_documented_acronym_can_include_a_preposition_initial():
    rows = academic_candidates(sample("Faculty of Information Technology (FOIT)\nBachelor of Information Technology (BIT)"))
    assert rows[0]["name"] == "Faculty of Information Technology"
    assert rows[1]["name"] == "Bachelor of Information Technology"
    assert rows[1]["proposed_parent"] == rows[0]["name"]
    assert "(FOIT)" in rows[0]["supporting_text"]
