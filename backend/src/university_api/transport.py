"""Small bounded JSON HTTP transport for the authorized hosting experiment."""

import json
import logging
from http.server import BaseHTTPRequestHandler

from university_api.service import classify

MAX_BODY = 20000
LOGGER = logging.getLogger(__name__)


def parse_question(body: bytes) -> str:
    """Accept one explicit question; reject unexpected fields and oversized input."""
    if len(body) > MAX_BODY:
        raise ValueError("Request body is too large.")
    try:
        value = json.loads(body)
    except (ValueError, UnicodeError) as error:
        raise ValueError("Provide valid JSON.") from error
    if not isinstance(value, dict) or set(value) != {"question"}:
        raise ValueError("JSON must contain only a question field.")
    question = value["question"]
    if not isinstance(question, str) or not question.strip() or len(question) > 4000:
        raise ValueError("Question must contain 1–4,000 characters.")
    return question


class ClassificationHandler(BaseHTTPRequestHandler):
    """GET reports liveness; POST invokes the same saved classifier used offline."""

    service_name = "Classifier"

    def send_json(self, status: int, body: dict, *, headers=None) -> None:
        data = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def process_question(self, question: str) -> dict:
        """Allow separate endpoints to share validation without sharing inference."""
        return classify(question)

    def do_GET(self):
        """Liveness alone deliberately does not claim the model is ready."""
        self.send_json(
            200, {"status": "alive", "model_version": "nlp-v3", "model_ready_verified": False}
        )

    def do_POST(self):
        """Validate before expensive model work; hide internal errors and raw prompts."""
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "Use application/json."})
            return
        if self.headers.get("Transfer-Encoding"):
            self.send_json(400, {"error": "Transfer-Encoding is unsupported."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            self.send_json(413 if length > MAX_BODY else 400, {"error": "Invalid body size."})
            return
        try:
            question = parse_question(self.rfile.read(length))
            result = self.process_question(question)
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return
        except Exception as error:  # noqa: BLE001 -- HTTP boundary must redact internal failures.
            # Log only the exception type, never questions, credentials or stack locals.
            LOGGER.error("%s unavailable: %s", self.service_name, type(error).__name__)
            self.send_json(503, {"error": f"{self.service_name} temporarily unavailable."})
            return
        self.send_json(200, result)

    def log_message(self, format, *args):
        """Disable default access logging because URLs may contain personal information."""
        return
