"""Use the frozen semantic classifier locally, without inventing handbook answers."""

import argparse
import json
import os
from pathlib import Path

import joblib

from university_nlp.data import sha256
from university_nlp.modeling_v3 import semantic_text
from university_nlp.predict_v2 import verify_v2
from university_nlp.preprocessing import configure_nltk


def verify_v3(root: Path, folder: Path, metadata: dict) -> None:
    """Check previous runs, current code, artifacts, dependencies and encoder files."""
    verify_v2(root, folder, metadata)
    path = root / "configs/minilm-v3.json"
    if sha256(path) != metadata["encoder_manifest_sha256"]:
        raise ValueError("Encoder manifest changed.")
    if sha256(root / "requirements-semantic.txt") != metadata["dependency_lock_sha256"]:
        raise ValueError("Semantic environment lock changed.")
    for name, digest in json.loads(path.read_text())["files"].items():
        if sha256(root / name) != digest:
            raise ValueError(f"Pinned encoder changed: {name}")


def classify_v3(model, metadata: dict, question: str) -> dict:
    """Return the raw selected label; an SVM margin is not a probability."""
    cleaned = semantic_text(question)
    category = str(model.predict([question])[0])
    probability = None
    if hasattr(model, "predict_proba"):
        index = list(model.classes_).index(category)
        probability = float(model.predict_proba([question])[0, index])
    return {
        "status": "classification_only",
        "model_version": "nlp-v3",
        "category": category,
        "classification_probability": probability,
        "processed_text": cleaned,
        "answer": None,
        "sources": [],
        "warning": "No validated out-of-domain rejection or handbook answering. Legacy evaluation is exploratory. SVM margins are not probabilities.",
    }


def main() -> None:
    """Verify trusted local artifacts before loading Python joblib objects."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.root.resolve()
    os.environ["NLP_PROJECT_ROOT"] = str(root)
    folder = root / "artifacts/nlp-v3"
    metadata = json.loads((folder / "metadata.json").read_text())
    verify_v3(root, folder, metadata)
    configure_nltk(root)
    model = joblib.load(folder / "champion.joblib")
    print(json.dumps(classify_v3(model, metadata, args.question), indent=2))


if __name__ == "__main__":
    main()
