"""Local interpretation of published roles and image excerpts."""

from dataclasses import replace

from university_api.pilot_local_publication import (
    directory_ocr_suggestion, directory_request, image_excerpt, resolve_directory,
)
from test_pilot_conversational_knowledge import chunk


TITLE = "Faculty Heads of Programme"
CONTACT = ("Head of Programme: Aiman Mercer | Programme: Bachelor of Software Engineering (BSE) "
           "| Email: aiman.mercer@campus.example | Phone: 012-5550149")


def test_directory_context_can_carry_one_field_and_switch_to_phone():
    first = "I want the email of my HOP"
    second = "My HOP is Mercer"
    one = {"question": first, "status": "missing_evidence"}
    two = {"question": second, "status": "answered"}
    entry = chunk("record", CONTACT, title=TITLE, kind="managed_image", restricted=True)
    assert directory_request(second, [one]) == ("email", "mercer")
    assert resolve_directory((entry,), directory_request(second, [one])) == entry
    assert directory_request("And the phone?", [two, one]) == ("phone", "mercer")
    assert resolve_directory((entry,), directory_request("What is my HOP’s email for BSE?")) == entry
    assert not directory_request(second)
    assert not directory_request("Show all HOP emails")
    assert not directory_request("Where do I submit a form by email to Admissions?")
    assert not resolve_directory((replace(entry, title="Personal notes"),), ("email", "mercer"))
    duplicate = chunk("second", CONTACT.replace("Aiman", "Alex").replace("aiman", "alex").replace("012-5550149", "-"),
                      title=TITLE, kind="managed_image", restricted=True)
    assert not resolve_directory((entry, duplicate), ("phone", "mercer"))
    assert resolve_directory((entry, duplicate), ("email", "Aiman Mercer")) == entry


def test_ocr_structures_only_aligned_rows_and_leaves_unrelated_notice_text():
    text = ("Contact your Head of Programme.\nBachelor of Software Engineering (BSE) /\n"
            "Bachelor of Computer Science (Software Engineering)\nAiman Mercer\n"
            "aiman.mercer@campus.example\n012-5550149\nEnd of notice.")
    proposed = directory_ocr_suggestion(TITLE, text)
    assert "Head of Programme: Aiman Mercer | Programme:" in proposed
    assert "Engineering) | Email: aiman.mercer@campus.example | Phone: 012-5550149" in proposed
    assert "End of notice." in proposed
    assert directory_ocr_suggestion("Faculty events", text) == text
    broken = text.replace("Aiman Mercer", "Extra section 407")
    assert directory_ocr_suggestion(TITLE, broken) == broken


def test_only_relevant_safe_image_excerpts_can_back_up_an_answer():
    query = "What is the processing time for photography workshop submissions?"
    text = "Photography workshop submissions will be processed within 3 working days."
    entry = chunk("notice", text, title="Photography Workshop Notice", kind="managed_image")
    assert image_excerpt(query, [entry]) == entry
    assert not image_excerpt(query, [replace(entry, kind="managed_pdf")])
    assert not image_excerpt(query, [replace(entry, external_restricted=True)])
    assert not image_excerpt(query, [chunk("unrelated", "The football pitch closes at 8 every evening.",
                                            title="Athletics", kind="managed_image")])
    assert not image_excerpt(query + " And where do I submit them?", [entry])
    exception = chunk("exception", "However, late photography submissions are not processed.",
                      title=entry.title, kind="managed_image")
    assert not image_excerpt(query, [entry, exception])
