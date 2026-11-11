"""Exercise competing HTTP requests for the final daily allowance."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Thread

import requests

from university_api import serve_chat


def test_two_requests_share_the_last_slot(monkeypatch):
    class Store:
        used = 9

        def __init__(self, authorization):
            pass

        def quota(self):
            return {"remaining": 10 - Store.used}

        def restore(self, chat, cid):
            return "test-chat", 0

        def save(self, *args):
            Store.used += 1
            return self.quota()

    monkeypatch.setattr(serve_chat, "StudentChats", Store)
    with serve_chat.ChatServer(0) as server:
        server.accounts = True
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        barrier = Barrier(2)
        def send(_):
            barrier.wait(timeout=5)
            return requests.post(f"http://127.0.0.1:{server.server_port}/api/chat",
                                 json={"question": "hello"}, timeout=10)
        try:
            with ThreadPoolExecutor(2) as pool:
                replies = list(pool.map(send, range(2)))
            assert sorted(r.status_code for r in replies) == [200, 429]
            assert all(r.json()["quota"]["remaining"] == 0 for r in replies)
            assert Store.used == 10
        finally:
            server.shutdown()
            thread.join()
