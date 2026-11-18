"""LOCAL VERIFICATION ONLY: real HTTP/UI flow with simulated Auth/storage and AI provider."""
from pathlib import Path
import io
import sys
from http.server import SimpleHTTPRequestHandler
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend/src'),str(ROOT/'backend/tests')]
from guest_support import verification_runtime
from university_api.serve_chat import ChatServer,ChatHandler

class VerificationSite(ChatHandler,SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(ROOT/'web'),**kwargs)
    def do_GET(self):
        if self.path.startswith('/api/') or self.path=='/health':return ChatHandler.do_GET(self)
        return SimpleHTTPRequestHandler.do_GET(self)
    def send_head(self):
        path=self.path.split('?')[0]
        if path in ('/chat/','/chat/index.html'):
            html=(ROOT/'web/chat/index.html').read_text().replace('<body>','<body><div style="position:fixed;top:0;left:50%;transform:translateX(-50%);z-index:50;padding:2px 10px;background:#edf4fc;color:#193153;font:11px system-ui;border:1px solid #abc4e0;border-radius:0 0 8px 8px">Controlled local verification · Auth, storage and AI responses are simulated</div>')
            content=html.encode();self.send_response(200);self.send_header('Content-Type','text/html');self.send_header('Content-Length',str(len(content)));self.end_headers();return io.BytesIO(content)
        return SimpleHTTPRequestHandler.send_head(self)
    def end_headers(self):
        self.send_header('Cache-Control','no-store')
        super().end_headers()

if __name__=='__main__':
    with verification_runtime(),ChatServer(8201) as server:
        server.RequestHandlerClass=VerificationSite
        print('Local controlled verification: http://127.0.0.1:8201/landing/ (NO LIVE AI)',flush=True)
        server.serve_forever()
