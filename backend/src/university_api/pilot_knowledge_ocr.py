"""Opt-in local OCR through macOS Vision or an offline Linux worker."""

import hashlib
import json
import re
import signal
import stat
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from university_api.pilot_access import PilotError
from university_api.pilot_knowledge_ocr_linux import system_ocr_tool

MAX_OCR_TEXT = 16_000
MAX_BYTES = 20 * 1024 * 1024
MAX_IMAGE = 2 * 1024 * 1024
OCR_SLOTS = BoundedSemaphore(1)
_ENGINE = Path(__file__).with_name("pilot_knowledge_ocr.swift")
_LINUX_WORKER = Path(__file__).with_name("pilot_knowledge_ocr_linux.py")
_TESSERACT = Path("/usr/bin/tesseract")
_PDFTOPPM = Path("/usr/bin/pdftoppm")
_SWIFT = Path("/usr/bin/swift")
_SWIFTC = Path("/usr/bin/swiftc")
_PRIVATE_MODE = 0o700
_WORKER_LIMIT = 16 * 1024 * 1024
_PROCESS_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
_prebuilt: tuple[Path, str, str] | None = None


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _private_dir(path: Path) -> None:
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != _PRIVATE_MODE
            or info.st_uid != os.getuid() or path.resolve() != path):
        raise ValueError("untrusted local OCR directory")


def _owner_file(path: Path, permissions: int, limit: int) -> bytes:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        stamp = os.fstat(stream.fileno())
        if (not stat.S_ISREG(stamp.st_mode) or stamp.st_uid != os.getuid()
                or stat.S_IMODE(stamp.st_mode) != permissions or not 0 < stamp.st_size <= limit):
            raise ValueError("untrusted local OCR artifact")
        raw = stream.read(limit + 1)
        if len(raw) != stamp.st_size:
            raise ValueError("changed local OCR artifact")
        return raw


def _source_sha() -> str:
    data = _ENGINE.read_bytes()
    if len(data) > 100_000:
        raise ValueError("unexpected OCR source")
    return _sha(data)


def _worker_path(bundle: Path, source: str, recorded_binary: str | None = None) -> tuple[Path, str]:
    _private_dir(bundle.parent)
    _private_dir(bundle)
    metadata = json.loads(_owner_file(bundle / "provenance.json", 0o600, 4096))
    if (not isinstance(metadata, dict) or set(metadata) != {"source", "binary"} or metadata["source"] != source
            or (recorded_binary is not None and metadata["binary"] != recorded_binary)):
        raise ValueError("local OCR source changed")
    binary = bundle / "worker"
    actual = _sha(_owner_file(binary, 0o700, _WORKER_LIMIT))
    if actual != metadata["binary"]:
        raise ValueError("local OCR binary changed")
    return binary, actual


