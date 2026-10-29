"""Run the initial answer API on loopback for backend testing before UI work."""

import argparse
from http.server import ThreadingHTTPServer

from university_api.answer_transport import AnsweringHandler


def main():
    """Keep the development server local; public serving needs auth and quotas."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), AnsweringHandler) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
