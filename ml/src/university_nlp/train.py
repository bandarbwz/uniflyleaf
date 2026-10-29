"""Train and freeze models without opening the final test question file.

Run from the repository root with PYTHONPATH=ml/src. The separate evaluation
command refuses missing or changed training artifacts. This separation makes
it easier to review model selection before any held-out scores are visible.
"""

import argparse
import importlib.metadata
import json
import os
import platform
import time
import warnings
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import f1_score, make_scorer
from sklearn.model_selection import GridSearchCV

from university_nlp.data import grouped_folds, read_partition, sha256, write_json
from university_nlp.modeling import make_pipeline
from university_nlp.preprocessing import configure_nltk


def source_hashes(root: Path) -> dict:
    """Record the exact inference and experiment code used for this run."""
    return {
        str(path.relative_to(root)): sha256(path)
        for path in sorted((root / "ml/src/university_nlp").glob("*.py"))
    }


def main() -> None:
    """Allocate folds, tune both models, calibrate if needed, and freeze evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--config", default="configs/experiment-v1.json")
    args = parser.parse_args()
    root = args.root.resolve()
    config_path = root / args.config
    config = json.loads(config_path.read_text())
    output = root / "artifacts" / config["run_id"]
    if output.exists():
        raise FileExistsError(
            "Run already exists; preserve it. A new run needs an explicit new ID and reason."
        )
    configure_nltk(root)
    rows, groups = read_partition(root, "train")
    texts = np.array([row["question"] for row in rows])
    labels = np.array([row["category"] for row in rows])
    folds, fold_evidence = grouped_folds(labels, groups)
    output.mkdir(parents=True)
    # Freeze protocol and row-level folds before seeing any model score.
    write_json(output / "protocol.json", config)
    fold_evidence["rows"] = [
        {
            "id": row["id"],
            "group": str(group),
            "validation_fold": fold_evidence["group_fold"][str(group)],
        }
        for row, group in zip(rows, groups, strict=True)
    ]
    write_json(output / "validation-folds.json", fold_evidence)
    print("Frozen two grouped folds:", [len(valid) for _, valid in folds], flush=True)
    os.environ.setdefault("MPLCONFIGDIR", str(root / ".cache/matplotlib"))
    from university_nlp.evidence import training_evidence

    training_evidence(rows, root / "outputs/figures" / config["run_id"])
    # A convergence warning is a failed run, not an acceptable silent result.
    warnings.simplefilter("error", ConvergenceWarning)
    results, fitted = {}, {}
    scorer = make_scorer(f1_score, average="macro", labels=sorted(set(labels)), zero_division=0)
    grid = {
        "classifier__C": config["C"],
        "tfidf__ngram_range": [tuple(pair) for pair in config["ngram_ranges"]],
    }
    for name in config["models"]:
        start = time.perf_counter()
        # n_jobs=1 keeps resource usage bounded and avoids resource-path surprises.
        search = GridSearchCV(
            make_pipeline(name, config["seed"]),
            grid,
            scoring=scorer,
            cv=folds,
            refit=False,
            n_jobs=1,
            error_score="raise",
            return_train_score=False,
        )
        search.fit(texts, labels)
        candidates = []
        for i, parameters in enumerate(search.cv_results_["params"]):
            candidates.append(
                {
                    "params": parameters,
                    "mean_macro_f1": float(search.cv_results_["mean_test_score"][i]),
                    "std_macro_f1": float(search.cv_results_["std_test_score"][i]),
                    "fold_macro_f1": [
                        float(search.cv_results_[f"split{f}_test_score"][i])
                        for f in range(len(folds))
                    ],
                }
            )
        best = min(
            candidates,
            key=lambda c: (
                -c["mean_macro_f1"],
                c["std_macro_f1"],
                c["params"]["classifier__C"],
                c["params"]["tfidf__ngram_range"],
            ),
        )
        model = make_pipeline(name, config["seed"]).set_params(**best["params"])
        model.fit(texts, labels)
        fitted[name] = model
        joblib.dump(model, output / f"{name}.joblib")
        results[name] = {
            "best": best,
            "candidates": candidates,
            "training_seconds": time.perf_counter() - start,
        }
        print(name, "CV macro F1:", round(best["mean_macro_f1"], 4), best["params"], flush=True)
    champion_name = min(
        results,
        key=lambda name: (
            -results[name]["best"]["mean_macro_f1"],
            results[name]["best"]["std_macro_f1"],
            config["models"].index(name),
        ),
    )
    champion = fitted[champion_name]
    if champion_name == "linear_svc":
        # Calibrate the ENTIRE pipeline: fitting TF-IDF globally before this step
        # would leak validation vocabulary into calibration predictions.
        base = make_pipeline(champion_name, config["seed"]).set_params(
            **results[champion_name]["best"]["params"]
        )
        champion = CalibratedClassifierCV(
            base, method="sigmoid", cv=folds, ensemble=False, n_jobs=1
        )
        champion.fit(texts, labels)
    joblib.dump(champion, output / "champion.joblib")
    # A serialization check confirms that the exact saved object is usable.
    reloaded = joblib.load(output / "champion.joblib")
    if not np.array_equal(champion.predict(texts[:12]), reloaded.predict(texts[:12])):
        raise RuntimeError("Saved model predictions differ from the in-memory model.")
    probability = reloaded.predict_proba(texts[:12])
    if not np.isfinite(probability).all() or not np.allclose(probability.sum(axis=1), 1):
        raise RuntimeError("Saved champion has invalid probabilities.")
    metadata = {
        "created_utc": datetime.now(UTC).isoformat(),
        "run_id": config["run_id"],
        "status": "trained_frozen_before_test",
        "champion_family": champion_name,
        "champion_calibrated": champion_name == "linear_svc",
        "cv": results,
        "categories": reloaded.classes_.tolist(),
        "train_rows": len(rows),
        "source_hashes": source_hashes(root),
        "config_sha256": sha256(config_path),
        "challenge_sha256": sha256(root / "configs/challenge-v1.json"),
        "config_path": args.config,
        "train_sha256": sha256(root / "data/splits/v3/train.csv"),
        "manifest_sha256": sha256(root / "data/splits/v3/manifest.csv"),
        "folds_sha256": sha256(output / "validation-folds.json"),
        "protocol_sha256": sha256(output / "protocol.json"),
        "model_sha256": {path.name: sha256(path) for path in output.glob("*.joblib")},
        "python": platform.python_version(),
        "dependencies": {
            name: importlib.metadata.version(name)
            for name in ["scikit-learn", "numpy", "scipy", "nltk", "joblib"]
        },
        "test_questions_read_by_training": False,
        "answer_generation_implemented": False,
    }
    write_json(output / "metadata.json", metadata)
    print(
        "Frozen champion:",
        champion_name,
        "calibrated:",
        metadata["champion_calibrated"],
        flush=True,
    )


if __name__ == "__main__":
    main()
