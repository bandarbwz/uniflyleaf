"""Serve the student website locally and forward its API calls to the Render backend."""
from http.client import HTTPSConnection
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
HOST = "university-handbook-pilot.onrender.com"


class StudentSite(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def send_head(self):
        path, separator, query = self.path.partition("?")
        if path == "/":
            self.send_response(302)
            self.send_header("Location", "/landing/" + separator + query)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        return super().send_head()

    def do_GET(self):
        if self.path.startswith("/api/"):
            return self.proxy()
        return super().do_GET()

    def do_POST(self):
        if not self.path.startswith("/api/"):
            return self.send_error(404)
        return self.proxy()

    def proxy(self):
        connection = HTTPSConnection(HOST, timeout=150)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 <= size <= 7000000:
                return self.send_error(413)
            headers = {key: self.headers[key] for key in ("Content-Type", "Authorization") if key in self.headers}
            connection.request(self.command, self.path, self.rfile.read(size), headers)
            result = connection.getresponse()
            payload = result.read()
            self.send_response(result.status)
            self.send_header("Content-Type", result.getheader("Content-Type", "application/json"))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (OSError, ValueError):
            self.send_error(502, "Backend unavailable")
        finally:
            connection.close()


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8198), StudentSite).serve_forever()
