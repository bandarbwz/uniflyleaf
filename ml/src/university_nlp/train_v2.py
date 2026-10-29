"""Bounded v2 experiment: search training folds, then freeze before legacy comparison."""

import argparse
import importlib.metadata
import itertools
import json
import time
import warnings
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import classification_report, f1_score, make_scorer
from sklearn.model_selection import cross_val_predict, cross_validate
from threadpoolctl import threadpool_limits

from university_nlp.data import read_partition, sha256, validate_folds, write_json
from university_nlp.modeling_v2 import make_pipeline_v2, representation_specs
from university_nlp.preprocessing import configure_nltk
from university_nlp.train import source_hashes


def load_frozen_folds(root: Path, rows, groups):
    """Reuse the exact v1 folds rather than searching for an easier validation split."""
    source = root / "artifacts/nlp-v1/validation-folds.json"
    old = json.loads((source.parent / "metadata.json").read_text())
    if sha256(source) != old["folds_sha256"]:
        raise ValueError("Original validation folds changed.")
    saved = json.loads(source.read_text())
    if [r["id"] for r in saved["rows"]] != [r["id"] for r in rows]:
        raise ValueError("Training rows do not match original validation folds.")
    if [r["group"] for r in saved["rows"]] != list(groups):
        raise ValueError("Training groups changed.")
    side = np.array([r["validation_fold"] for r in saved["rows"]])
    folds = [(np.flatnonzero(side != f), np.flatnonzero(side == f)) for f in [0, 1]]
    validate_folds([r["category"] for r in rows], groups, folds)
    return folds, saved


def candidate_key(result: dict) -> tuple:
    """All tie breakers are declared before inspecting validation scores."""
    return (
        -result["macro_f1_mean"],
        -result["accuracy_mean"],
        result["macro_f1_std"],
        result["C"],
        result["candidate_id"],
    )


def build_candidate(candidate: dict, seed: int):
    """Reconstruct the exact selected configuration, without hidden defaults."""
    return make_pipeline_v2(
        candidate["model"],
        candidate["representation"],
        candidate["C"],
        candidate["class_weight"],
        seed,
    )


def preservation_hashes(root: Path) -> dict:
    """Snapshot the previous experiment and references before any v2 training."""
    locations = [
        "references",
        "data",
        "artifacts/nlp-v1",
        "outputs/metrics/nlp-v1",
        "outputs/figures/nlp-v1",
    ]
    paths = [p for location in locations for p in (root / location).rglob("*") if p.is_file()]
    paths += [root / "configs/experiment-v1.json", root / "configs/challenge-v1.json"]
    return {str(p.relative_to(root)): sha256(p) for p in sorted(paths)}


