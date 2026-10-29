"""Regression checks for meaning-preserving cleaning, not copies of implementation."""

import pytest
from university_nlp.preprocessing import lemma_tokens, normalize_text, word_tokens


def test_negation_and_thresholds_survive():
    tokens = word_tokens("I can't graduate with CGPA 2.00; attendance ≥ 85%, grade B+.")
    assert "not" in tokens
    assert all(value in tokens for value in ["2.00", ">=", "85%", "b+"])
    assert word_tokens("I am not guilty") != word_tokens("I am guilty")
    assert word_tokens("grade A- and B+") == ["grade", "a-", "and", "b+"]


def test_markup_noise_unicode_and_abbreviations():
    tokens = word_tokens(" <p>Ｐｌｓ   help</p> https://example.org/x?y=z ＢＩＴ４４５３ ")
    assert tokens == ["please", "help", "bit4453"]
    assert "not" in word_tokens("I won’t attend")


def test_privacy_masks_addresses_without_erasing_policy_numbers():
    cleaned = normalize_text("Email student@example.org or 012-3456789. Need CGPA 2.00 and 85%.")
    assert "student@example.org" not in cleaned and "012-3456789" not in cleaned
    assert "emailcontact" in cleaned and "phonecontact" in cleaned
    assert "2.00" in cleaned and "85%" in cleaned


def test_lemmatization_preserves_distinguishing_terms():
    tokens = lemma_tokens("Students are studying but do not have BIT4453 or B+.")
    assert "student" in tokens and "study" in tokens
    assert {"not", "bit4453", "b+"} <= set(tokens)


def test_empty_and_invalid_inputs():
    assert word_tokens(" \n ") == []
    assert lemma_tokens("!!!") == []
    with pytest.raises(TypeError):
        normalize_text(None)
