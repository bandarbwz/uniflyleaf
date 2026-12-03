"""Verify executable provenance and bounds before private OCR input can reach a worker."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from university_api import pilot_knowledge_ocr as ocr
from university_api.pilot_access import PilotError


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    source = tmp_path / "worker.swift"
    source.write_bytes(b"shipped synthetic OCR source")
    bundle = tmp_path / "trusted-candidate"
    bundle.mkdir(mode=0o700)
    worker = bundle / "worker"
    worker.write_bytes(b"compiled synthetic OCR worker")
    worker.chmod(0o700)
    attestation = {"source": ocr._sha(source.read_bytes()), "binary": ocr._sha(worker.read_bytes())}
    record = bundle / "provenance.json"
    record.write_text(json.dumps(attestation))
    record.chmod(0o600)
    monkeypatch.setattr(ocr, "_ENGINE", source)
    monkeypatch.setattr(ocr, "_prebuilt", (worker, attestation["source"], attestation["binary"]))
    monkeypatch.setattr(ocr, "local_ocr_available", lambda: True)
    return worker, source, record


def test_prebuilt_ocr_runs_without_compilation_and_keeps_runtime_limits(prepared, monkeypatch):
    worker, _, _ = prepared
    def process(argv, **kwargs):
        assert argv == [str(worker), "image/jpeg", "1"]
        assert kwargs["input"] == b"private synthetic input"
        assert kwargs["timeout"] == 30 and kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["env"] == {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
        return SimpleNamespace(stdout=b'{"text":"bounded fixture"}')
    monkeypatch.setattr(ocr.subprocess, "run", process)
    assert ocr.recognize(b"private synthetic input", "image/jpeg", 1) == "bounded fixture"


@pytest.mark.parametrize("tamper", ["bytes", "mode", "source", "record", "link"])
def test_changing_an_ocr_artifact_never_executes_it(prepared, monkeypatch, tamper):
    worker, source, record = prepared
    if tamper == "bytes":
        worker.write_bytes(b"untrusted replacement")
    elif tamper == "mode":
        worker.chmod(0o755)
    elif tamper == "source":
        source.write_bytes(b"new unreviewed Swift source")
    elif tamper == "record":
        record.write_text('{"source":"bad","binary":"bad"}')
    elif tamper == "link":
        worker.unlink()
        worker.symlink_to(source)
    monkeypatch.setattr(ocr.subprocess, "run", lambda *a, **k: pytest.fail("tampered worker must not execute"))
    with pytest.raises(PilotError) as exc:
        ocr.recognize(b"private synthetic input", "image/jpeg", 1)
    assert exc.value.code == "ocr_unavailable"



def test_english_fast_profile_is_explicit_bounded_and_image_only(prepared, monkeypatch):
    worker, _, _ = prepared
    def process(argv, **kwargs):
        assert argv == [str(worker), "image/jpeg", "1", "fast-english"]
        assert kwargs["timeout"] == 30
        return SimpleNamespace(stdout=b'{"text":"English poster figure"}')
    monkeypatch.setattr(ocr.subprocess, "run", process)
    assert ocr.recognize(b"private synthetic poster", "image/jpeg", 1, profile="fast-english") == "English poster figure"
    for mime, profile in [("application/pdf","fast-english"),("image/jpeg","unknown")]:
        with pytest.raises(PilotError) as exc:
            ocr.recognize(b"private synthetic poster", mime, 1, profile=profile)
        assert exc.value.code == "invalid_input"


def test_launcher_without_artifact_never_compiles(monkeypatch):
    from pathlib import Path
    from uuid import uuid4

    directory = Path("/private/tmp") / ("uniflyleaf-owner-run-" + uuid4().hex)
    directory.mkdir(mode=0o700)
    try:
        monkeypatch.setattr(ocr, "local_ocr_available", lambda: True)
        monkeypatch.setattr(ocr.subprocess, "run", lambda *a, **k: pytest.fail("startup must only attach"))
        assert ocr.prepare_isolated_worker(directory) is False
        assert list(directory.iterdir()) == []
    finally:
        directory.rmdir()


@pytest.mark.parametrize("after", ["readonly", "stale", "current"])
def test_fast_proposal_revalidates_current_university_editor_and_draft(monkeypatch, after):
    from base64 import b64encode
    from university_api import pilot_knowledge

    reads = []
    checks = 0
    raw = b"private synthetic original"

    def rpc(name, university, **params):
        nonlocal checks
        assert university == "synthetic-tenant"
        reads.append(name)
        if name == "pilot_knowledge_access":
            checks += 1
            return {"can_write": checks == 1 or after != "readonly"}
        if name == "pilot_knowledge_record":
            assert params.get("p_id") == "synthetic-draft"
            return {"status":"draft" if checks == 1 or after != "stale" else "published","revision":4,
                    "kind":"image","mime":"image/jpeg"}
        if name == "pilot_knowledge_file":
            assert params.get("p_id") == "synthetic-draft"
            return {"mime":"image/jpeg","original":b64encode(raw).decode()}
        pytest.fail("suggestion must not persist or publish any material")

    def worker(data, mime, page, **profile):
        assert (data,mime,page,profile) == (raw,"image/jpeg",1,{"profile":"fast-english"})
        return "Untrusted suggested text"

    monkeypatch.setattr(pilot_knowledge, "local_ocr_available", lambda: True)
    monkeypatch.setattr(pilot_knowledge, "recognize", worker)
    store = SimpleNamespace(university="synthetic-tenant", rpc=rpc)
    body = {"revision":4,"page":1,"profile":"fast-english"}
    if after == "current":
        assert pilot_knowledge.knowledge_ocr(store,"synthetic-draft","ocr-suggestion",body) == {
            "revision":4,"page":1,"requires_review":True,"text":"Untrusted suggested text",
        }
    else:
        with pytest.raises(PilotError) as exc:
            pilot_knowledge.knowledge_ocr(store,"synthetic-draft","ocr-suggestion",body)
        assert exc.value.code == ("forbidden" if after == "readonly" else "knowledge_changed")
        assert "Untrusted suggested text" not in str(exc.value)
    assert reads[:3] == ["pilot_knowledge_access","pilot_knowledge_record","pilot_knowledge_file"]



@pytest.mark.parametrize("changed", [False, True])
def test_offline_prepare_checks_exact_copy_before_and_after_compilation(tmp_path, monkeypatch, changed):
    from pathlib import Path
    from shutil import rmtree
    from uuid import uuid4

    directory = Path("/private/tmp") / ("uniflyleaf-owner-run-" + uuid4().hex)
    directory.mkdir(mode=0o700)
    actual_source = tmp_path / "shipped.swift"
    source_bytes = b"exact shipped source"
    actual_source.write_bytes(source_bytes)
    compiler = tmp_path / "swiftc"
    compiler.touch()
    monkeypatch.setattr(ocr, "local_ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "_ENGINE", actual_source)
    monkeypatch.setattr(ocr, "_SWIFTC", compiler)
    monkeypatch.setattr(ocr, "_prebuilt", None)

    def checked_compile(copied, output, cache):
        assert copied != actual_source and copied.is_relative_to(directory)
        assert cache.is_relative_to(directory)
        assert ocr._owner_file(copied, 0o600, 1024) == source_bytes
        output.write_bytes(b"compiled image recognizer")
        if changed:
            actual_source.write_bytes(b"modified source during compilation")

    monkeypatch.setattr(ocr, "_compile_private", checked_compile)
    try:
        assert ocr.prepare_isolated_worker(directory, build=True) is not changed
        if changed:
            assert ocr._prebuilt is None
            assert not (directory / ("ocr-" + ocr._sha(source_bytes))).exists()
        else:
            assert ocr.prepare_isolated_worker(directory) is True
            assert ocr._prepared_command("image/jpeg", 1)[0].startswith(str(directory))
    finally:
        rmtree(directory)
