"""Loopback-only preview for catalogue, requests and RAG evidence; not a chat release."""

import argparse
import base64
import binascii
import json
from functools import lru_cache
from http.server import ThreadingHTTPServer
from pathlib import Path

from university_api.rag_retrieval import PassageRetriever
from university_api.transport import ClassificationHandler
from university_api.university_requests import MAX_UPLOAD, RequestStore, universities

MAX_REQUEST = 7 * 1024 * 1024


@lru_cache(maxsize=1)
def retriever():
    return PassageRetriever()


class PreviewHandler(ClassificationHandler):
    """No upload is served back or parsed as trusted handbook content."""

    def do_GET(self):
        if self.path == "/api/universities":
            self.send_json(200, {"universities": universities()})
        else:
            self.send_json(404, {"error": "Unknown endpoint."})

    def do_POST(self):
        if self.path not in {"/api/university-requests", "/api/passages"}:
            self.send_json(404, {"error": "Unknown endpoint."})
            return
        if self.headers.get_content_type() != "application/json" or self.headers.get(
            "Transfer-Encoding"
        ):
            self.send_json(415, {"error": "Use bounded application/json."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            maximum = MAX_REQUEST if self.path == "/api/university-requests" else 20000
            if not 0 < length <= maximum:
                raise ValueError("Invalid request size.")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object.")  # noqa: TRY004 -- consistent HTTP input validation
            if self.path == "/api/university-requests":
                if set(payload) != {"university_name", "website", "edition", "handbook_base64"}:
                    raise ValueError(
                        "Provide university_name, website, edition and handbook_base64."
                    )
                encoded = payload["handbook_base64"]
                if not isinstance(encoded, str) or len(encoded) > (MAX_UPLOAD + 2) // 3 * 4:
                    raise ValueError("Invalid PDF encoding or size.")
                content = base64.b64decode(encoded, validate=True)
                result = self.server.request_store.submit(
                    payload["university_name"], payload["website"], payload["edition"], content
                )
                self.send_json(201, result)
            else:
                if set(payload) != {"question", "university_id"}:
                    raise ValueError("Provide question and university_id.")
                result = retriever().search(payload["question"], payload["university_id"])
                self.send_json(
                    200,
                    {"status": "evidence_candidates", "passages": result, "llm_connected": False},
                )
        except (ValueError, UnicodeError, binascii.Error) as error:
            self.send_json(400, {"error": str(error)})
        except Exception:  # noqa: BLE001 -- redact resources and uploaded content at HTTP boundary.
            self.send_json(503, {"error": "Local preview unavailable."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8082)
    parser.add_argument("--storage", type=Path, default=Path(".local/university-requests"))
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), PreviewHandler) as server:
        server.request_store = RequestStore(args.storage)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
