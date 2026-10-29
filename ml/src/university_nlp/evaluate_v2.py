"""Exploratory comparison on the previously observed holdout, never a new test claim."""

import argparse
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np

from university_nlp.data import read_partition, sha256, write_json
from university_nlp.predict_v2 import classify_v2, verify_v2
from university_nlp.preprocessing import configure_nltk
from university_nlp.preprocessing_v2 import _safe_lemmas


def main() -> None:
    """Compare frozen artifacts once; this module contains no fitting or selection."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.root.resolve()
    folder = root / "artifacts/nlp-v2"
    metadata = json.loads((folder / "metadata.json").read_text())
    verify_v2(root, folder, metadata)
    output = root / "outputs/metrics/nlp-v2"
    if output.exists():
        raise FileExistsError(
            "Preserve the first exploratory comparison; no repeated score chasing."
        )
    configure_nltk(root)
    rows, _ = read_partition(root, "test")
    output.mkdir(parents=True)
    write_json(
        output / "comparison-start.json",
        {
            "started_utc": datetime.now(UTC).isoformat(),
            "metadata_sha256": sha256(folder / "metadata.json"),
            "evaluation_role": "previously_observed_holdout_exploratory_only",
        },
    )
    os.environ.setdefault("MPLCONFIGDIR", str(root / ".cache/matplotlib"))
    from university_nlp.evidence import scores

    texts = np.array([row["question"] for row in rows])
    labels = np.array([row["category"] for row in rows])
    metrics, predictions, models = {}, {}, {}
    for name in ["logistic_regression", "linear_svc", "champion"]:
        model = joblib.load(folder / f"{name}.joblib")
        models[name] = model
        metrics[name], prediction = scores(model, texts, labels, metadata["categories"])
        predictions[name] = prediction.tolist()
        metrics[name]["artifact_bytes"] = (folder / f"{name}.joblib").stat().st_size
        print(
            name,
            "EXPLORATORY accuracy",
            round(metrics[name]["accuracy"], 4),
            "macro F1",
            round(metrics[name]["classification_report"]["macro avg"]["f1-score"], 4),
            flush=True,
        )
    saved = [
        {
            "id": row["id"],
            "question": row["question"],
            "true_category": row["category"],
            "predictions": {name: prediction[i] for name, prediction in predictions.items()},
        }
        for i, row in enumerate(rows)
    ]
    write_json(output / "legacy-predictions.json", saved)
    errors = [row for row in saved if row["true_category"] != row["predictions"]["champion"]]
    write_json(output / "legacy-champion-errors.json", errors)
    # Use a new figure filename and visibly state that the holdout is already observed.
    figures = root / "outputs/figures/nlp-v2"
    figures.mkdir(parents=True)
    import matplotlib.pyplot as plt

    matrix = np.array(metrics["champion"]["confusion_matrix"])
    fig, axis = plt.subplots(figsize=(14, 12))
    image = axis.imshow(matrix, cmap="Blues")
    axis.set(
        xticks=range(18),
        yticks=range(18),
        xticklabels=metadata["categories"],
        yticklabels=metadata["categories"],
        xlabel="Predicted",
        ylabel="True",
        title="V2 saved champion — exploratory, previously observed holdout",
    )
    plt.setp(axis.get_xticklabels(), rotation=70, ha="right")
    for row in range(18):
        for col in range(18):
            axis.text(
                col,
                row,
                str(matrix[row, col]),
                ha="center",
                va="center",
                fontsize=8,
                color="white" if matrix[row, col] > matrix.max() / 2 else "black",
            )
    fig.colorbar(image, ax=axis, shrink=0.7)
    fig.tight_layout()
    fig.savefig(figures / "exploratory-confusion-matrix.png", dpi=160)
    plt.close(fig)
    # Build a separate compact comparison plot whose labels explicitly state the limitation.
    fig, axis = plt.subplots(figsize=(9, 4))
    names = ["logistic_regression", "linear_svc", "champion"]
    positions = np.arange(len(names))
    axis.bar(
        positions - 0.18, [metrics[n]["accuracy"] for n in names], width=0.36, label="Accuracy"
    )
    axis.bar(
        positions + 0.18,
        [metrics[n]["classification_report"]["macro avg"]["f1-score"] for n in names],
        width=0.36,
        label="Macro F1",
    )
    axis.axhline(0.9, color="black", linestyle="--", label="90% target")
    axis.set(
        xticks=positions,
        xticklabels=["Logistic Regression", "Raw SVC", "Saved champion"],
        ylim=(0, 1),
        title="V2 exploratory comparison — previously observed holdout",
    )
    axis.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(figures / "exploratory-comparison.png", dpi=160)
    plt.close(fig)
    champion = models["champion"]
    challenge = json.loads((root / "configs/challenge-v1.json").read_text())
    diagnostics = []
    for pair in challenge["pairs"]:
        predictions_pair = champion.predict([pair["standard"], pair["informal"]])
        diagnostics.append(
            pair
            | {
                "standard_prediction": str(predictions_pair[0]),
                "informal_prediction": str(predictions_pair[1]),
            }
        )
    out_of_scope = [
        {"question": question, "result": classify_v2(champion, metadata, question)}
        for question in challenge["out_of_scope"]
    ]
    write_json(
        output / "legacy-diagnostics.json",
        {
            "previously_observed": True,
            "pairs": diagnostics,
            "out_of_scope": out_of_scope,
            "warning": "These v1 diagnostic prompts are not fresh independent evaluation.",
        },
    )
    # Measure warm local inference with the v2 tokenizer cache cleared for every query.
    durations = []
    for question in texts[:100]:
        _safe_lemmas.cache_clear()
        start = time.perf_counter()
        champion.predict_proba([question])
        durations.append((time.perf_counter() - start) * 1000)
    metrics["champion"]["warm_local_latency_ms"] = {
        "n": len(durations),
        "median": float(np.median(durations)),
        "p95": float(np.percentile(durations, 95)),
        "excludes": "process/model/resource loading, network, retrieval, and application work",
    }
    passed = (
        metrics["champion"]["accuracy"] > 0.9
        and metrics["champion"]["classification_report"]["macro avg"]["f1-score"] > 0.9
    )
    write_json(
        output / "exploratory-metrics.json",
        {
            "completed_utc": datetime.now(UTC).isoformat(),
            "evaluation_role": "previously_observed_holdout_exploratory_only",
            "fresh_independent_test_available": False,
            "test_rows": len(rows),
            "models": metrics,
            "champion_errors": len(errors),
            "exploratory_both_targets_exceeded": passed,
            "independently_confirmed_over_90_percent": False,
        },
    )
    print("Comparison complete. Fresh independent evaluation remains unavailable.", flush=True)


if __name__ == "__main__":
    main()
