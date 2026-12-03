"""CPU-only quantized inference for the hybrid handbook search."""

from university_api.stage_timing import stage

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from threading import RLock

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

# Render's 512 MiB limit is shared by chat and Knowledge Base. Keep native
# inference and pooling from allocating activation buffers simultaneously.
_MODEL_WORK = RLock()
ROOT = Path(__file__).resolve().parents[3]
MODELS = {
    "encoder": ("minilm-v3", 256, "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"),
    "reranker": ("reranker-v1", 512, "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9"),
}


def verify(path, expected):
    # Stream checksums so verifying the model does not allocate another model-sized buffer.
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Checksum mismatch for {path.name}.")


@lru_cache(maxsize=2)
@stage("model_load")
def model(name):
    manifest_name, limit, digest = MODELS[name]
    manifest = json.loads((ROOT / "configs" / (manifest_name + ".json")).read_text())
    tokenizer_path = Path(manifest["local_path"]) / "tokenizer.json"
    verify(ROOT / tokenizer_path, manifest["files"][str(tokenizer_path)])
    tokenizer = Tokenizer.from_file(str(ROOT / tokenizer_path))
    tokenizer.enable_truncation(max_length=limit)
    tokenizer.enable_padding()
    path = ROOT / ".cache/handbook-onnx" / (name + ".onnx")
    verify(path, digest)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
    return tokenizer, session


def infer(name, texts):
    with _MODEL_WORK:
        tokenizer, session = model(name)
        batch = tokenizer.encode_batch(texts)
        inputs = {
            field: np.array([getattr(row, attribute) for row in batch], dtype=np.int64)
            for field, attribute in (
                ("input_ids", "ids"), ("attention_mask", "attention_mask"), ("token_type_ids", "type_ids")
            )
        }
        return session.run(None, inputs)[0], inputs["attention_mask"]


def query_vectors(queries):
    with _MODEL_WORK:
        # Preserve the 250-wordpiece limit and mean pooling. The ONNX output
        # is owned by this request, so mask it in place to avoid a second full
        # hidden-state tensor at peak memory.
        tokenizer, _ = model("encoder")
        bounded = [
            tokenizer.decode(tokenizer.encode(q, add_special_tokens=False).ids[:250])
            for q in queries
        ]
        hidden, mask = infer("encoder", bounded)
        np.multiply(hidden, mask[:, :, None], out=hidden, casting="unsafe")
        pooled = hidden.sum(axis=1, dtype=np.float64) / mask.sum(axis=1)[:, None]
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)


@lru_cache(maxsize=1024)
def _owner_batch(tenant, passages):
    # Called only with freshly authorized in-memory source text. The tenant,
    # immutable chunk IDs and exact text bind numerical features to this run.
    values = query_vectors([text for _, text in passages])
    values.setflags(write=False)
    return values


_published_vectors = None


def configure_published_vectors(state, instance):
    from university_api.pilot_source_vectors import PublishedSourceVectors
    global _published_vectors
    _published_vectors = PublishedSourceVectors(state, instance)


def owner_source_vectors(tenant, passages, *, published=False):
    if not tenant or not passages:
        raise ValueError("An admitted university source is required.")
    if published and _published_vectors is not None:
        return _published_vectors.vectors(tenant, passages, MODELS["encoder"][2], query_vectors)
    return np.concatenate([_owner_batch(tenant, tuple(passages[i:i + 8]))
                           for i in range(0, len(passages), 8)])


def publication_vectors(tenant, passages):
    """Use the same pinned model with a lower peak for editorial work only."""
    if not tenant or not passages:
        raise ValueError("An admitted university source is required.")
    # Separate cache keys from the existing tuned 8-item student batches.
    return np.concatenate([_owner_batch(tenant, tuple(passages[i:i + 2]))
                           for i in range(0, len(passages), 2)])


def pair_scores(pairs):
    # Keep the original batches and padding. The dynamically quantized
    # cross-encoder can give a pair different scores with different neighbors.
    # Only reuse a whole identical batch within the same request, while
    # returning a score for every occurrence in original order.
    ranked_batches = {}
    result = []
    for i in range(0, len(pairs), 4):
        batch = pairs[i:i + 4]
        key = tuple(tuple(pair) if isinstance(pair, list) else pair for pair in batch)
        if key not in ranked_batches:
            ranked_batches[key] = infer("reranker", batch)[0].reshape(-1)
        result.append(ranked_batches[key])
    return np.concatenate(result)
