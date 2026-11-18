"""Read-only local website preview. No production proxy, authentication, or AI requests."""
import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend/src'))
from university_api.groq_client import configured_model
from university_api.university_requests import universities

class Preview(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / 'web'), **kwargs)

    def do_GET(self):
        if self.path == '/':
            self.send_response(302)
            self.send_header('Location', '/chat/preview.html?demo')
            self.send_header('Content-Length', '0')
            self.end_headers()
        elif self.path == '/api/chat/options':
            payload = json.dumps({'model': configured_model(), 'universities': universities()}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif self.path.startswith('/api/'):
            self.send_error(404, 'APIs are disabled in this isolated preview')
        else:
            super().do_GET()

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def do_POST(self):
        self.send_error(405, 'Production writes and AI calls are disabled')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8199)
    args = parser.parse_args()
    ThreadingHTTPServer(('127.0.0.1', args.port), Preview).serve_forever()
