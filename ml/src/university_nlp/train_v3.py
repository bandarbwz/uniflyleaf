"""Select the optional semantic experiment entirely on frozen training folds."""

import argparse
import importlib.metadata
import itertools
import json
import os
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

from university_nlp.data import read_partition, sha256, write_json
from university_nlp.modeling_v3 import build_v3, load_encoder, semantic_text, validate_lengths
from university_nlp.preprocessing import configure_nltk
from university_nlp.train import source_hashes
from university_nlp.train_v2 import candidate_key, load_frozen_folds, preservation_hashes


def all_candidates(config: dict) -> list[dict]:
    """Enumerate the bounded grid in a fixed order before observing any scores."""
    return [
        {
            "candidate_id": i,
            "model": name,
            "lexical_weight": weight,
            "class_weight": balance,
            "C": C,
        }
        for i, (name, weight, balance, C) in enumerate(
            itertools.product(
                config["models"], config["lexical_weights"], config["class_weights"], config["C"]
            )
        )
    ]


def snapshot_previous(root: Path) -> dict:
    """Preserve both previous runs and their source code, as well as every data file."""
    saved = preservation_hashes(root)
    for location in ["artifacts/nlp-v2", "outputs/metrics/nlp-v2", "outputs/figures/nlp-v2"]:
        for path in (root / location).rglob("*"):
            if path.is_file():
                saved[str(path.relative_to(root))] = sha256(path)
    saved["configs/experiment-v2.json"] = sha256(root / "configs/experiment-v2.json")
    for version in ["v1", "v2"]:
        metadata = json.loads((root / f"artifacts/nlp-{version}/metadata.json").read_text())
        for name, digest in metadata["source_hashes"].items():
            if sha256(root / name) != digest:
                raise ValueError(f"Earlier code was modified: {name}")
            saved[name] = digest
    return saved


def main() -> None:
    """Freeze protocol, search, refit and save; never read the legacy test here."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    root = parser.parse_args().root.resolve()
    os.environ["NLP_PROJECT_ROOT"] = str(root)
    config_path = root / "configs/experiment-v3.json"
    config = json.loads(config_path.read_text())
    folder = root / "artifacts/nlp-v3"
    if folder.exists():
        raise FileExistsError("Preserve existing v3 evidence; do not overwrite runs.")
    configure_nltk(root)
    rows, groups = read_partition(root, "train")
    folds, evidence = load_frozen_folds(root, rows, groups)
    candidates = all_candidates(config)
    if len(candidates) != config["maximum_candidates"]:
        raise ValueError("Candidate budget differs from protocol.")
    manifest_digest = sha256(root / "configs/minilm-v3.json")
    texts = np.array([row["question"] for row in rows])
    labels = np.array([row["category"] for row in rows])
    preserved = snapshot_previous(root)
    folder.mkdir(parents=True)
    write_json(folder / "protocol.json", config | {"candidates": candidates})
    write_json(folder / "validation-folds.json", evidence)
    write_json(folder / "preservation-hashes.json", preserved)
    # Audit sequence length using training data only before any fitting begins.
    encoder = load_encoder(str(root), manifest_digest)
    lengths = validate_lengths(encoder, tuple(semantic_text(t) for t in texts))
    write_json(
        folder / "training-input-audit.json",
        {
            "rows": len(rows),
            "max_wordpieces": max(lengths),
            "encoder_limit": 256,
            "truncated_rows": 0,
            "frozen_encoder": True,
        },
    )
    scoring = {
        "macro_f1": make_scorer(f1_score, average="macro", zero_division=0),
        "accuracy": "accuracy",
    }
    warnings.simplefilter("error", ConvergenceWarning)
    results = []
    print(f"Frozen {len(candidates)} candidates, original training groups only.", flush=True)
    with threadpool_limits(limits=1):
        for candidate in candidates:
            start = time.perf_counter()
            scores = cross_validate(
                build_v3(candidate, manifest_digest, config["seed"]),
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
            write_json(folder / "cv-results.json", results)
            if len(results) % 8 == 0:
                best = min(results, key=candidate_key)
                print(
                    f"{len(results)}/{len(candidates)}; best CV F1={best['macro_f1_mean']:.4f}, accuracy={best['accuracy_mean']:.4f}",
                    flush=True,
                )
        best_by_model = {
            name: min((r for r in results if r["model"] == name), key=candidate_key)
            for name in config["models"]
        }
        winner = min(best_by_model.values(), key=candidate_key)
        write_json(
            folder / "selection.json",
            {
                "winner": winner,
                "best_by_model": best_by_model,
                "selection_data": "training-only grouped CV",
                "champion_policy": "Raw selected classifier; calibrated companion is separate.",
            },
        )
        fitted, oof = {}, {}
        for name, candidate in best_by_model.items():
            model = build_v3(candidate, manifest_digest, config["seed"])
            predictions = cross_val_predict(model, texts, labels, cv=folds, n_jobs=1)
            oof[name] = {
                "selection_biased_not_independent": True,
                "report": classification_report(
                    labels, predictions, output_dict=True, zero_division=0
                ),
                "rows": [
                    {"id": r["id"], "true": r["category"], "predicted": str(p)}
                    for r, p in zip(rows, predictions, strict=True)
                ],
            }
            model.fit(texts, labels)
            joblib.dump(model, folder / f"{name}.joblib")
            fitted[name] = model
        champion = fitted[winner["model"]]
        joblib.dump(champion, folder / "champion.joblib")
        # Keep calibration separate: it can change labels and is not used to pick a winner.
        calibrated = CalibratedClassifierCV(
            build_v3(winner, manifest_digest, config["seed"]),
            cv=folds,
            method="sigmoid",
            ensemble=False,
            n_jobs=1,
        ).fit(texts, labels)
        joblib.dump(calibrated, folder / "calibrated-companion.joblib")
        reloaded = joblib.load(folder / "champion.joblib")
        if not np.array_equal(champion.predict(texts[:20]), reloaded.predict(texts[:20])):
            raise RuntimeError("Saved classifier changed its predictions.")
    write_json(folder / "training-oof.json", oof)
    for path, digest in preserved.items():
        if sha256(root / path) != digest:
            raise RuntimeError(f"Preserved file changed: {path}")
    metadata = {
        "run_id": "nlp-v3",
        "created_utc": datetime.now(UTC).isoformat(),
        "selected_candidate": winner,
        "champion_family": winner["model"],
        "champion_calibrated": False,
        "categories": champion.classes_.tolist(),
        "train_rows": len(rows),
        "candidate_count": len(results),
        "config_path": "configs/experiment-v3.json",
        "config_sha256": sha256(config_path),
        "encoder_manifest_sha256": manifest_digest,
        "source_hashes": source_hashes(root),
        "model_sha256": {p.name: sha256(p) for p in folder.glob("*.joblib")},
        "evidence_hashes": {p.name: sha256(p) for p in folder.glob("*.json")},
        "dependency_lock_sha256": sha256(root / "requirements-semantic.txt"),
        "dependencies": {
            name: importlib.metadata.version(name)
            for name in [
                "sentence-transformers",
                "transformers",
                "torch",
                "scikit-learn",
                "numpy",
                "scipy",
                "nltk",
                "joblib",
                "huggingface-hub",
                "safetensors",
            ]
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
