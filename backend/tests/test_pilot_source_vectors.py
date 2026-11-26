"""Numerical storage checks isolated from the native database fixtures."""

def test_private_numerical_features_recheck_identity_and_survive_restart(tmp_path):
    import sqlite3
    import numpy as np
    from university_api.pilot_source_vectors import PublishedSourceVectors

    tmp_path.chmod(0o700)
    calls = []
    def encode(texts):
        calls.extend(texts)
        return np.stack([np.full(384, len(text), dtype=float) for text in texts])

    cache = PublishedSourceVectors(tmp_path, "1" * 64)
    passages = [("a", "A current Monday policy"), ("b", "A current Friday policy")]
    expected = cache.vectors("city", passages, "model", encode)
    reloaded = PublishedSourceVectors(tmp_path, "1" * 64)
    actual = reloaded.vectors("city", passages, "model", encode)
    assert np.array_equal(expected, actual) and len(calls) == 2
    reloaded.vectors("city", passages[::-1], "model", encode)
    assert calls[-2:] == [item[1] for item in passages[::-1]]
    assert b"current Monday" not in cache.path.read_bytes()
    reloaded.vectors("different tenant", passages, "model", encode)
    reloaded.vectors("city", [("c", passages[0][1]), ("b", "revised Friday policy")], "model", encode)
    reloaded.vectors("city", passages[:1], "new model", encode)
    PublishedSourceVectors(tmp_path, "2" * 64).vectors("city", passages[:1], "model", encode)
    assert len(calls) == 10
    with sqlite3.connect(cache.path) as conn:
        conn.execute("update features set checksum=zeroblob(32)")
    assert np.array_equal(cache.vectors("city", passages, "model", encode), expected)
    assert len(calls) == 12

    # A locally reviewed draft may be encoded, but it cannot write or read the
    # durable numerical store until the caller supplies admitted published rows.
    from unittest.mock import patch
    from university_api import onnx_retrieval
    draft = [("draft-only", "An unpublished temporary draft")]
    def row_count():
        with sqlite3.connect(cache.path) as conn:
            return conn.execute("select count(*) from features").fetchone()[0]
    before = row_count()
    with patch.object(onnx_retrieval, "_published_vectors", cache), patch.object(onnx_retrieval, "query_vectors", encode):
        onnx_retrieval._owner_batch.cache_clear()
        try:
            onnx_retrieval.owner_source_vectors("city", draft)
            assert row_count() == before
            onnx_retrieval.owner_source_vectors("city", draft, published=True)
            assert row_count() == before + 1
        finally:
            onnx_retrieval._owner_batch.cache_clear()
