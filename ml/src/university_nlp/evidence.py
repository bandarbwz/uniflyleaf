"""Produce readable figures, diagnostics, and evaluation evidence from real outputs."""

import platform
import re
import time
from collections import Counter
from pathlib import Path

import matplotlib
import numpy as np
from sklearn.metrics import classification_report, confusion_matrix, log_loss

# Headless plots work on this computer and later in continuous integration.
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from university_nlp.data import write_json
from university_nlp.preprocessing import normalization_comparison


def training_evidence(rows: list[dict], output: Path) -> None:
    """Inspect only training text; do not design normalization from held-out examples."""
    output.mkdir(parents=True, exist_ok=True)
    texts = [row["question"] for row in rows]
    counts = Counter(row["category"] for row in rows)
    fig, axis = plt.subplots(figsize=(11, 7))
    axis.barh(sorted(counts), [counts[label] for label in sorted(counts)])
    axis.set(title="Training class distribution (843 questions)", xlabel="Questions")
    fig.tight_layout()
    fig.savefig(output / "training-class-counts.png", dpi=160)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for axis, lengths, title in zip(
        axes,
        [[len(t) for t in texts], [len(t.split()) for t in texts]],
        ["Character count", "Whitespace word count"],
        strict=True,
    ):
        axis.hist(lengths, bins=20, edgecolor="white")
        axis.set(xlabel=title, ylabel="Questions", title=f"Training {title.lower()}")
    fig.tight_layout()
    fig.savefig(output / "training-text-lengths.png", dpi=160)
    plt.close(fig)
    patterns = {
        "url": r"https?://|www\.",
        "html": r"</?[a-z][^>]*>",
        "contraction": r"\b\w+'\w+",
        "chat_abbreviation": r"\b(pls|plz|u|ur|b4|thx)\b",
        "repeated_whitespace": r"\s{2,}",
        "digits": r"\d",
        "non_ascii": r"[^\x00-\x7f]",
        "negation": r"\b(not|no|never|without)\b",
        "symbols": r"[%+<>=]",
    }
    noise = {}
    for name, pattern in patterns.items():
        matched = [row for row in rows if re.search(pattern, row["question"], re.IGNORECASE)]
        noise[name] = {"count": len(matched), "example_ids": [row["id"] for row in matched[:5]]}
    examples = [normalization_comparison(row["question"]) | {"id": row["id"]} for row in rows[:8]]
    # These hand-written diagnostics are explicitly separate from dataset evidence.
    synthetic = [
        "Students are studying and studies should not be cancelled.",
        "I can't graduate with CGPA 2.00? Attendance >= 85% and grade B+.",
        "<p>Pls help</p> visit https://example.org for BIT4453 info.",
    ]
    write_json(
        output / "eda.json",
        {
            "partition": "train",
            "rows": len(rows),
            "class_counts": dict(sorted(counts.items())),
            "noise": noise,
            "raw_examples": examples,
            "synthetic_normalization_examples": [normalization_comparison(t) for t in synthetic],
            "limitations": "Curated generated questions are not representative real student chat. Noise counts do not detect all typos or slang.",
        },
    )


def scores(model, texts, labels, categories: list[str]) -> tuple[dict, np.ndarray]:
    """Report both macro (equal class weight) and weighted (support weight) metrics."""
    predictions = model.predict(texts)
    report = classification_report(
        labels, predictions, labels=categories, output_dict=True, zero_division=0
    )
    result = {
        "accuracy": float(np.mean(predictions == labels)),
        "classification_report": report,
        "confusion_matrix": confusion_matrix(labels, predictions, labels=categories).tolist(),
        "category_order": categories,
    }
    if hasattr(model, "predict_proba"):
        probabilities = model.predict_proba(texts)
        if (
            not np.isfinite(probabilities).all()
            or np.any(probabilities < 0)
            or not np.allclose(probabilities.sum(axis=1), 1)
        ):
            raise ValueError("Invalid probability output.")
        # This assesses classification probabilities, never policy-answer correctness.
        truth = np.array([[int(label == c) for c in model.classes_] for label in labels])
        result["log_loss"] = float(log_loss(labels, probabilities, labels=model.classes_))
        result["multiclass_brier_sum"] = float(
            np.mean(np.sum((probabilities - truth) ** 2, axis=1))
        )
    return result, predictions


def plot_confusion(matrix, categories: list[str], path: Path) -> None:
    """Use fixed class order and visible counts so small-class errors stay visible."""
    fig, axis = plt.subplots(figsize=(14, 12))
    image = axis.imshow(matrix, cmap="Blues")
    axis.set(
        xticks=range(len(categories)),
        yticks=range(len(categories)),
        xticklabels=categories,
        yticklabels=categories,
        xlabel="Predicted category",
        ylabel="True category",
        title="Final champion: held-out confusion matrix",
    )
    plt.setp(axis.get_xticklabels(), rotation=70, ha="right")
    threshold = np.max(matrix) / 2
    for row in range(len(categories)):
        for col in range(len(categories)):
            axis.text(
                col,
                row,
                str(matrix[row][col]),
                ha="center",
                va="center",
                fontsize=8,
                color="white" if matrix[row][col] > threshold else "black",
            )
    fig.colorbar(image, ax=axis, shrink=0.7)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def latency(model, texts: list[str]) -> dict:
    """Time single-question prediction on CPU, including preprocessing and probabilities.

    Use uncached lexical preprocessing for each measurement so the reported warm
    model latency does not merely measure the tokenizer's repeated-text cache.
    This is local inference, not API/network latency or a Vercel measurement.
    """
    from university_nlp.preprocessing import _lemma_tokens

    call = model.predict_proba if hasattr(model, "predict_proba") else model.predict
    _lemma_tokens.cache_clear()
    start = time.perf_counter()
    call([texts[0]])
    first_ms = (time.perf_counter() - start) * 1000
    samples = []
    for text in texts[:100]:
        _lemma_tokens.cache_clear()
        start = time.perf_counter()
        call([text])
        samples.append((time.perf_counter() - start) * 1000)
    return {
        "scope": "Local warm model/resources, tokenizer cache cleared per query; no network",
        "first_measured_call_ms": first_ms,
        "samples": len(samples),
        "median_ms": float(np.median(samples)),
        "p95_ms": float(np.percentile(samples, 95)),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "processor": platform.processor(),
    }
