"""Isolated, offline Linux OCR subprocess. It receives one authorized source on stdin."""

import ctypes
import errno
from io import BytesIO
import json
import os
from pathlib import Path
import resource
import stat
import subprocess
import sys
from tempfile import TemporaryFile

_MIB = 1024 * 1024
_MAX_TEXT = 16_000
_MAX_RENDER = 16 * _MIB
_TESSERACT = Path("/usr/bin/tesseract")
_PDFTOPPM = Path("/usr/bin/pdftoppm")
_PROCESS_ENV = {
    "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
    "OMP_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1",
}


def system_ocr_tool(path):
    """Only use an executable supplied by the operating system."""
    try:
        resolved = path.resolve(strict=True)
        info = resolved.stat()
        return (resolved.parent == Path("/usr/bin") and stat.S_ISREG(info.st_mode) and info.st_uid == 0
                and not info.st_mode & 0o022 and os.access(resolved, os.X_OK))
    except OSError:
        return False


def _restrict():
    """Close network syscalls before parsing input, including in native child tools."""
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
    resource.setrlimit(resource.RLIMIT_AS, (640 * _MIB, 640 * _MIB))
    resource.setrlimit(resource.RLIMIT_FSIZE, (_MAX_RENDER, _MAX_RENDER))
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_rule_add.restype = ctypes.c_int
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_load.restype = ctypes.c_int
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.restype = None
    context = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError("Unable to isolate local OCR.")
    deny = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO(EPERM)
    try:
        # Import libraries before accepting content only after inherited child
        # processes have been fenced. Deny io_uring as an alternate socket path.
        for name in (b"socket", b"socketpair", b"connect", b"bind", b"listen",
                     b"accept", b"accept4", b"sendto", b"sendmsg", b"recvfrom",
                     b"recvmsg", b"sendmmsg", b"recvmmsg", b"socketcall", b"io_uring_setup"):
            call = lib.seccomp_syscall_resolve_name(name)
            if call < 0:
                if name in (b"socket", b"socketpair", b"io_uring_setup"):
                    raise RuntimeError("Unable to isolate local OCR.")
                # These compatibility syscalls do not exist on every architecture.
                continue
            if lib.seccomp_rule_add(context, deny, call, 0):
                raise RuntimeError("Unable to isolate local OCR.")
        if lib.seccomp_load(context):
            raise RuntimeError("Unable to isolate local OCR.")
    finally:
        lib.seccomp_release(context)


def _native(command, raw, max_output, timeout):
    # Unlinked output file plus RLIMIT_FSIZE bounds native output before capture.
    # Original bytes go through stdin, never argv, the environment or a named file.
    with TemporaryFile(mode="w+b") as output:
        subprocess.run(command, input=raw, stdout=output, stderr=subprocess.DEVNULL,
                       check=True, timeout=timeout, env=_PROCESS_ENV, close_fds=True)
        output.seek(0)
        data = output.read(max_output + 1)
    if len(data) > max_output:
        raise ValueError("Local OCR output is too large.")
    return data


def _rasterize(raw, page):
    command = [str(_PDFTOPPM), "-f", str(page), "-l", str(page), "-singlefile",
               "-scale-to", "2400", "-hide-annotations", "-png", "-"]
    return _native(command, raw, _MAX_RENDER, 12)


def _prepare_image(raw, format_name, limit):
    from PIL import Image, ImageOps

    try:
        with Image.open(BytesIO(raw), formats=[format_name]) as source:
            width, height = source.size
            if (not 1 <= width <= 4096 or not 1 <= height <= 4096 or width * height > 12_000_000
                    or getattr(source, "n_frames", 1) != 1):
                raise ValueError("Unsupported local OCR image.")
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            # Strip metadata and replace transparency with a white document background.
            normalized = Image.new("RGB", image.size, "white")
            normalized.paste(image, mask=image.getchannel("A"))
            buffer = BytesIO()
            normalized.save(buffer, format="PNG")
            return buffer.getvalue()
    except Image.DecompressionBombError:
        raise ValueError("Unsupported local OCR image.") from None


def main():
    args = sys.argv[1:]
    try:
        if len(args) not in (2, 3):
            return 2
        mime, physical_page = args[:2]
        page = int(physical_page)
        pdf = mime == "application/pdf"
        fast = len(args) == 3
        if (mime not in ("image/png", "image/jpeg", "application/pdf")
                or not 1 <= page <= (400 if pdf else 1)
                or fast and (pdf or args[2] != "fast-english")
                or not system_ocr_tool(_TESSERACT)
                or pdf and not system_ocr_tool(_PDFTOPPM)):
            return 2
        _restrict()
        max_input = (20 if pdf else 2) * _MIB
        raw = sys.stdin.buffer.read(max_input + 1)
        if not 8 <= len(raw) <= max_input or pdf and not raw.startswith(b"%PDF-"):
            return 2
        if pdf:
            raw = _rasterize(raw, page)
        image = _prepare_image(raw, "PNG" if mime != "image/jpeg" else "JPEG", 1600 if fast else 2600)
        text = _native([str(_TESSERACT), "stdin", "stdout", "-l", "eng", "--psm", "11" if fast else "3"],
                       image, _MAX_TEXT * 4, 14).decode("utf-8").strip()
        if len(text) > _MAX_TEXT or "\x00" in text:
            return 2
        sys.stdout.buffer.write(json.dumps({"text": text}, ensure_ascii=False).encode("utf-8"))
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        # Native tool errors and document content do not belong in logs.
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
