"""Linux OCR isolation and its unchanged authenticated suggestion contract."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
import pytest

from university_api import pilot_knowledge_ocr as ocr
from university_api import pilot_knowledge_ocr_linux as linux
from university_api.pilot_access import PilotError


def transparent_png():
    source = Image.new("RGBA", (2400, 480), (1, 2, 3, 0))
    out = BytesIO()
    source.save(out, format="PNG", icc_profile=b"synthetic metadata")
    return out.getvalue()


def select_linux(monkeypatch):
    monkeypatch.setenv("PILOT_LOCAL_OCR", "1")
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-must-not-be-exported")
    monkeypatch.setattr(ocr, "sys", SimpleNamespace(platform="linux", executable=sys.executable))
    monkeypatch.setattr(ocr, "system_ocr_tool", lambda path: True)


def test_linux_opt_in_and_system_packages_are_required(monkeypatch):
    select_linux(monkeypatch)
    assert ocr.local_ocr_available()
    assert ocr.prepare_isolated_worker(Path("/unused-linux-path"), build=True) is False
    monkeypatch.setattr(ocr, "system_ocr_tool", lambda path: path.name != "pdftoppm")
    assert not ocr.local_ocr_available()
    monkeypatch.delenv("PILOT_LOCAL_OCR")
    assert not ocr.local_ocr_available()


def test_linux_dispatch_keeps_source_on_stdin_and_omits_environment_secrets(monkeypatch):
    select_linux(monkeypatch)
    raw = transparent_png()

    class Worker:
        returncode = 0
        def __enter__(self):
            return self
        def __exit__(self, *_):
            pass
        def communicate(self, payload, *, timeout):
            assert payload == raw and timeout == 30
            return b'{"text":"English transcript"}', None

    def process(argv, **kw):
        assert argv == [sys.executable, "-I", "-B", str(ocr._LINUX_WORKER),
                        "image/png", "1", "fast-english"]
        assert kw["stdin"] == kw["stdout"] == subprocess.PIPE
        assert kw["stderr"] == subprocess.DEVNULL
        assert kw["start_new_session"] and kw["close_fds"]
        assert kw["env"] == {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
        return Worker()

    monkeypatch.setattr(ocr.subprocess, "Popen", process)
    assert ocr.recognize(raw, "image/png", 1, profile="fast-english") == "English transcript"


def test_linux_timeout_terminates_process_group_and_releases_slot(monkeypatch):
    select_linux(monkeypatch)
    signals = []
    reaped = []

    class Worker:
        pid = 821
        def __enter__(self):
            return self
        def __exit__(self, *_):
            pass
        def communicate(self, raw=None, *, timeout=None):
            if timeout == 30:
                raise subprocess.TimeoutExpired("worker", timeout, output=b"private test bytes")
            reaped.append(self.pid)
            return b"", None

    monkeypatch.setattr(ocr.subprocess, "Popen", lambda *_a, **_k: Worker())
    monkeypatch.setattr(ocr.os, "killpg", lambda *args: signals.append(args))
    for _ in range(2):
        with pytest.raises(PilotError) as error:
            ocr.recognize(b"synthetic data", "image/png", 1)
        assert error.value.code == "ocr_unavailable"
        assert "private test bytes" not in str(error.value)
    assert signals == [(821, ocr.signal.SIGKILL)] * 2 and reaped == [821, 821]


def test_image_normalization_bounds_drops_metadata_and_does_not_accept_wrong_format():
    png = transparent_png()
    with Image.open(BytesIO(linux._prepare_image(png, "PNG", 1600))) as result:
        assert result.size == (1600, 320)
        assert result.mode == "RGB" and result.getpixel((0, 0)) == (255, 255, 255)
        assert not result.info
    with pytest.raises(OSError):
        linux._prepare_image(png, "JPEG", 1600)
    large = BytesIO()
    Image.new("L", (4097, 2)).save(large, format="PNG")
    with pytest.raises(ValueError):
        linux._prepare_image(large.getvalue(), "PNG", 1600)


def test_pdf_uses_only_selected_physical_page_and_bounded_pipe(monkeypatch):
    def native(command, raw, cap, timeout):
        assert command == ["/usr/bin/pdftoppm", "-f", "4", "-l", "4", "-singlefile",
                           "-scale-to", "2400", "-hide-annotations", "-png", "-"]
        assert raw == b"private PDF fixture"
        assert cap == 16 * 1024 * 1024 and timeout == 12
        return b"PNG fixture"
    monkeypatch.setattr(linux, "_native", native)
    assert linux._rasterize(b"private PDF fixture", 4) == b"PNG fixture"


def test_offline_filter_failure_reads_no_document_and_exposes_no_diagnostic(monkeypatch):
    def denied():
        raise RuntimeError("private worker error")

    def unexpected(*_args, **_kwargs):
        pytest.fail("Local assets must not be touched without a process filter")

    out = BytesIO()
    monkeypatch.setattr(linux, "sys", SimpleNamespace(
        argv=["worker", "image/png", "1"], stdin=SimpleNamespace(buffer=SimpleNamespace(read=unexpected)),
        stdout=SimpleNamespace(buffer=out),
    ))
    monkeypatch.setattr(linux, "_restrict", denied)
    monkeypatch.setattr(linux, "system_ocr_tool", lambda _: True)
    monkeypatch.setattr(linux, "_native", unexpected)
    assert linux.main() == 1 and not out.getvalue()


def test_worker_pdf_sequence_hides_original_from_ocr_executable(monkeypatch):
    source = b"%PDF- authorized one-page request"
    out = BytesIO()
    order = []
    raster = transparent_png()
    monkeypatch.setattr(linux, "sys", SimpleNamespace(
        argv=["worker", "application/pdf", "4"], stdin=SimpleNamespace(buffer=BytesIO(source)),
        stdout=SimpleNamespace(buffer=out),
    ))
    monkeypatch.setattr(linux, "system_ocr_tool", lambda _: True)
    monkeypatch.setattr(linux, "_restrict", lambda: order.append("seccomp"))

    def native(command, raw, cap, timeout):
        order.append(Path(command[0]).name)
        if command[0] == "/usr/bin/pdftoppm":
            assert raw == source and command[command.index("-f") + 1] == "4"
            return raster
        assert command == ["/usr/bin/tesseract", "stdin", "stdout", "-l", "eng", "--psm", "3"]
        assert raw != source and cap == linux._MAX_TEXT * 4 and timeout == 14
        with Image.open(BytesIO(raw)) as normalized:
            assert normalized.mode == "RGB" and not normalized.info
        return b"  Student Services  \n"

    monkeypatch.setattr(linux, "_native", native)
    assert linux.main() == 0
    assert order == ["seccomp", "pdftoppm", "tesseract"]
    assert json.loads(out.getvalue()) == {"text": "Student Services"}


@pytest.mark.skipif(sys.platform != "linux", reason="Needs the Linux kernel and libseccomp2")
def test_native_linux_network_syscall_filter():
    # Fresh process because the Linux filter is irreversible within a process.
    probe = r"""
