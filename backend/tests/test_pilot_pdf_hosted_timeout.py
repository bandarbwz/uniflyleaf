"""Exercise the hosted PDF deadline without making an external request."""

import signal
import subprocess
from types import SimpleNamespace

import pytest

from university_api import pilot_knowledge


@pytest.mark.parametrize("hosted,timeout", [(False, 8), (True, 95)])
def test_pdf_wall_clock_allows_host_cpu_throttling(monkeypatch, hosted, timeout):
    if hosted:
        monkeypatch.setenv("PILOT_HOSTED_ENABLED", "true")
    else:
        monkeypatch.delenv("PILOT_HOSTED_ENABLED", raising=False)

    def worker(cmd, **kwargs):
        assert cmd[1:3] == ["-I", "-B"]
        assert cmd[4:] == ["1000", "80"] + (["hosted"] if hosted else [])
        assert kwargs["timeout"] == timeout
        assert kwargs["check"] is True
        assert kwargs["env"] == {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
        return SimpleNamespace(stdout=b'[{"page":1,"text":"Indexed"}]')

    monkeypatch.setattr(pilot_knowledge.subprocess, "run", worker)
    assert pilot_knowledge.extract_pdf(
        b"%PDF-fixture", {"pdf_bytes": 1000, "pdf_pages": 80}
    ) == [{"page": 1, "text": "Indexed"}]


@pytest.mark.parametrize(
    "process_error,status,code",
    [
        (subprocess.TimeoutExpired(["worker"], 95), 503, "pdf_processing_timeout"),
        (subprocess.CalledProcessError(1, ["worker"]), 400, "invalid_pdf"),
        (subprocess.CalledProcessError(-signal.SIGXCPU, ["worker"]), 503, "pdf_processing_resource_limit"),
        (subprocess.CalledProcessError(-signal.SIGKILL, ["worker"]), 503, "pdf_processing_resource_limit"),
    ],
)
def test_pdf_timeout_does_not_look_like_a_malformed_file(monkeypatch, process_error, status, code):
    def fail(*_args, **_kwargs):
        raise process_error

    monkeypatch.setattr(pilot_knowledge.subprocess, "run", fail)
    with pytest.raises(pilot_knowledge.PilotError) as result:
        pilot_knowledge.extract_pdf(b"%PDF-fixture", {"pdf_bytes": 1000, "pdf_pages": 80})
    assert result.value.status == status
    assert result.value.code == code
