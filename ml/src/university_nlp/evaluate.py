"""One-time held-out evaluation of already frozen classifiers; no fitting here."""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np

from university_nlp.data import read_csv, read_partition, sha256, write_json
from university_nlp.predict import classify_question
from university_nlp.preprocessing import configure_nltk, normalize_text


def verify_artifacts(root: Path, folder: Path, metadata: dict) -> None:
    """Stop if code, protocol, folds, inputs, or models differ from training."""
    checks = [(root / path, expected) for path, expected in metadata["source_hashes"].items()]
    checks += [(folder / name, expected) for name, expected in metadata["model_sha256"].items()]
    checks += [
        (root / metadata["config_path"], metadata["config_sha256"]),
        (root / "data/splits/v3/train.csv", metadata["train_sha256"]),
        (root / "data/splits/v3/manifest.csv", metadata["manifest_sha256"]),
        (folder / "validation-folds.json", metadata["folds_sha256"]),
        (folder / "protocol.json", metadata["protocol_sha256"]),
        (root / "configs/challenge-v1.json", metadata["challenge_sha256"]),
    ]
    for path, expected in checks:
        if sha256(path) != expected:
            raise ValueError(f"Frozen training evidence changed: {path}")


def main() -> None:
    """Evaluate fixed objects once and retain every prediction, including errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--run-id", default="nlp-v1")
    args = parser.parse_args()
    root = args.root.resolve()
    folder = root / "artifacts" / args.run_id
    metadata = json.loads((folder / "metadata.json").read_text())
    verify_artifacts(root, folder, metadata)
    output = root / "outputs/metrics" / args.run_id
    if output.exists():
        raise FileExistsError(
            "Evaluation already started/completed. Preserve the original held-out result."
        )
    configure_nltk(root)
    train, train_groups = read_partition(root, "train")
    rows, test_groups = read_partition(root, "test")
    if set(train_groups) & set(test_groups):
        raise ValueError("Holdout group overlap detected.")
    if {r["id"] for r in train} & {r["id"] for r in rows}:
        raise ValueError("Holdout ID overlap detected.")
    if {r["question"].strip().lower() for r in train} & {
        r["question"].strip().lower() for r in rows
    }:
        raise ValueError("Holdout exact-question overlap detected.")
    output.mkdir(parents=True)
    write_json(
        output / "evaluation-start.json",
        {
            "started_utc": datetime.now(UTC).isoformat(),
            "metadata_sha256": sha256(folder / "metadata.json"),
            "test_sha256": sha256(root / "data/splits/v3/test.csv"),
            "no_fitting_or_selection_in_this_command": True,
        },
    )
    os.environ.setdefault("MPLCONFIGDIR", str(root / ".cache/matplotlib"))
    from university_nlp.evidence import latency, plot_confusion, scores

    texts = np.array([row["question"] for row in rows])
    labels = np.array([row["category"] for row in rows])
    metrics, predictions = {}, {}
    models = {}
    for name in ["logistic_regression", "linear_svc", "champion"]:
        model = joblib.load(folder / f"{name}.joblib")
        models[name] = model
        metrics[name], predicted = scores(model, texts, labels, metadata["categories"])
        predictions[name] = predicted.tolist()
        metrics[name]["artifact_bytes"] = (folder / f"{name}.joblib").stat().st_size
        print(
            name,
            "accuracy",
            round(metrics[name]["accuracy"], 4),
            "macro F1",
            round(metrics[name]["classification_report"]["macro avg"]["f1-score"], 4),
            flush=True,
        )
    champion = models["champion"]
    review = {row["id"]: row for row in read_csv(root / "data/review/record_review_v3.csv")}
    saved_predictions, errors = [], []
    for i, row in enumerate(rows):
        result = {
            "id": row["id"],
            "question": row["question"],
            "true_category": row["category"],
            "predictions": {name: pred[i] for name, pred in predictions.items()},
            "source_page": review[row["id"]]["source_page"],
            "answerability_status": review[row["id"]]["answerability_status"],
        }
        saved_predictions.append(result)
        if predictions["champion"][i] != row["category"]:
            errors.append(result)
    write_json(output / "test-predictions.json", saved_predictions)
    write_json(output / "champion-errors.json", errors)
    plot_confusion(
        metrics["champion"]["confusion_matrix"],
        metadata["categories"],
        root / "outputs/figures" / args.run_id / "champion-confusion-matrix.png",
    )
    challenge = json.loads((root / "configs/challenge-v1.json").read_text())
    pairs = []
    for pair in challenge["pairs"]:
        standard = str(champion.predict([pair["standard"]])[0])
        informal = str(champion.predict([pair["informal"]])[0])
        pairs.append(
            pair
            | {
                "standard_prediction": standard,
                "informal_prediction": informal,
                "standard_correct": standard == pair["category"],
                "informal_correct": informal == pair["category"],
            }
        )
    privacy = []
    for pair in challenge["privacy_pairs"]:
        before, after = champion.predict([pair["base"], pair["with_contact"]])
        privacy.append(
            pair
            | {
                "normalized_with_contact": normalize_text(pair["with_contact"]),
                "base_prediction": str(before),
                "contact_prediction": str(after),
                "same_category": bool(before == after),
            }
        )
    audit = {
        "purpose": challenge["purpose"],
        "pairs": pairs,
        "standard_accuracy": float(np.mean([p["standard_correct"] for p in pairs])),
        "informal_accuracy": float(np.mean([p["informal_correct"] for p in pairs])),
        "changed_predictions": sum(
            p["standard_prediction"] != p["informal_prediction"] for p in pairs
        ),
        "out_of_scope": [
            {"question": text, "result": classify_question(champion, text)}
            for text in challenge["out_of_scope"]
        ],
        "privacy": privacy,
        "limitation": "Closed-set classification has no validated rejection threshold. These illustrative prompts do not establish population fairness, multilingual competence, or answer correctness.",
    }
    write_json(output / "ethics-diagnostics.json", audit)
    metrics["champion"]["latency"] = latency(champion, texts.tolist())
    protocol = json.loads((folder / "protocol.json").read_text())
    write_json(
        output / "metrics.json",
        {
            "completed_utc": datetime.now(UTC).isoformat(),
            "test_rows": len(rows),
            "champion_family": metadata["champion_family"],
            "champion_calibrated": metadata["champion_calibrated"],
            "models": metrics,
            "champion_errors": len(errors),
            "macro_f1_target_met": metrics["champion"]["classification_report"]["macro avg"][
                "f1-score"
            ]
            >= protocol["classification_target_macro_f1"],
            "local_latency_target_met": metrics["champion"]["latency"]["p95_ms"]
            < protocol["warm_local_latency_target_p95_ms"],
            "no_answer_quality_claim": True,
        },
    )
    print("Evaluation complete; errors:", len(errors), "results:", output, flush=True)


if __name__ == "__main__":
    main()
