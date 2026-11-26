"""A generic university role does not allow disclosure of a similarly named person."""

import pytest

from university_api import pilot_disclosure_privacy as privacy


@pytest.mark.parametrize("text", [
    "Students must receive approval from the Dean.",
    "The application must be approved by the Dean.",
    "Students must have permission from the Dean.",
])
def test_determiner_and_complete_approval_grammar_are_an_anonymous_role(text):
    assert privacy.passages_clear([text])
    assert privacy.candidate_clear(text)


@pytest.mark.parametrize("text", [
    "Students must receive approval from Dean.",
    "The university requires permission from Dean.",
    "Students must receive approval from the Dean Smith.",
    "Students must receive approval from the Dean. Smith.",
    "Dean must submit the student application.",
    "Students must receive approval from the Dean at dean@example.invalid.",
    "Students must receive approval from the Dean. Student ID: FA1004998.",
])
def test_no_unqualified_names_named_role_or_other_private_content(text):
    assert not privacy.passages_clear([text])
    assert not privacy.candidate_clear(text)


def test_role_recognition_does_not_disable_independent_policy_shape_gate():
    text = "The university requires permission from the Dean."
    assert privacy._ANONYMOUS_APPROVAL_ROLE.search(text)
    # The privacy classifier also requires a supported action construction.
    assert not privacy.passages_clear([text])
