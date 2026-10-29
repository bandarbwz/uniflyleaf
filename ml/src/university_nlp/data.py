"""Read immutable experiment inputs and allocate validation using metadata only."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp


def sha256(path: Path) -> str:
    """Hash the bytes so accidental input/model changes are detectable."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path: Path) -> list[dict]:
    """Handle the source's optional UTF-8 BOM without changing the source file."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_json(path: Path, value) -> None:
    """Write portable, readable evidence; reject NaN rather than hide failed metrics."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def read_partition(root: Path, partition: str) -> tuple[list[dict], np.ndarray]:
    """Verify frozen hashes and attach grouping metadata without making it a feature."""
    if partition not in {"train", "test"}:
        raise ValueError("Partition must be train or test.")
    folder = root / "data/splits/v3"
    summary = json.loads((folder / "split-summary.json").read_text())
    for name in [f"{partition}.csv", "manifest.csv"]:
        if sha256(folder / name) != summary["output_sha256"][name]:
            raise ValueError(f"Frozen input changed: {name}")
    rows = read_csv(folder / f"{partition}.csv")
    manifest = {row["id"]: row for row in read_csv(folder / "manifest.csv")}
    if len(rows) != summary["rows"][partition] or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Unexpected partition size or repeated ID.")
    groups = []
    for row in rows:
        meta = manifest[row["id"]]
        if meta["partition"] != partition or meta["category"] != row["category"]:
            raise ValueError("Partition/label mismatch with frozen manifest.")
        groups.append(meta["split_group"])
    if len({row["category"] for row in rows}) != 18:
        raise ValueError("Every partition must contain the 18 expected categories.")
    return rows, np.array(groups)


def validate_folds(labels, groups, folds) -> None:
    """Require complete OOF coverage, all labels, and no shared group in any fold."""
    labels, groups = np.asarray(labels), np.asarray(groups)
    expected = set(labels)
    coverage = np.zeros(len(labels), dtype=int)
    for train, valid in folds:
        if set(train) & set(valid) or set(train) | set(valid) != set(range(len(labels))):
            raise ValueError("Each fold must partition training rows exactly once.")
        if set(groups[train]) & set(groups[valid]):
            raise ValueError("Group leakage inside validation.")
        if set(labels[train]) != expected or set(labels[valid]) != expected:
            raise ValueError("Every fold side must contain every category.")
        coverage[valid] += 1
    if not np.all(coverage == 1):
        raise ValueError("Each training row needs exactly one out-of-fold prediction.")


def grouped_folds(labels, groups) -> tuple[list, dict]:
    """Find two balanced, whole-group folds without reading question text or scores.

    Binary variables assign groups. Continuous slack variables measure each class's
    absolute departure from a 50/50 row split. Hard constraints keep at least one
    group of each class on each side. SciPy's deterministic MILP solver handles the
    cross-category groups that a simple per-label split would accidentally break.
    """
    labels, groups = np.asarray(labels), np.asarray(groups)
    categories, units = sorted(set(labels)), sorted(set(groups))
    counts = np.array(
        [[sum((labels == label) & (groups == group)) for group in units] for label in categories],
        dtype=float,
    )
    present = (counts > 0).astype(float)
    if np.any(present.sum(axis=1) < 2):
        raise ValueError("Two grouped folds are infeasible: fewer than two groups in a class.")
    n, k = len(units), len(categories)
    # Include total-row balance as well as normalized per-class deviations.
    balance = np.vstack([counts, counts.sum(axis=0)])
    totals = balance.sum(axis=1)
    slack = np.eye(k + 1)
    constraints = [
        LinearConstraint(
            np.hstack([present, np.zeros((k, k + 1))]), np.ones(k), present.sum(axis=1) - 1
        ),
        LinearConstraint(np.hstack([balance, -slack]), -np.inf, totals / 2),
        LinearConstraint(np.hstack([-balance, -slack]), -np.inf, -totals / 2),
    ]
    result = milp(
        c=np.r_[np.zeros(n), 1 / totals],
        integrality=np.r_[np.ones(n), np.zeros(k + 1)],
        bounds=Bounds(np.zeros(n + k + 1), np.r_[np.ones(n), np.full(k + 1, np.inf)]),
        constraints=constraints,
        options={"time_limit": 60, "mip_rel_gap": 0},
    )
    if not result.success:
        raise RuntimeError(f"Cannot freeze valid optimal folds: {result.message}")
    assignments = dict(zip(units, np.rint(result.x[:n]).astype(int), strict=True))
    side = np.array([assignments[group] for group in groups])
    folds = [(np.flatnonzero(side != fold), np.flatnonzero(side == fold)) for fold in [0, 1]]
    validate_folds(labels, groups, folds)
    evidence = {
        "method": "Metadata-only two-fold mixed-integer allocation",
        "objective": float(result.fun),
        "group_fold": {g: int(f) for g, f in assignments.items()},
        "fold_class_counts": [dict(Counter(labels[valid])) for _, valid in folds],
        "uses_question_text_or_model_scores": False,
    }
    return folds, evidence
