"""Protect exact ONNX reranker batching semantics without loading user sources."""

import numpy as np

from university_api import onnx_retrieval


def test_only_a_whole_exact_batch_reuses_scores_and_output_preserves_all_occurrences(monkeypatch):
    calls = []

    def score(name, batch):
        assert name == "reranker"
        calls.append(tuple(tuple(pair) for pair in batch))
        # A pair may score differently in different batches, as with ONNX
        # dynamic quantization. Distinguish attempted calls instead of keys.
        start = (len(calls) - 1) * 10
        outputs = np.arange(start, start + len(batch), dtype=np.float32)
        return outputs.reshape(-1, 1), None

    monkeypatch.setattr(onnx_retrieval, "infer", score)
    left = [("synthetic", letter) for letter in "abcd"]
    reordered = [left[1], left[0], *left[2:]]
    pairs = left + reordered + left + left[:2]
    values = onnx_retrieval.pair_scores(pairs)
    assert calls == [tuple(left), tuple(reordered), tuple(left[:2])]
    assert values.tolist() == [0, 1, 2, 3, 10, 11, 12, 13, 0, 1, 2, 3, 20, 21]
    assert len(pairs) == len(values)


def test_list_pairs_can_reuse_batches_but_not_across_calls_or_text_variants(monkeypatch):
    calls = []
    def score(name, batch):
        calls.append(batch)
        return np.zeros((len(batch), 1), dtype=np.float32), None

    monkeypatch.setattr(onnx_retrieval, "infer", score)
    first = [["invented question", word] for word in ("Upper", "two", "three", "four")]
    variant = [["invented question", word] for word in ("upper", "two", "three", "four")]
    pairs = first + variant + first
    assert len(onnx_retrieval.pair_scores(pairs)) == 12
    assert calls == [first, variant]
    assert len(onnx_retrieval.pair_scores(pairs)) == 12
    assert calls == [first, variant, first, variant]
