#!/usr/bin/env python3
"""Stands in for Mojang in tests, so two made-up players can sign in to each other's worlds and to the friends server.

Usage: fake_mojang.py PORT
Every player has the id that offline accounts get, and any login token is accepted. For tests on one computer only.
"""

from __future__ import annotations

import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from pi_mc_launcher.core.accounts import offline_uuid  # noqa: E402

SESSION = "/session/minecraft/"


def java_flags(port: int) -> List[str]:
    """Makes the game ask here instead of Mojang. 26.x reads the last one, 1.21.11 the others."""
    url = f"http://127.0.0.1:{port}"
    return [f"-Dminecraft.api.{name}.host={url}" for name in ("session", "services", "profiles")] + [
        f"-Dminecraft.api.discovery.host={url}/discovery"
    ]


class Handler(BaseHTTPRequestHandler):
    joined: Set[Tuple[str, str]] = set()  # player id, server id

    def do_POST(self) -> None:  # noqa: N802
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        if self.path == SESSION + "join":
            self.joined.add((data["selectedProfile"].replace("-", ""), data["serverId"]))
            return self._answer(204)
        self._answer(404)

    def do_GET(self) -> None:  # noqa: N802
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path == "/discovery":
            return self._answer(200, self._discovery())
        if url.path == SESSION + "hasJoined":
            player = str(offline_uuid(query["username"])).replace("-", "")
            if (player, query["serverId"]) in self.joined:
                return self._answer(200, {"id": player, "name": query["username"], "properties": []})
            return self._answer(204)
        self._answer(404)

    def _discovery(self) -> dict:
        here = f"http://127.0.0.1:{self.server.server_port}"
        names = {
            "authentication": {"getPublicKeys": "/publickeys", "loginXbox": "/xbox"},
            "session": {"getProfileById": SESSION + "profile/{profileId}", "verify": SESSION + "hasJoined", "join": SESSION + "join"},
            "player": {
                "updatePresence": "/presence", "sendReport": "/report", "getAttributes": "/attributes", "getFriends": "/friends",
                "getCertificates": "/certificates", "updateAttributes": "/attributes", "updateFriends": "/friends", "getBlocklist": "/blocklist",
            },
            "profiles": {"getManyByName": "/profiles", "getByName": "/profiles/{name}"},
            "telemetry": {"sendEvents": "/events"},
            "signaling": {"getConfiguration": "/signaling", "connect": "/connect"},
        }
        found = {group: {"endpoints": {n: {"uri": here + path} for n, path in points.items()}} for group, points in names.items()}
        found["profiles"]["endpoints"]["getTexture"] = {"validUris": ["https://textures.minecraft.net/texture/{textureId}"]}
        return {"environment": "prod", "product": "minecraft", "discovery": found}

    def _answer(self, code: int, body: object = None) -> None:
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, form: str, *args: object) -> None:
        print(form % args, flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
