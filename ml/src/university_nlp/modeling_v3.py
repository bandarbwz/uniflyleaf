"""Frozen sentence meaning features plus optional fold-fitted lexical features.

MiniLM is a pretrained encoder, not a handbook answer generator. Only the final
classifiers and optional TF-IDF vocabulary/IDF learn from our training questions.
"""

import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import Normalizer
from sklearn.svm import SVC, LinearSVC

from university_nlp.data import sha256
from university_nlp.modeling_v2 import make_pipeline_v2
from university_nlp.preprocessing import normalize_text, word_tokens


def project_root() -> Path:
    """Resolve resources after moving the project, without embedding absolute paths."""
    return Path(os.environ.get("NLP_PROJECT_ROOT", Path(__file__).resolve().parents[3]))


def semantic_text(question: str) -> str:
    """Keep sentence order, negation and numbers; do not stem sentence embeddings."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Provide a nonempty question.")
    if len(question) > 4000:
        raise ValueError("Question exceeds 4,000 characters.")
    text = normalize_text(question)
    if not word_tokens(text):
        raise ValueError("Question contains no supported tokens.")
    return text


@lru_cache(maxsize=2)
def load_encoder(root: str, manifest_digest: str):
    """Verify all downloaded bytes and load only local standard model code."""
    import torch
    from sentence_transformers import SentenceTransformer

    root = Path(root)
    path = root / "configs/minilm-v3.json"
    if sha256(path) != manifest_digest:
        raise ValueError("Encoder manifest changed.")
    manifest = json.loads(path.read_text())
    for name, digest in manifest["files"].items():
        if sha256(root / name) != digest:
            raise ValueError(f"Pinned encoder file changed: {name}")
    # CPU and a small thread budget keep runs reproducible and avoid GPU requirements.
    torch.set_num_threads(2)
    model = SentenceTransformer(
        str(root / manifest["local_path"]),
        device="cpu",
        local_files_only=True,
        trust_remote_code=False,
        model_kwargs={"use_safetensors": True},
    )
    model.eval()
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    if model.get_embedding_dimension() != 384 or model.max_seq_length != 256:
        raise ValueError("Unexpected pinned MiniLM shape or sequence limit.")
    return model


def validate_lengths(model, texts: tuple[str, ...]) -> list[int]:
    """Reject overlength input explicitly instead of silently truncating its meaning."""
    encoded = model.tokenizer(list(texts), truncation=False, padding=False)
    lengths = [len(tokens) for tokens in encoded["input_ids"]]
    if any(length > model.max_seq_length for length in lengths):
        raise ValueError("Question exceeds the encoder's 256-wordpiece limit.")
    return lengths


@lru_cache(maxsize=8)
def encoded_batch(root: str, manifest_digest: str, texts: tuple[str, ...]) -> np.ndarray:
    """Cache only deterministic frozen features, never labels or fitted statistics.

    The small bounded, in-memory cache avoids encoding identical folds 96 times.
    It must be cleared when measuring inference latency; nothing is sent online.
    """
    encoder = load_encoder(root, manifest_digest)
    validate_lengths(encoder, texts)
    vectors = encoder.encode(
        list(texts),
        batch_size=32,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    if vectors.shape != (len(texts), 384) or not np.isfinite(vectors).all():
        raise ValueError("Invalid sentence embeddings.")
    vectors.setflags(write=False)
    return vectors


class FrozenMiniLM(TransformerMixin, BaseEstimator):
    """Sklearn-compatible feature transform with no dataset-dependent fitting."""

    def __init__(self, manifest_digest: str):
        self.manifest_digest = manifest_digest

    def fit(self, X, y=None):
        """No vocabulary, scaling or encoder weights are learned here."""
        return self

    def transform(self, X):
        """Preserve row order and return a copy to protect the shared feature cache."""
        texts = tuple(semantic_text(question) for question in X)
        return encoded_batch(str(project_root()), self.manifest_digest, texts).copy()


def build_v3(candidate: dict, manifest_digest: str, seed=42) -> Pipeline:
    """Fit lexical statistics inside each fold; combine unit-length feature blocks."""
    features = FrozenMiniLM(manifest_digest)
    weight = candidate["lexical_weight"]
    if weight:
        # Reuse the already reviewed lexical implementation without changing v2 code.
        specification = {
            "kind": "hybrid",
            "normalization": "safe_lemma",
            "word_range": [1, 2],
            "char_weight": 1.0,
        }
        lexical = make_pipeline_v2("linear_svc", specification, 1.0, None)["features"]
        features = Pipeline(
            [
                (
                    "union",
                    FeatureUnion(
                        [("semantic", features), ("lexical", lexical)],
                        transformer_weights={"semantic": 1.0, "lexical": weight},
                    ),
                ),
                ("normalize", Normalizer()),
            ]
        )
    parameters = {"C": candidate["C"], "class_weight": candidate["class_weight"]}
    name = candidate["model"]
    if name == "logistic_regression":
        classifier = LogisticRegression(**parameters, max_iter=10000, random_state=seed)
    elif name == "linear_svc":
        classifier = LinearSVC(**parameters, max_iter=30000, dual="auto", random_state=seed)
    elif name == "rbf_svc":
        classifier = SVC(**parameters, kernel="rbf", gamma="scale", probability=False)
    else:
        raise ValueError("Unknown v3 classifier.")
    return Pipeline([("features", features), ("classifier", classifier)])
