#!/usr/bin/env python3
"""Serve only the local City demo and allowlisted originals, without a production API proxy."""

import argparse
import json
import re
import subprocess
import tempfile
from http.client import HTTPConnection
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DEFAULT_PDF = WEB / "chat/node_modules/pdfjs-dist/build"
VERIFIED_IMAGE_COPIES = {
    "foit-add-drop.jpeg": "FOIT_add_drop_subject_request.png",
    "foit-heads-of-programme.jpeg": "FOIT_HOP_contacts.png",
}
ORIGINALS = (
    ("city-local.pdf", "130_CITYU_LOCAL_STUDENT_HANDBOOK.pdf", "CityU Local Student Handbook", "PDF handbook", ""),
    ("city-international.pdf", "131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf", "CityU International Student Handbook", "PDF handbook", ""),
    ("examination-rechecking.jpeg", "WhatsApp Image 2026-10-01 at 18.08.15.jpeg", "Examination Marks and Rechecking", "Image / poster",
     "If you believe there is an issue with your marks, follow the official procedure through the Examination Unit and apply for rechecking of your examination paper."),
    ("foit-add-drop.jpeg", "WhatsApp Image 2026-10-12 at 18.15.54.jpeg", "CityU FOIT Add & Drop Subject Request", "Image / poster",
     "The FOIT academic team processes requests under the listed criteria, including clashes, wrongly added subjects, insufficient credit hours and no registered subjects. Requests are processed within 3–5 working days."),
    ("foit-heads-of-programme.jpeg", "WhatsApp Image 2026-10-14 at 16.07.30.jpeg", "CityU FOIT Heads of Programme", "Image / poster",
     "The FOIT poster tells students to contact the Head of Programme for their own programme. The original lists contacts for Information Technology, Software Engineering, Cyber Security, Artificial Intelligence and Diploma in Information Technology."),
    ("mobile-app-competition.jpeg", "WhatsApp Image 2026-10-12 at 17.54.34.jpeg", "Mobile App Competition 2026 · archived", "Historical announcement", ""),
)


def prepare(directory):
    result, files, missing = [], {}, []
    for key, filename, title, kind, note in ORIGINALS:
        path = directory / filename
        pdf = key.endswith(".pdf")
        try:
            with path.open("rb") as source:
                source.read(8)
        except OSError:
            if pdf:
                raise FileNotFoundError(f"Unable to read City handbook: {filename}") from None
            alternate = VERIFIED_IMAGE_COPIES.get(key)
            if not alternate:
                missing.append(title)
                continue
            path = ROOT / "references" / alternate
            if not path.is_file():
                missing.append(title)
                continue
            key = Path(key).with_suffix(".png").name
        pages = [{"page": p, "text": page.extract_text() or ""}
                 for p, page in enumerate(PdfReader(path).pages, 1)] if pdf else ([{"page": None, "text": note}] if note else [])
        mime = "application/pdf" if pdf else "image/png" if key.endswith(".png") else "image/jpeg"
        result.append({"id": key, "title": title, "kind": kind, "status": "published", "seed": True,
                       "mime": mime, "pages": pages, "original": "/demo-data/originals/" + key})
        files["/demo-data/originals/" + key] = path
    return json.dumps(result, ensure_ascii=False).encode(), files, missing


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript"}

    def __init__(self, *args, manifest, files, service_port, **kwargs):
        self.manifest, self.files, self.service_port = manifest, files, service_port
        super().__init__(*args, directory=WEB, **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Robots-Tag", "noindex, nofollow, noarchive")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)
        return None

    def translate_path(self, path):
        url = urlsplit(path).path
        return str(self.files[url]) if url in self.files else super().translate_path(path)

    def send_head(self):
        from io import BytesIO
        path = urlsplit(self.path).path
        if path == "/api/city-demo":
            return self.forward_demo()
        if path.startswith("/api/") or path.startswith("/demo-data/") and path not in self.files and path != "/demo-data/manifest.json":
            self.send_error(404)
            return None
        if path == "/demo-data/manifest.json":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(self.manifest)))
            self.end_headers()
            return BytesIO(self.manifest)
        if path in ("/", "/landing"):
            self.send_response(302)
            self.send_header("Location", "/landing/")
            self.end_headers()
            return None
        if path in ("/demo/owner/", "/demo/student/"):
            self.path = "/pilot/hosted-assets/demo-workspace.html"
        if path in ("/pilot/login", "/pilot/login/"):
            self.send_response(302)
            self.send_header("Location", "/auth/sign-in/")
            self.end_headers()
            return None
        return super().send_head()

    def do_POST(self):
        stream = self.forward_demo() if urlsplit(self.path).path == "/api/city-demo" else None
        if stream is None:
            self.send_error(404)
        else:
            with stream:
                self.copyfile(stream, self.wfile)

    def forward_demo(self):
        from io import BytesIO
        host = self.headers.get("Host", "")
        if not re.fullmatch(r"(localhost|127\.0\.0\.1):[0-9]{1,5}", host):
            self.send_error(400)
            return BytesIO()
        headers = {key: self.headers[key] for key in ("Origin", "Content-Type", "Content-Length") if key in self.headers}
        headers["Host"] = host
        size = int(self.headers.get("Content-Length", "0"))
        if size < 0 or size > 3_800_000:
            self.send_error(413)
            return BytesIO()
        remote = HTTPConnection("127.0.0.1", self.service_port, timeout=30)
        try:
            method = "GET" if self.command == "HEAD" else self.command
            remote.request(method, self.path, body=self.rfile.read(size) if size else None, headers=headers)
            result = remote.getresponse()
            body = result.read()
            self.send_response(result.status)
            for key in ("Content-Type", "Content-Disposition", "Content-Security-Policy"):
                if result.getheader(key):
                    self.send_header(key, result.getheader(key))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return BytesIO(body)
        except OSError:
            self.send_error(503)
            return BytesIO()
        finally:
            remote.close()



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4380)
    parser.add_argument("--city-files", type=Path, default=Path.home() / "Downloads")
    parser.add_argument("--pdfjs", type=Path, default=DEFAULT_PDF)
    args = parser.parse_args()
    manifest, files, missing = prepare(args.city_files.resolve())
    count = len(files)
    for title in missing:
        print("Original unavailable:", title, flush=True)
    for filename in ("pdf.mjs", "pdf.worker.mjs"):
        module = args.pdfjs / filename
        if not module.is_file():
            raise FileNotFoundError("Install the existing web/chat dependencies or point --pdfjs at pdfjs-dist/build.")
        files["/demo/vendor/" + filename] = module.resolve()
    with tempfile.NamedTemporaryFile(prefix="city-demo-manifest-") as seed:
        seed.write(manifest)
        seed.flush()
        worker = subprocess.Popen(
            ["node", str(ROOT / "scripts/city-demo-local.mjs"), seed.name],
            stdout=subprocess.PIPE, text=True,
        )
        try:
            port = int(worker.stdout.readline().strip())
            with ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, manifest=manifest, files=files, service_port=port)) as server:
                print(f"City demo: http://localhost:{args.port}/demo/ · {count} originals · loopback only", flush=True)
                server.serve_forever()
        finally:
            if worker.poll() is None:
                worker.terminate()
                worker.wait(timeout=5)



if __name__ == "__main__":
    main()
