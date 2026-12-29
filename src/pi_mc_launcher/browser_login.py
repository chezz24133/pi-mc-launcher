"""Signing in on Microsoft's own page in the browser. The launcher never sees the password.

The browser comes back to a small web server on this computer with a code, which only this launcher can turn into a
login (OAuth authorization code with PKCE). The app ID has to be registered with Microsoft for the redirect address
http://localhost, and Mojang has to approve it for Minecraft.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Callable, Dict

from .accounts import MS_TOKEN_URL, Account, _form_post_json, exchange_microsoft_token

AUTHORIZE_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/authorize"
SCOPE = "XboxLive.signin offline_access"
APP_ID_HELP = "https://github.com/chezz24133/pi-mc-launcher#sign-in-with-microsoft"
CLIENT_ID_RE = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
PAGE = """<!doctype html><meta charset="utf-8"><title>PiMC Launcher</title>
<body style="font:18px system-ui;background:#1e1e24;color:#eee;display:grid;place-items:center;height:90vh">
<p>{}</p>"""


class Cancelled(Exception):
    pass


class _Server(HTTPServer):
    state = ""
    answer: Dict[str, str] = {}
    timeout = 0.5


class _Handler(BaseHTTPRequestHandler):
    timeout = 5  # a browser that only opens a connection must not block the real answer

    def do_GET(self) -> None:
        url = urllib.parse.urlsplit(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        # The state proves that the answer belongs to the page this launcher opened
        good = url.path == "/" and secrets.compare_digest(query.get("state", "").encode(), self.server.state.encode())
        if good and ("code" in query or "error" in query):
            self.server.answer = query
            text = "You can close this page and go back to the launcher." if "code" in query else "Sign-in was not completed."
        else:
            good, text = False, "Nothing to see here."
        body = PAGE.format(html.escape(text)).encode()
        self.send_response(200 if good else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass  # the address holds the code


def sign_in(
    client_id: str,
    open_page: Callable[[str], None],
    cancelled: Callable[[], bool] = lambda: False,
    seconds: float = 300,
) -> Account:
    """Opens Microsoft's page and waits for the browser to come back."""
    client_id = client_id.strip()
    if not CLIENT_ID_RE.fullmatch(client_id):
        raise ValueError("The app ID looks like 01234567-89ab-cdef-0123-456789abcdef.")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    with _Server(("127.0.0.1", 0), _Handler) as server:
        server.state = secrets.token_urlsafe(24)
        redirect = f"http://localhost:{server.server_port}"
        open_page(
            AUTHORIZE_URL
            + "?"
            + urllib.parse.urlencode(
                {
                    "client_id": client_id,
                    "response_type": "code",
                    "redirect_uri": redirect,
                    "scope": SCOPE,
                    "state": server.state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "prompt": "select_account",
                }
            )
        )
        end = time.monotonic() + seconds
        while not server.answer:
            if cancelled():
                raise Cancelled()
            if time.monotonic() > end:
                raise RuntimeError("Nobody signed in. Try again.")
            server.handle_request()
        answer = server.answer
    if "code" not in answer:
        if answer["error"] == "access_denied":
            raise Cancelled()
        raise RuntimeError(f"Microsoft says: {answer.get('error_description') or answer['error']}")
    try:
        tokens = _form_post_json(
            MS_TOKEN_URL,
            {
                "client_id": client_id,
                "grant_type": "authorization_code",
                "code": answer["code"],
                "redirect_uri": redirect,
                "code_verifier": verifier,
                "scope": SCOPE,
            },
        )
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Microsoft refused the sign-in: {_reason(exc)}") from exc
    try:
        return exchange_microsoft_token(tokens["access_token"], refresh_token=tokens.get("refresh_token", ""), client_id=client_id)
    except urllib.error.HTTPError as exc:
        if exc.code == 403 and "api.minecraftservices.com" in (exc.url or ""):
            raise RuntimeError("Mojang has not approved this app ID for Minecraft yet.") from exc
        raise RuntimeError(f"Xbox or Minecraft refused the sign-in (HTTP {exc.code}).") from exc


def _reason(exc: urllib.error.HTTPError) -> str:
    try:
        said = json.loads(exc.read().decode("utf-8", errors="replace"))
        return str(said.get("error_description") or said.get("error")).splitlines()[0]
    except (ValueError, AttributeError, IndexError, OSError):
        return f"HTTP {exc.code}"
