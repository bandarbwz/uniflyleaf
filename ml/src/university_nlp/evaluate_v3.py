"""Compare frozen v3 models once on the previously observed legacy holdout."""

import argparse
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np

from university_nlp.data import read_partition, sha256, write_json
from university_nlp.modeling_v3 import encoded_batch
from university_nlp.predict_v3 import classify_v3, verify_v3
from university_nlp.preprocessing import configure_nltk
from university_nlp.preprocessing_v2 import _safe_lemmas


def main() -> None:
    """Evaluation has no fitting, resplitting, tuning or champion-switching code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    root = parser.parse_args().root.resolve()
    os.environ["NLP_PROJECT_ROOT"] = str(root)
    os.environ.setdefault("MPLCONFIGDIR", str(root / ".cache/matplotlib"))
    folder = root / "artifacts/nlp-v3"
    metadata = json.loads((folder / "metadata.json").read_text())
    verify_v3(root, folder, metadata)
    output = root / "outputs/metrics/nlp-v3"
    if output.exists():
        raise FileExistsError("Preserve the first legacy comparison.")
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
    from university_nlp.evidence import scores

    texts = np.array([row["question"] for row in rows])
    labels = np.array([row["category"] for row in rows])
    names = ["logistic_regression", "linear_svc", "rbf_svc", "champion", "calibrated-companion"]
    metrics, predictions, models = {}, {}, {}
    for name in names:
        models[name] = joblib.load(folder / f"{name}.joblib")
        metrics[name], prediction = scores(models[name], texts, labels, metadata["categories"])
        predictions[name] = prediction.tolist()
        metrics[name]["classifier_artifact_bytes"] = (folder / f"{name}.joblib").stat().st_size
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
            "predictions": {name: values[i] for name, values in predictions.items()},
        }
        for i, row in enumerate(rows)
    ]
    errors = [row for row in saved if row["true_category"] != row["predictions"]["champion"]]
    write_json(output / "legacy-predictions.json", saved)
    write_json(output / "legacy-champion-errors.json", errors)
    # Use known diagnostic prompts only as regression checks, not fresh evidence.
    challenge = json.loads((root / "configs/challenge-v1.json").read_text())
    champion = models["champion"]
    pairs = []
    for pair in challenge["pairs"]:
        pred = champion.predict([pair["standard"], pair["informal"]])
        pairs.append(
            pair | {"standard_prediction": str(pred[0]), "informal_prediction": str(pred[1])}
        )
    write_json(
        output / "legacy-diagnostics.json",
        {
            "previously_observed": True,
            "pairs": pairs,
            "out_of_scope": [
                {"question": q, "result": classify_v3(champion, metadata, q)}
                for q in challenge["out_of_scope"]
            ],
        },
    )
    # Clear text/embedding caches each time: repeated cache hits would hide encoder cost.
    durations = []
    for question in texts[:100]:
        encoded_batch.cache_clear()
        _safe_lemmas.cache_clear()
        start = time.perf_counter()
        champion.predict([question])
        durations.append((time.perf_counter() - start) * 1000)
    metrics["champion"]["warm_local_latency_ms"] = {
        "n": len(durations),
        "median": float(np.median(durations)),
        "p95": float(np.percentile(durations, 95)),
        "scope": "CPU single-question; text/embedding caches cleared; encoder remains loaded.",
        "excludes": "process/model loading, network, handbook retrieval and application work",
    }
    manifest = json.loads((root / "configs/minilm-v3.json").read_text())
    result = {
        "completed_utc": datetime.now(UTC).isoformat(),
        "evaluation_role": "previously_observed_holdout_exploratory_only",
        "fresh_independent_test_available": False,
        "test_rows": len(rows),
        "models": metrics,
        "champion_errors": len(errors),
        "encoder_bytes": manifest["bytes"],
        "exploratory_both_targets_exceeded": (
            metrics["champion"]["accuracy"] > 0.9
            and metrics["champion"]["classification_report"]["macro avg"]["f1-score"] > 0.9
        ),
        "independently_confirmed_over_90_percent": False,
    }
    write_json(output / "exploratory-metrics.json", result)
    import matplotlib.pyplot as plt

    figures = root / "outputs/figures/nlp-v3"
    figures.mkdir(parents=True)
    fig, axis = plt.subplots(figsize=(10, 5))
    positions = np.arange(len(names))
    axis.bar(positions - 0.18, [metrics[n]["accuracy"] for n in names], 0.36, label="Accuracy")
    axis.bar(
        positions + 0.18,
        [metrics[n]["classification_report"]["macro avg"]["f1-score"] for n in names],
        0.36,
        label="Macro F1",
    )
    axis.axhline(0.9, color="black", linestyle="--", label="90% target")
    axis.set(
        xticks=positions,
        xticklabels=["Logistic", "Linear SVM", "RBF SVM", "Champion", "Calibrated"],
        ylim=(0, 1),
        title="V3 exploratory comparison — previously observed holdout",
    )
    axis.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(figures / "exploratory-comparison.png", dpi=160)
    plt.close(fig)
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
        title="V3 champion — exploratory, previously observed holdout",
    )
    plt.setp(axis.get_xticklabels(), rotation=70, ha="right")
    for row in range(18):
        for column in range(18):
            axis.text(
                column,
                row,
                str(matrix[row, column]),
                ha="center",
                va="center",
                fontsize=8,
                color="white" if matrix[row, column] > matrix.max() / 2 else "black",
            )
    fig.colorbar(image, ax=axis, shrink=0.7)
    fig.tight_layout()
    fig.savefig(figures / "exploratory-confusion-matrix.png", dpi=160)
    plt.close(fig)
    print("Comparison saved. No fresh independent test is available.", flush=True)


if __name__ == "__main__":
    main()
