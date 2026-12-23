"""Tiny local server that imitates Wikipedia for tests (never used for real data).

  /robots.txt        -> tests/fixtures/robots.txt
  /wiki/<Title>      -> tests/fixtures/<city>.html   (Mansoura,_Egypt -> mansoura.html)
It counts every request so a test can prove that the second run reads the cache only.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

FIX = Path(__file__).resolve().parent / "fixtures"
TITLE_TO_FILE = {"Cairo": "cairo", "Alexandria": "alexandria", "Aswan": "aswan", "Hurghada": "hurghada",
                 "Luxor": "luxor", "Mansoura,_Egypt": "mansoura"}


class Handler(BaseHTTPRequestHandler):
    log = []          # (monotonic time, path, user-agent)

    def do_GET(self):
        Handler.log.append((time.monotonic(), self.path, self.headers.get("User-Agent", "")))
        if self.path == "/robots.txt":
            body, code = (FIX / "robots.txt").read_bytes(), 200
        elif self.path.startswith("/wiki/") and self.path[6:] in TITLE_TO_FILE:
            body, code = (FIX / f"{TITLE_TO_FILE[self.path[6:]]}.html").read_bytes(), 200
        else:
            body, code = b"not found", 404
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=UTF-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def start(port=0):
    srv = HTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Handler.log.clear()
    return srv


if __name__ == "__main__":
    s = start(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    print("serving on", s.server_address)
    threading.Event().wait()
