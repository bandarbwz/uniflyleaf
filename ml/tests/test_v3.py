"""Semantic safeguards, lexical fold isolation and saved-result integrity."""

import json
import os
from pathlib import Path

import numpy as np
import pytest
from sklearn.base import clone
from university_nlp.data import read_partition, sha256
from university_nlp.modeling_v3 import FrozenMiniLM, build_v3, semantic_text, validate_lengths
from university_nlp.predict_v3 import classify_v3, verify_v3
from university_nlp.train_v3 import all_candidates

ROOT = Path(os.environ.get("NLP_PROJECT_ROOT", Path(__file__).resolve().parents[2]))


def test_semantic_preprocessing_preserves_meaning_and_masks_contacts():
    text = semantic_text("<p>I can't renew my student pass!</p> CGPA >= 2.00, B+; x@example.com")
    assert "can not renew my student pass" in text
    assert "2.00" in text and "b+" in text and ">=" in text
    assert "emailcontact" in text and "example.com" not in text


@pytest.mark.parametrize("value", ["", "   ", "!!!", None, 42, "x" * 4001])
def test_semantic_input_rejected(value):
    with pytest.raises(ValueError):
        semantic_text(value)


def test_wordpiece_limit_rejects_before_encoding():
    class Tokenizer:
        max_seq_length = 256

        def tokenizer(self, texts, **kwargs):
            assert kwargs == {"truncation": False, "padding": False}
            return {"input_ids": [[1] * len(text.split()) for text in texts]}

    assert validate_lengths(Tokenizer(), ("word " * 256,)) == [256]
    with pytest.raises(ValueError, match="wordpiece"):
        validate_lengths(Tokenizer(), ("word " * 257,))


def test_hybrid_vocabulary_is_fitted_only_on_training(monkeypatch):
    # Substitute a deterministic frozen encoder so this test needs no model download.
    monkeypatch.setattr(FrozenMiniLM, "transform", lambda self, X: np.ones((len(X), 384)))
    candidate = {"model": "linear_svc", "C": 1, "class_weight": None, "lexical_weight": 1}
    model = clone(build_v3(candidate, "fake-digest"))
    model.fit(
        ["pay tuition", "semester fee", "hostel bed", "room booking"],
        ["fees", "fees", "hostel", "hostel"],
    )
    union = model["features"]["union"]
    lexical = dict(union.transformer_list)["lexical"]
    words = dict(lexical["union"].transformer_list)["words"]
    before = dict(words.vocabulary_)
    model.predict(["uniquelyunseenword accommodation"])
    assert "uniquelyunseenword" not in words.vocabulary_
    assert words.vocabulary_ == before


def test_svm_margin_not_reported_as_probability_or_answer():
    class FakeSVM:
        def predict(self, X):
            return ["Visa / Student Pass"]

    result = classify_v3(FakeSVM(), {}, "How do I renew my student pass?")
    assert result["classification_probability"] is None
    assert result["answer"] is None and result["sources"] == []


def test_frozen_candidate_budget_and_order():
    config = json.loads((ROOT / "configs/experiment-v3.json").read_text())
    candidates = all_candidates(config)
    assert len(candidates) == 96
    assert [r["candidate_id"] for r in candidates] == list(range(96))
    assert (
        len(
            {
                json.dumps({k: v for k, v in r.items() if k != "candidate_id"}, sort_keys=True)
                for r in candidates
            }
        )
        == 96
    )


def test_completed_v3_preserves_inputs_and_metrics():
    folder = ROOT / "artifacts/nlp-v3"
    if not (folder / "metadata.json").exists():
        pytest.skip("V3 training has not completed.")
    metadata = json.loads((folder / "metadata.json").read_text())
    verify_v3(ROOT, folder, metadata)
    assert sha256(folder / "validation-folds.json") == sha256(
        ROOT / "artifacts/nlp-v1/validation-folds.json"
    )
    output = ROOT / "outputs/metrics/nlp-v3"
    if not (output / "exploratory-metrics.json").exists():
        pytest.skip("V3 exploratory comparison has not completed.")
    metrics = json.loads((output / "exploratory-metrics.json").read_text())
    predictions = json.loads((output / "legacy-predictions.json").read_text())
    rows, _ = read_partition(ROOT, "test")
    assert [(r["id"], r["category"]) for r in rows] == [
        (r["id"], r["true_category"]) for r in predictions
    ]
    for name, result in metrics["models"].items():
        correct = sum(r["predictions"][name] == r["true_category"] for r in predictions)
        assert result["accuracy"] == correct / 214
        matrix = np.array(result["confusion_matrix"])
        assert matrix.sum() == 214 and matrix.trace() == correct
    assert metrics["independently_confirmed_over_90_percent"] is False
