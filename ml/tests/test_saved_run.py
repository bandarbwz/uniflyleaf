"""Independently audit saved evidence; never retrain or retune from test results."""

import json
import os
from pathlib import Path

import numpy as np
import pytest
from university_nlp.data import read_csv, sha256, validate_folds
from university_nlp.evaluate import verify_artifacts


@pytest.fixture
def project_root():
    """Allow clones without ignored model binaries to run all other tests."""
    return Path(os.environ.get("NLP_PROJECT_ROOT", Path(__file__).resolve().parents[2]))


def test_original_reference_bytes_unchanged(project_root):
    expected = {
        "student_inquiries_dataset.csv": "764f851c9e76bdedbd0f056f7c19637e8074c41820fcd2123afed2ed3c9baaef",
        "GROUP ASSIGNMENT - NLP.docx": "8f6d0882af29895043623e97c62a2a5025d05bc9790f2fd598ba51337f342bf9",
        "131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf": "ef932fdd8cc0e9a014e3b6a5b8e1de25c7b24c940b253d760a8bb513cf0c9cd8",
        "FOIT_HOP_contacts.png": "901d51c2157954b7f7ba3287408f811e6c1ec05fe0b5687796276f2bcfd74e2e",
        "FOIT_add_drop_subject_request.png": "bc2e4ca7772c071f23a218a81e88a20065c2f29b980b0d34abffe524fae61983",
    }
    for filename, digest in expected.items():
        assert sha256(project_root / "references" / filename) == digest


def test_saved_artifacts_match_training_code_and_inputs(project_root):
    folder = project_root / "artifacts/nlp-v1"
    if not (folder / "champion.joblib").exists():
        pytest.skip("Local ignored model binaries are not present in this checkout.")
    metadata = json.loads((folder / "metadata.json").read_text())
    verify_artifacts(project_root, folder, metadata)


def test_saved_folds_cover_training_only_without_family_leakage(project_root):
    path = project_root / "artifacts/nlp-v1/validation-folds.json"
    if not path.exists():
        pytest.skip("Training has not run in this checkout.")
    saved = json.loads(path.read_text())["rows"]
    train = read_csv(project_root / "data/splits/v3/train.csv")
    test = read_csv(project_root / "data/splits/v3/test.csv")
    review = {row["id"]: row for row in read_csv(project_root / "data/review/record_review_v3.csv")}
    assert [row["id"] for row in saved] == [row["id"] for row in train]
    assert not {row["id"] for row in train} & {row["id"] for row in test}
    groups = np.array([review[row["id"]]["split_group"] for row in train])
    assert groups.tolist() == [row["group"] for row in saved]
    side = np.array([row["validation_fold"] for row in saved])
    folds = [(np.flatnonzero(side != fold), np.flatnonzero(side == fold)) for fold in [0, 1]]
    validate_folds([row["category"] for row in train], groups, folds)
    assert not set(groups) & {review[row["id"]]["split_group"] for row in test}
    assert not {review[row["id"]]["family_id"] for row in train} & {
        review[row["id"]]["family_id"] for row in test
    }
    assert len(train) == 843 and len(test) == 214


def test_saved_metrics_reconcile_with_every_prediction(project_root):
    folder = project_root / "outputs/metrics/nlp-v1"
    if not (folder / "metrics.json").exists():
        pytest.skip("Held-out evaluation has not run in this checkout.")
    metrics = json.loads((folder / "metrics.json").read_text())
    predictions = json.loads((folder / "test-predictions.json").read_text())
    test = read_csv(project_root / "data/splits/v3/test.csv")
    assert len(predictions) == len(test) == 214
    assert [(r["id"], r["question"], r["true_category"]) for r in predictions] == [
        (r["id"], r["question"], r["category"]) for r in test
    ]
    for name, result in metrics["models"].items():
        categories = result["category_order"]
        # Reconstruct the matrix directly, independent of Scikit-learn metrics.
        matrix = np.zeros((len(categories), len(categories)), dtype=int)
        for row in predictions:
            matrix[
                categories.index(row["true_category"]), categories.index(row["predictions"][name])
            ] += 1
        assert matrix.tolist() == result["confusion_matrix"]
        assert np.trace(matrix) / matrix.sum() == pytest.approx(result["accuracy"])
        precision = np.divide(
            matrix.diagonal(),
            matrix.sum(axis=0),
            out=np.zeros(len(categories)),
            where=matrix.sum(axis=0) != 0,
        )
        recall = matrix.diagonal() / matrix.sum(axis=1)
        f1 = np.divide(
            2 * precision * recall,
            precision + recall,
            out=np.zeros(len(categories)),
            where=precision + recall != 0,
        )
        for average, weights in [
            ("macro avg", np.ones(len(categories))),
            ("weighted avg", matrix.sum(axis=1)),
        ]:
            for field, values in [("precision", precision), ("recall", recall), ("f1-score", f1)]:
                assert np.average(values, weights=weights) == pytest.approx(
                    result["classification_report"][average][field]
                )
    errors = json.loads((folder / "champion-errors.json").read_text())
    assert {row["id"] for row in errors} == {
        row["id"] for row in predictions if row["true_category"] != row["predictions"]["champion"]
    }
    assert len(errors) == metrics["champion_errors"] == 48