def main() -> None:
    """Run a fixed budget of model/feature choices using only the training partition."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.root.resolve()
    config_path = root / "configs/experiment-v2.json"
    config = json.loads(config_path.read_text())
    folder = root / "artifacts" / config["run_id"]
    if folder.exists():
        raise FileExistsError(
            "Preserve existing v2 evidence; do not overwrite a completed/partial run."
        )
    configure_nltk(root)
    rows, groups = read_partition(root, "train")
    folds, fold_evidence = load_frozen_folds(root, rows, groups)
    texts = np.array([r["question"] for r in rows])
    labels = np.array([r["category"] for r in rows])
    specs = representation_specs()
    candidates = []
    for i, (name, spec, weight, C) in enumerate(
        itertools.product(config["models"], specs, config["class_weights"], config["C"])
    ):
        candidates.append(
            {
                "candidate_id": i,
                "model": name,
                "representation": spec,
                "class_weight": weight,
                "C": C,
            }
        )
    if (
        len(specs) != config["representation_count"]
        or len(candidates) != config["maximum_candidates"]
    ):
        raise ValueError("Candidate count differs from the declared protocol.")
    folder.mkdir(parents=True)
    write_json(folder / "protocol.json", config | {"candidates": candidates})
    write_json(folder / "validation-folds.json", fold_evidence)
    preserved = preservation_hashes(root)
    write_json(folder / "preservation-hashes.json", preserved)
    scoring = {
        "macro_f1": make_scorer(
            f1_score, labels=sorted(set(labels)), average="macro", zero_division=0
        ),
        "accuracy": "accuracy",
    }
    warnings.simplefilter("error", ConvergenceWarning)
    results = []
    print(f"Frozen {len(candidates)} candidates; using the original two grouped folds.", flush=True)
    # One CPU thread prevents small sparse fits from wasting time in BLAS scheduling.
    with threadpool_limits(limits=1):
        for candidate in candidates:
            start = time.perf_counter()
            scores = cross_validate(
                build_candidate(candidate, config["seed"]),
                texts,
                labels,
                cv=folds,
                scoring=scoring,
                n_jobs=1,
                error_score="raise",
            )
            result = candidate | {
                "macro_f1_mean": float(np.mean(scores["test_macro_f1"])),
                "macro_f1_std": float(np.std(scores["test_macro_f1"])),
                "macro_f1_folds": scores["test_macro_f1"].tolist(),
                "accuracy_mean": float(np.mean(scores["test_accuracy"])),
                "accuracy_folds": scores["test_accuracy"].tolist(),
                "seconds": time.perf_counter() - start,
            }
            results.append(result)
            # Persist progress so interrupted searches cannot lose their experiment history.
            write_json(folder / "cv-results.json", results)
            if len(results) % 10 == 0:
                best = min(results, key=candidate_key)
                print(
                    f"{len(results)}/{len(candidates)} complete; best CV macro F1={best['macro_f1_mean']:.4f}",
                    flush=True,
                )
        best_by_model = {
            name: min([r for r in results if r["model"] == name], key=candidate_key)
            for name in config["models"]
        }
        winner = min(best_by_model.values(), key=candidate_key)
        # Freeze the chosen configurations before refitting or evaluating any legacy test row.
        write_json(
            folder / "selection.json",
            {
                "best_by_model": best_by_model,
                "winner": winner,
                "selection_data": "training-only grouped CV",
            },
        )
        fitted, oof = {}, {}
        for name, best in best_by_model.items():
            model = build_candidate(best, config["seed"])
            predictions = cross_val_predict(model, texts, labels, cv=folds, n_jobs=1)
            oof[name] = {
                "selection_biased_not_independent": True,
                "report": classification_report(
                    labels, predictions, output_dict=True, zero_division=0
                ),
                "rows": [
                    {"id": row["id"], "true": row["category"], "predicted": str(pred)}
                    for row, pred in zip(rows, predictions, strict=True)
                ],
            }
            model.fit(texts, labels)
            fitted[name] = model
            joblib.dump(model, folder / f"{name}.joblib")
        champion = fitted[winner["model"]]
        if winner["model"] == "linear_svc":
            # The full pipeline, not just the classifier, is calibrated inside group folds.
            champion = CalibratedClassifierCV(
                build_candidate(winner, config["seed"]),
                method="sigmoid",
                cv=folds,
                ensemble=False,
                n_jobs=1,
            )
            champion.fit(texts, labels)
        joblib.dump(champion, folder / "champion.joblib")
        reloaded = joblib.load(folder / "champion.joblib")
        if not np.array_equal(champion.predict(texts[:20]), reloaded.predict(texts[:20])):
            raise RuntimeError("Reloaded model changed predictions.")
        probability = reloaded.predict_proba(texts[:20])
        if not np.isfinite(probability).all() or not np.allclose(probability.sum(axis=1), 1):
            raise RuntimeError("Invalid saved champion probabilities.")
    write_json(folder / "training-oof.json", oof)
    for path, digest in preserved.items():
        if sha256(root / path) != digest:
            raise RuntimeError(f"Preserved source or experiment changed: {path}")
    metadata = {
        "run_id": config["run_id"],
        "created_utc": datetime.now(UTC).isoformat(),
        "status": "selected_on_training_frozen_before_exploratory_legacy_comparison",
        "champion_family": winner["model"],
        "champion_calibrated": winner["model"] == "linear_svc",
        "selected_candidate": winner,
        "categories": reloaded.classes_.tolist(),
        "train_rows": len(rows),
        "candidate_count": len(results),
        "config_path": "configs/experiment-v2.json",
        "config_sha256": sha256(config_path),
        "source_hashes": source_hashes(root),
        "model_sha256": {p.name: sha256(p) for p in folder.glob("*.joblib")},
        "evidence_hashes": {p.name: sha256(p) for p in folder.glob("*.json")},
        "dependencies": {
            name: importlib.metadata.version(name)
            for name in ["scikit-learn", "numpy", "scipy", "nltk", "joblib"]
        },
        "old_test_previously_observed": True,
        "test_questions_used_in_this_search": False,
        "fresh_independent_test_available": False,
        "answer_generation_implemented": False,
    }
    write_json(folder / "metadata.json", metadata)
    print("Selected:", json.dumps(winner), flush=True)


if __name__ == "__main__":
    main()
