"""Check evaluation integrity and instrumentation without calling an external service."""

import hashlib
import importlib.util
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest
from university_api.groq_client import GroqClient

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("baseline_capture", ROOT / "work/evaluate-conversation-baseline.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_archive_preserves_snapshot_independently_of_future_runtime():
    manifest = json.loads((module.BASE / "manifest.json").read_text())
    assert module.digest(module.BASE / "source.zip") == manifest["archive_sha256"]
    with zipfile.ZipFile(module.BASE / "source.zip") as archive:
        for name, expected in manifest["files"].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == expected


def test_changed_source_is_rejected(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "source.zip").write_bytes(b"archive")
    source = tmp_path / "runtime.py"
    source.write_text("original")
    (base / "manifest.json").write_text(json.dumps({
        "archive_sha256": hashlib.sha256(b"archive").hexdigest(),
        "files": {"runtime.py": module.digest(source)},
    }))
    source.write_text("changed")
    with pytest.raises(ValueError, match="Baseline changed"):
        module.verify_baseline(tmp_path, base)


def test_live_trace_captures_usage_not_key(monkeypatch):
    secret = "gsk_baselinefixture"
    monkeypatch.setenv("GROQ_API_KEY", secret)
    inner = GroqClient()
    inner.opener = Mock()
    inner.opener.open.return_value = io.BytesIO(json.dumps({
        "choices": [{"finish_reason":"stop", "message":{"content":"{}"}}],
        "usage": {"prompt_tokens":25, "completion_tokens":5, "total_tokens":30},
    }).encode())
    client = module.TraceClient(inner)
    assert client.complete([{"role":"user","content":"test"}]) == "{}"
    assert client.events[0]["network_requests"] == 1
    assert client.events[0]["usage"]["total_tokens"] == 30
    assert secret not in json.dumps(client.events)
    assert "Authorization" not in json.dumps(client.events)


def test_suite_covers_sections_and_context_behaviors():
    fixture = json.loads(module.FIXTURE.read_text())
    assert len(fixture["cases"]) == 30
    assert sum(len(c["turns"]) for c in fixture["cases"]) == 50
    assert {"academic", "finance", "disciplinary", "hostel", "declaration", "boundary"} <= {
        c["section"] for c in fixture["cases"]}
    assert {"failure_correction", "topic_switch", "no_context_short_reply"} <= {
        c["id"] for c in fixture["cases"]}


def test_atomic_checkpoint(tmp_path):
    path = tmp_path / "result.json"
    module.save(path, {"status":"pending", "rows":[]})
    assert json.loads(path.read_text())["status"] == "pending"
    assert not path.with_suffix(".tmp").exists()