import errno
import runpy
import socket
import sys
ns = runpy.run_path(sys.argv[1])
ns["_restrict"]()
for action in (socket.socket, socket.socketpair):
    try:
        action()
    except OSError as error:
        assert error.errno == errno.EPERM, error
    else:
        raise RuntimeError("Network syscall escaped the filter")
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", probe, str(ocr._LINUX_WORKER)],
                   env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                   check=True, timeout=10)


@pytest.mark.skipif(
    sys.platform != "linux" or not all(linux.system_ocr_tool(p) for p in (linux._TESSERACT, linux._PDFTOPPM)),
    reason="Needs Linux, Tesseract (eng), Poppler, and libseccomp2",
)
def test_native_english_image_and_scanned_pdf(monkeypatch):
    monkeypatch.setenv("PILOT_LOCAL_OCR", "1")
    source = Image.new("RGB", (900, 250), "white")
    ImageDraw.Draw(source).text((35, 70), "LAB HOURS MONDAY", fill="black", font=ImageFont.load_default(size=56))
    image = BytesIO()
    source.save(image, format="PNG")
    scanned_page = BytesIO()
    source.save(scanned_page, format="PDF")
    document = BytesIO()
    pdf = PdfWriter()
    pdf.add_blank_page(width=900, height=250)
    pdf.append(BytesIO(scanned_page.getvalue()))
    pdf.write(document)
    assert "LAB HOURS MONDAY" in ocr.recognize(image.getvalue(), "image/png", 1)
    assert "LAB HOURS MONDAY" in ocr.recognize(document.getvalue(), "application/pdf", 2)
