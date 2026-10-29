"""Test leakage boundaries, grouped validation, and serialization on toy data."""

import joblib
import numpy as np
import pytest
from sklearn.base import clone
from university_nlp.data import grouped_folds, validate_folds
from university_nlp.modeling import make_pipeline
from university_nlp.predict import classify_question


def test_group_allocator_handles_groups_shared_across_labels():
    labels = np.array(["a", "a", "b", "b", "a", "b", "a", "b"])
    groups = np.array(["shared", "g1", "shared", "g2", "g3", "g4", "g3", "g4"])
    folds, evidence = grouped_folds(labels, groups)
    validate_folds(labels, groups, folds)
    assert evidence["uses_question_text_or_model_scores"] is False
    assert sorted(np.concatenate([valid for _, valid in folds])) == list(range(8))


def test_impossible_groups_fail_instead_of_rowwise_fallback():
    with pytest.raises(ValueError, match="infeasible"):
        grouped_folds(np.array(["a", "a", "b", "b"]), np.array(["one", "one", "two", "three"]))


@pytest.mark.parametrize("name", ["logistic_regression", "linear_svc"])
def test_vocabulary_is_fit_only_on_training_and_model_reloads(name, tmp_path):
    model = make_pipeline(name)
    train = [
        "tuition payment invoice",
        "pay fees tuition",
        "hostel room bed",
        "hostel housing room",
    ]
    labels = ["fees", "fees", "hostel", "hostel"]
    model.fit(train, labels)
    vocabulary = dict(model["tfidf"].vocabulary_)
    model.predict(["quasarholdoutword hostel"])
    assert model["tfidf"].vocabulary_ == vocabulary
    assert "quasarholdoutword" not in vocabulary
    assert not hasattr(clone(model)["tfidf"], "vocabulary_")
    path = tmp_path / "toy.joblib"
    joblib.dump(model, path)
    assert np.array_equal(model.predict(train), joblib.load(path).predict(train))


def test_classifier_does_not_invent_an_answer_or_accept_empty_input():
    model = make_pipeline("logistic_regression").fit(
        ["fees payment", "pay tuition", "hostel room", "hostel bed"],
        ["fees", "fees", "hostel", "hostel"],
    )
    result = classify_question(model, "What are the hostel rules?")
    assert result["answer"] is None and result["sources"] == []
    assert result["status"] == "classification_only"
    assert sum(result["probabilities"].values()) == pytest.approx(1)
    with pytest.raises(ValueError):
        classify_question(model, "  ")
    with pytest.raises(ValueError):
        classify_question(model, "x" * 4001)


def test_calibration_fits_vocabulary_inside_each_fold(monkeypatch):
    """The final all-row refit must occur only after isolated calibration predictions."""
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.feature_extraction.text import TfidfVectorizer

    texts = np.array(
        [
            "fees alpha",
            "hostel alpha",
            "fees beta",
            "hostel beta",
            "fees gamma",
            "hostel gamma",
            "fees delta",
            "hostel delta",
        ]
    )
    labels = np.array(["fees", "hostel"] * 4)
    groups = np.array(["g1", "g1", "g2", "g2", "g3", "g3", "g4", "g4"])
    folds, _ = grouped_folds(labels, groups)
    calls = []
    original = TfidfVectorizer.fit_transform

    def tracked_fit(vectorizer, documents, y=None):
        documents = list(documents)
        calls.append(set(documents))
        return original(vectorizer, documents, y)

    monkeypatch.setattr(TfidfVectorizer, "fit_transform", tracked_fit)
    model = CalibratedClassifierCV(
        make_pipeline("linear_svc"), cv=folds, ensemble=False, method="sigmoid", n_jobs=1
    )
    model.fit(texts, labels)
    assert calls[:-1] == [set(texts[train]) for train, _ in folds]
    assert calls[-1] == set(texts)
    assert np.allclose(model.predict_proba(texts).sum(axis=1), 1)


def test_validation_rejects_group_leakage():
    labels = np.array(["a", "b", "a", "b"])
    groups = np.array(["shared", "g2", "shared", "g3"])
    folds = [(np.array([0, 1]), np.array([2, 3])), (np.array([2, 3]), np.array([0, 1]))]
    with pytest.raises(ValueError, match="Group leakage"):
        validate_folds(labels, groups, folds)
