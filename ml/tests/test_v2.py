"""Review v2 normalization and feature pipelines before real-data model fitting."""

import json
import os
from pathlib import Path

import joblib
import numpy as np
import pytest
from sklearn.base import clone
from university_nlp.modeling_v2 import make_pipeline_v2, representation_specs
from university_nlp.predict_v2 import classify_v2, verify_v2
from university_nlp.preprocessing_v2 import safe_lemma_tokens, surface_text
from university_nlp.train_v2 import candidate_key


def test_safe_lemmas_fix_pass_without_erasing_policy_clues():
    tokens = safe_lemma_tokens("Students need a student pass, not CGPA < 2.00, grade A- or B+.")
    assert "pass" in tokens and "pas" not in tokens
    assert {"student", "not", "cgpa", "<", "2.00", "a-", "b+"} <= set(tokens)
    assert "study" in safe_lemma_tokens("Students are studying.")


def test_character_input_masks_private_contacts_and_keeps_negation():
    text = surface_text("I can't attend. Call 012-3456789 or student@example.org")
    assert "not" in text and "phonecontact" in text and "emailcontact" in text
    assert "012" not in text and "example.org" not in text


@pytest.mark.parametrize("spec", representation_specs())
def test_all_feature_choices_fit_locally_clone_and_serialize(spec, tmp_path):
    texts = [
        "tuition payment invoice",
        "pay tuition fees",
        "hostel room bed",
        "hostel housing room",
    ]
    labels = ["fees", "fees", "hostel", "hostel"]
    model = make_pipeline_v2("logistic_regression", spec, 1.0, "balanced")
    model.fit(texts, labels)
    before = model["features"].transform(texts).toarray()
    model.predict(["quasarholdoutword university"])
    assert np.array_equal(before, model["features"].transform(texts).toarray())
    # Fitted feature matrices must have unit length, including combined word/char branches.
    assert np.allclose(np.linalg.norm(before, axis=1), 1)
    clone(model)
    path = tmp_path / "model.joblib"
    joblib.dump(model, path)
    assert np.array_equal(model.predict(texts), joblib.load(path).predict(texts))


def test_hybrid_vocabulary_never_learns_from_validation_text():
    spec = next(s for s in representation_specs() if s["kind"] == "hybrid")
    model = make_pipeline_v2("linear_svc", spec, 1.0, None)
    model.fit(["tuition fees", "pay fees", "hostel room", "hostel bed"], ["f", "f", "h", "h"])
    words, characters = [item[1] for item in model["features"]["union"].transformer_list]
    word_vocabulary, char_vocabulary = dict(words.vocabulary_), dict(characters.vocabulary_)
    model.predict(["zzqzz unseenvalidation"])
    assert words.vocabulary_ == word_vocabulary and characters.vocabulary_ == char_vocabulary
    assert "zzqzz" not in word_vocabulary and "zzq" not in char_vocabulary


def test_selection_uses_cv_macro_f1_before_accuracy():
    base = {
        "macro_f1_mean": 0.8,
        "accuracy_mean": 0.9,
        "macro_f1_std": 0.1,
        "C": 1,
        "candidate_id": 0,
    }
    better = base | {"macro_f1_mean": 0.81, "accuracy_mean": 0.85, "candidate_id": 1}
    assert min([base, better], key=candidate_key) == better


def test_v2_prediction_stays_classification_only():
    spec = representation_specs()[0]
    model = make_pipeline_v2("logistic_regression", spec, 1, None).fit(
        ["tuition fees", "pay fees", "hostel room", "hostel bed"], ["f", "f", "h", "h"]
    )
    metadata = {"run_id": "toy-v2", "selected_candidate": {"representation": spec}}
    result = classify_v2(model, metadata, "How do I renew a student pass?")
    assert result["answer"] is None and result["status"] == "classification_only"
    assert "pass" in result["processed_text"] and sum(
        result["probabilities"].values()
    ) == pytest.approx(1)
    with pytest.raises(ValueError):
        classify_v2(model, metadata, "")


def test_frozen_v2_and_v1_evidence_when_available():
    root = Path(os.environ.get("NLP_PROJECT_ROOT", Path(__file__).resolve().parents[2]))
    folder = root / "artifacts/nlp-v2"
    if not (folder / "metadata.json").exists():
        pytest.skip("V2 has not completed training in this checkout.")
    verify_v2(root, folder, json.loads((folder / "metadata.json").read_text()))
