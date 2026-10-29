"""Load the frozen v2 classifier with truthful classification-only output."""

import argparse
import json
from pathlib import Path

import joblib
import numpy as np

from university_nlp.data import sha256
from university_nlp.preprocessing import configure_nltk, word_tokens
from university_nlp.preprocessing_v2 import safe_lemma_tokens


def verify_v2(root: Path, folder: Path, metadata: dict) -> None:
    """Verify v2 inputs/code/models and preservation of the v1 experiment."""
    checks = {root / path: digest for path, digest in metadata["source_hashes"].items()}
    checks.update({folder / path: digest for path, digest in metadata["model_sha256"].items()})
    checks.update({folder / path: digest for path, digest in metadata["evidence_hashes"].items()})
    checks[root / metadata["config_path"]] = metadata["config_sha256"]
    preserved = json.loads((folder / "preservation-hashes.json").read_text())
    checks.update({root / path: digest for path, digest in preserved.items()})
    for path, digest in checks.items():
        if sha256(path) != digest:
            raise ValueError(f"Frozen evidence changed: {path}")


def classify_v2(model, metadata: dict, question: str) -> dict:
    """Use the selected v2 normalization; never return an invented handbook answer."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Provide a nonempty question.")
    if len(question) > 4000:
        raise ValueError("Question exceeds 4,000 characters.")
    representation = metadata["selected_candidate"]["representation"]
    tokenizer = (
        safe_lemma_tokens if representation["normalization"] == "safe_lemma" else word_tokens
    )
    tokens = tokenizer(question)
    if not tokens:
        raise ValueError("Question contains no supported tokens.")
    probabilities = model.predict_proba([question])[0]
    best = int(np.argmax(probabilities))
    return {
        "status": "classification_only",
        "model_version": metadata["run_id"],
        "category": str(model.classes_[best]),
        "classification_probability": float(probabilities[best]),
        "probabilities": {
            str(label): float(value)
            for label, value in zip(model.classes_, probabilities, strict=True)
        },
        "processed_text": " ".join(tokens),
        "answer": None,
        "sources": [],
        "warning": "No validated out-of-domain rejection or handbook answering. Classification probability is not answer correctness. V2 lacks fresh independent evaluation.",
    }


def main() -> None:
    """Run the saved v2 object from the terminal without starting an application."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.root.resolve()
    folder = root / "artifacts/nlp-v2"
    metadata = json.loads((folder / "metadata.json").read_text())
    verify_v2(root, folder, metadata)
    configure_nltk(root)
    # Only load locally generated trusted joblib files; checksums are not a pickle sandbox.
    model = joblib.load(folder / "champion.joblib")
    print(json.dumps(classify_v2(model, metadata, args.question), indent=2))


if __name__ == "__main__":
    main()
