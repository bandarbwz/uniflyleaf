"""Local category prediction with explicit boundaries: no policy answer is generated."""

import argparse
import json
from pathlib import Path

import joblib
import numpy as np

from university_nlp.data import sha256
from university_nlp.preprocessing import configure_nltk, lemma_tokens


def load_champion(root: Path, run_id: str = "nlp-v1"):
    """Load only this project's trusted artifact and verify its recorded checksum.

    A checksum detects accidental changes, not malicious pickle files. Never use
    this function on uploaded or untrusted joblib files.
    """
    folder = root / "artifacts" / run_id
    metadata = json.loads((folder / "metadata.json").read_text())
    path = folder / "champion.joblib"
    if sha256(path) != metadata["model_sha256"][path.name]:
        raise ValueError("Champion checksum mismatch.")
    if (
        sha256(root / "ml/src/university_nlp/preprocessing.py")
        != metadata["source_hashes"]["ml/src/university_nlp/preprocessing.py"]
    ):
        raise ValueError("Preprocessing changed since training; use the recorded version.")
    configure_nltk(root)
    return joblib.load(path), metadata


def classify_question(model, question: str) -> dict:
    """Return classification probabilities; never misrepresent them as answer confidence."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Provide a nonempty question.")
    if len(question) > 4000:
        raise ValueError("Question exceeds the 4,000-character local input limit.")
    tokens = lemma_tokens(question)
    if not tokens:
        raise ValueError("Question contains no supported word or numeric tokens.")
    probabilities = model.predict_proba([question])[0]
    index = int(np.argmax(probabilities))
    return {
        "status": "classification_only",
        "category": str(model.classes_[index]),
        "classification_probability": float(probabilities[index]),
        "probabilities": {
            str(label): float(value)
            for label, value in zip(model.classes_, probabilities, strict=True)
        },
        "processed_text": " ".join(tokens),
        "answer": None,
        "sources": [],
        "warning": "This closed-set classifier always selects an in-domain category. Out-of-scope rejection and handbook answering are not implemented. Probability is not answer correctness.",
    }


def main() -> None:
    """Provide a small terminal demonstration without introducing frontend work."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--run-id", default="nlp-v1")
    args = parser.parse_args()
    model, metadata = load_champion(args.root.resolve(), args.run_id)
    result = classify_question(model, args.question)
    result["model_version"] = metadata["run_id"]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
