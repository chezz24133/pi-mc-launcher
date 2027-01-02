"""A web server for the tests that, like those with real videos, can send a part of a file.

Usage: range_server.py PORT FOLDER
"""

from __future__ import annotations

import functools
import http.server
import re
import sys
from pathlib import Path


class Ranges(http.server.SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        asked = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        file = Path(self.translate_path(self.path))
        if not asked or not file.is_file():
            return super().do_GET()
        data = file.read_bytes()
        first, last = int(asked[1]), min(int(asked[2] or len(data)), len(data) - 1)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(str(file)))
        self.send_header("Content-Range", f"bytes {first}-{last}/{len(data)}")
        self.send_header("Content-Length", str(max(0, last + 1 - first)))
        self.end_headers()
        self.wfile.write(data[first : last + 1])
        return None

    def end_headers(self) -> None:
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def log_message(self, *args) -> None:
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, folder: str) -> None:
        super().__init__(("127.0.0.1", port), functools.partial(Ranges, directory=folder))

    def handle_error(self, *args) -> None:
        pass  # the player stops reading when it knows enough


if __name__ == "__main__":
    Server(int(sys.argv[1]), sys.argv[2]).serve_forever()
