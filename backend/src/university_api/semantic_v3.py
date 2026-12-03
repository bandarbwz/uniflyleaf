"""Local-only sentence retrieval; the frozen assessed classifier is never modified."""

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
LOCK = Lock()


def digest(path):
    """Hash resources before loading locally trusted model files."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@lru_cache(maxsize=1)
def encoder():
    """Verify the already installed pinned model; never download at request time."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    import torch
    from sentence_transformers import SentenceTransformer

    manifest = json.loads((ROOT / "configs/minilm-v3.json").read_text())
    if manifest["revision"] != "1110a243fdf4706b3f48f1d95db1a4f5529b4d41":
        raise RuntimeError("Unapproved semantic model revision.")
    for name, expected in manifest["files"].items():
        if digest(ROOT / name) != expected:
            raise RuntimeError("Semantic model checksum mismatch.")
    torch.set_num_threads(2)
    model = SentenceTransformer(
        str(ROOT / manifest["local_path"]),
        device="cpu",
        local_files_only=True,
        trust_remote_code=False,
        model_kwargs={"use_safetensors": True},
    )
    model.eval()
    return model


def encode(texts):
    """Bound input lengths, serialize inference, and retain no user-question cache."""
    with LOCK:
        model = encoder()
        lengths = model.tokenizer(list(texts), truncation=False, padding=False)["input_ids"]
        if any(len(row) > model.max_seq_length for row in lengths):
            raise ValueError("Please shorten the question to at most 256 wordpieces.")
        result = model.encode(
            list(texts),
            batch_size=32,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
    if result.shape != (len(texts), 384) or not np.isfinite(result).all():
        raise RuntimeError("Invalid semantic output.")
    return result