def _compile_private(source: Path, binary: Path, cache: Path) -> None:
    command = [str(_SWIFTC), "-Onone", "-j", "1", "-module-cache-path", str(cache),
               str(source), "-o", str(binary)]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True, env=_PROCESS_ENV) as worker:
        try:
            status = worker.wait(timeout=420)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(worker.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            worker.wait(timeout=5)
            raise
        if status:
            raise subprocess.CalledProcessError(status, command)


def prepare_isolated_worker(state: Path, *, build: bool = False) -> bool:
    """Attach a verified worker; only the explicit offline preparer may compile."""
    global _prebuilt
    _prebuilt = None
    if _linux_selected() or not local_ocr_available() or (build and not _SWIFTC.is_file()):
        return False
    try:
        if state.parent != Path("/private/tmp") or not re.fullmatch(r"uniflyleaf-owner-run-[a-z0-9]+", state.name):
            raise ValueError("untrusted local OCR state")
        _private_dir(state)
        source = _source_sha()
        bundle = state / ("ocr-" + source)
        if not os.path.lexists(bundle):
            if not build:
                return False
            cache = state / "ocr-compiler-cache"
            cache.mkdir(mode=0o700, exist_ok=True)
            _private_dir(cache)
            with TemporaryDirectory(prefix=".ocr-build-", dir=state) as scratch:
                staged = Path(scratch) / "verified-worker"
                staged.mkdir(mode=0o700)
                binary = staged / "worker"
                compile_source = Path(scratch) / "PilotKnowledgeOCR.swift"
                source_bytes = _ENGINE.read_bytes()
                if _sha(source_bytes) != source:
                    raise ValueError("local OCR source changed before compile")
                # The installed compiler need only read private scratch, not the protected Documents folder.
                compile_source.write_bytes(source_bytes)
                compile_source.chmod(0o600)
                _compile_private(compile_source, binary, cache)
                binary.chmod(0o700)
                if _source_sha() != source or _sha(_owner_file(compile_source, 0o600, 100_000)) != source:
                    raise ValueError("local OCR source changed during compile")
                attestation = {"source": source, "binary": _sha(_owner_file(binary, 0o700, _WORKER_LIMIT))}
                fd = os.open(staged / "provenance.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "w", encoding="ascii") as stream:
                    json.dump(attestation, stream)
                _worker_path(staged, source)
                staged.rename(bundle)
        binary, fingerprint = _worker_path(bundle, source)
        _prebuilt = (binary, source, fingerprint)
        return True
    except (OSError, ValueError, subprocess.SubprocessError):
        _prebuilt = None
        return False


def _prepared_command(mime: str, page: int) -> list[str] | None:
    if _prebuilt is None:
        return None
    binary, source, fingerprint = _prebuilt
    if _source_sha() != source:
        raise ValueError("local OCR source changed")
    _worker_path(binary.parent, source, fingerprint)
    return [str(binary), mime, str(page)]


def _linux_selected() -> bool:
    return sys.platform == "linux" and os.getenv("PILOT_LOCAL_OCR") == "1"


def local_ocr_available() -> bool:
    if _linux_selected():
        return _LINUX_WORKER.is_file() and system_ocr_tool(_TESSERACT) and system_ocr_tool(_PDFTOPPM)
    return sys.platform == "darwin" and os.getenv("PILOT_LOCAL_OCR") == "1" and _SWIFT.is_file()


def _run_linux(raw: bytes, mime: str, page: int, profile: str | None) -> bytes:
    argv = [sys.executable, "-I", "-B", str(_LINUX_WORKER), mime, str(page)]
    if profile is not None:
        argv.append(profile)
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          start_new_session=True, env=_PROCESS_ENV, close_fds=True) as worker:
        try:
            out, _ = worker.communicate(raw, timeout=30)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(worker.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            worker.communicate()
            raise
        if worker.returncode:
            raise subprocess.CalledProcessError(worker.returncode, argv)
        return out


def recognize(raw: bytes, mime: str, page: int, *, profile: str | None = None) -> str:
    if not local_ocr_available():
        raise PilotError(503, "ocr_unavailable", "Local OCR is unavailable. Compare the original and enter verified text manually.")
    if (mime not in {"application/pdf", "image/png", "image/jpeg"} or type(page) is not int
        or (profile is not None and (profile != "fast-english" or mime == "application/pdf"))
        or not 1 <= page <= (400 if mime == "application/pdf" else 1)
        or not isinstance(raw, bytes) or not 8 <= len(raw) <= (MAX_BYTES if mime == "application/pdf" else MAX_IMAGE)):
        raise PilotError(400, "invalid_input", "Choose a valid source page for local OCR.")
    if not OCR_SLOTS.acquire(blocking=False):
        raise PilotError(503, "ocr_busy", "Local OCR is busy. Try again.")
    try:
        def run(command):
            return subprocess.run(command + ([profile] if profile else []), input=raw, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL,
                                  timeout=30, check=True, env=_PROCESS_ENV).stdout

        try:
            if _linux_selected():
                out = _run_linux(raw, mime, page, profile)
            else:
                command = _prepared_command(mime, page)
                if command is not None:
                    out = run(command)
                else:
                    with TemporaryDirectory(prefix="uniflyleaf-ocr-") as cache:
                        out = run([str(_SWIFT), "-module-cache-path", cache, str(_ENGINE), mime, str(page)])
        except (OSError, ValueError, subprocess.SubprocessError):
            raise PilotError(503, "ocr_unavailable", "Local OCR could not process this page. Review the original manually.") from None
        try:
            if len(out) > 98_304:
                raise ValueError()
            data = json.loads(out)
            if not isinstance(data, dict) or set(data) != {"text"} or not isinstance(data["text"], str):
                raise ValueError()
            text = data["text"].strip()
            if not 1 <= len(text) <= MAX_OCR_TEXT or "\x00" in text:
                raise ValueError()
            return text
        except (UnicodeDecodeError, ValueError):
            raise PilotError(422, "ocr_empty", "No reviewable local OCR text was produced. Review the original manually.") from None
    finally:
        OCR_SLOTS.release()
