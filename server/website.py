"""The website of the friends server, and signing in there with Discord.

A Discord account opens the website only after it was linked to a Minecraft account from the launcher, which has proven
through Mojang who it is. Discord only tells the ID and the name of the account; its token is used once and never kept.
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SITE = "https://chezz.party"
AUTH = "https://auth.chezz.party"
DISCORD_APP = "1467575385255448630"
DISCORD = "https://discord.com"
CALLBACK = "/discord/callback"
AGENT = "DiscordBot (https://discord.com, 1.0)"  # Discord refuses unknown programs
FILES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
STAY_SECONDS = 30 * 24 * 3600
STEP_SECONDS = 600  # for signing in at Discord
PASS_SECONDS = 60
MOST_OPEN = 5000  # sign-ins that were begun
LAUNCHER = "https://github.com/chezz24133/pi-mc-launcher/releases/latest"

PAGE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width"><title>%s</title>
<style>body{font:17px/1.5 system-ui,sans-serif;background:#1e1f22;color:#eee;display:grid;place-items:center;min-height:90vh;text-align:center;margin:0 16px}
a.go{display:inline-block;background:#3f9f5a;color:#fff;padding:12px 26px;border-radius:9px;text-decoration:none;font-weight:600}
a{color:#7fd197}p{max-width:30em}</style><main><h1>%s</h1><p>%s</p>%s</main></html>"""


class Refused(Exception):
    """Shown on a page."""


class Once:
    """Things that work a single time, and only for a while."""

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self.kept: Dict[str, tuple] = {}

    def add(self, thing: Any) -> str:
        now = time.monotonic()
        if len(self.kept) >= MOST_OPEN:
            self.kept = {k: v for k, v in self.kept.items() if v[0] > now}
        if len(self.kept) >= MOST_OPEN:
            raise Refused("Too many people are signing in. Try again in a few minutes.")
        key = secrets.token_urlsafe(24)
        self.kept[key] = (now + self.seconds, thing)
        return key

    def look(self, key: str) -> Any:
        until, thing = self.kept.get(key, (0, None))
        return thing if until > time.monotonic() else None

    def take(self, key: str) -> Any:
        thing = self.look(key)
        self.kept.pop(key, None)
        return thing


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def cookies(headers: Dict[str, str]) -> Dict[str, str]:
    try:
        return {k: v.value for k, v in SimpleCookie(headers.get("cookie", "")).items()}
    except CookieError:
        return {}


class Website:
    def __init__(
        self, store: Any, folder: Path, site: str = SITE, auth: str = AUTH, app: str = DISCORD_APP, discord: str = DISCORD
    ) -> None:
        self.store, self.site, self.auth, self.app, self.discord = store, site.rstrip("/"), auth.rstrip("/"), app, discord
        self.secret_file = folder / "discord_secret"
        self.auth_host = urllib.parse.urlsplit(self.auth).netloc
        self.site_host = urllib.parse.urlsplit(self.site).netloc
        here = Path(__file__).resolve().parent / "web"
        self.files = {"/" + f.name: (FILES[f.suffix], f.read_bytes()) for f in here.glob("*") if f.suffix in FILES}
        self.links = Once(STEP_SECONDS)  # code from the launcher -> player
        self.states = Once(STEP_SECONDS)  # what Discord brings back -> what for
        self.passes = Once(PASS_SECONDS)  # from the sign-in address to the website
        store.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS discord(player TEXT PRIMARY KEY, id TEXT NOT NULL UNIQUE, name TEXT NOT NULL);
            -- only a digest of the cookie, so that a copy of this file signs nobody in
            CREATE TABLE IF NOT EXISTS visits(cookie TEXT PRIMARY KEY, player TEXT NOT NULL, until INTEGER NOT NULL);
            """
        )
        self.on_link: Any = lambda player, text: None  # tells the player's launcher
        self.on_unlink: Any = lambda player: None  # closes the player's open pages

    # Accounts

    @property
    def ready(self) -> bool:
        return self.secret_file.is_file()

    def linked(self, player: str) -> Optional[str]:
        row = self.store.all("SELECT name FROM discord WHERE player=?", player)
        return row[0][0] if row else None

    def link(self, player: str, account: str, name: str) -> None:
        """One Discord account for one player. The newest link counts."""
        for (old,) in self.store.all("SELECT player FROM discord WHERE id=? OR player=?", account, player):
            self.unlink(old)
        self.store.db.execute("INSERT INTO discord VALUES(?, ?, ?)", (player, account, name))

    def unlink(self, player: str) -> None:
        self.store.db.execute("DELETE FROM discord WHERE player=?", (player,))
        self.store.db.execute("DELETE FROM visits WHERE player=?", (player,))
        self.on_unlink(player)

    def visitor(self, headers: Dict[str, str]) -> Optional[Tuple[str, str]]:
        """The player behind the cookie, and what the cookie is stored as."""
        cookie = digest(cookies(headers).get(self._cookie("visit", self.site), ""))
        row = self.store.all("SELECT player FROM visits WHERE cookie=? AND until>?", cookie, int(time.time()))
        return (row[0][0], cookie) if row else None

    def from_here(self, headers: Dict[str, str]) -> bool:
        """Another website in the same browser must not open a connection as this player."""
        return headers.get("origin") == self.site

    def sign_out(self, cookie: str) -> None:
        self.store.db.execute("DELETE FROM visits WHERE cookie=?", (cookie,))

    def clean_up(self) -> None:
        self.store.db.execute("DELETE FROM visits WHERE until<?", (int(time.time()),))

    # Pages

    async def answer(self, target: str, headers: Dict[str, str]) -> bytes:
        url = urllib.parse.urlsplit(target)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        host = headers.get("host", "").lower()
        on_auth = host == self.auth_host
        if host not in (self.auth_host, self.site_host):
            return self._go(self.site + "/")  # the address for launchers and games
        pages = (
            {"/website": self._to_discord, "/launcher": self._ask, "/launcher/go": self._link, CALLBACK: self._back}
            if on_auth
            else {"/login": self._login, "/signed-in": self._signed_in}
        )
        try:
            if url.path in pages:
                return await pages[url.path](query, headers)
            if on_auth:
                return self._go(self.site + "/") if url.path == "/" else self._page("Nothing here", "This address only signs you in.", status="404 Not Found")
            path = url.path if url.path != "/" else "/app.html" if self.visitor(headers) else "/home.html"
            kind, body = self.files[path]
            return self._reply("200 OK", kind, body, self._policy())
        except KeyError:
            return self._page("Nothing here", "This page does not exist.", status="404 Not Found")
        except Refused as no:
            return self._page("That didn't work", html.escape(str(no)), self.site + "/", "Back to the website", "400 Bad Request")

    async def _login(self, query: Dict[str, str], headers: Dict[str, str]) -> bytes:
        self._check_ready()
        # Only the browser that began here can finish: otherwise a link could sign you in as someone else
        begun = secrets.token_urlsafe(24)
        return self._go(f"{self.auth}/website?for={digest(begun)}", self._set("begun", begun, self.site, STEP_SECONDS))

    async def _to_discord(self, query: Dict[str, str], headers: Dict[str, str]) -> bytes:
        self._check_ready()
        browser = query.get("for", "")
        if not re.fullmatch(r"[0-9a-f]{64}", browser):
            return self._go(self.site + "/login")
        return self._discord_page(("website", browser))

    async def _ask(self, query: Dict[str, str], headers: Dict[str, str]) -> bytes:
        code = query.get("code", "")
        player = self.links.look(code)
        if player is None:
            return self._page("Link Discord", "Press <b>Link Discord</b> on the Friends page of PiMC Launcher. It opens this page for your player.",
                              LAUNCHER, "Get PiMC Launcher")  # fmt: skip
        name = html.escape(self.store.name(player))
        about = (
            f"This connects your Discord account to the Minecraft player <b>{name}</b>. With it you sign in on the website as {name}, "
            f"to write to your friends and call them. Only go on if you are {name}.<br><br>We get your Discord ID and name, nothing else."
        )
        return self._page(f"Are you {name}?", about, "/launcher/go?code=" + urllib.parse.quote(code), "Continue with Discord")

    async def _link(self, query: Dict[str, str], headers: Dict[str, str]) -> bytes:
        self._check_ready()
        player = self.links.take(query.get("code", ""))
        if player is None:
            raise Refused("This link was used already or is too old. Press Link Discord in the launcher again.")
        return self._discord_page(("launcher", player))

    def _discord_page(self, purpose: Tuple[str, str]) -> bytes:
        state = self.states.add(purpose)
        ask = {
            "client_id": self.app,
            "response_type": "code",
            "redirect_uri": self.auth + CALLBACK,
            "scope": "identify",
            "state": state,
            "prompt": "consent" if purpose[0] == "launcher" else "none",
        }
        return self._go(f"{self.discord}/oauth2/authorize?{urllib.parse.urlencode(ask)}", self._set("state", state, self.auth, STEP_SECONDS))

    async def _back(self, query: Dict[str, str], headers: Dict[str, str]) -> bytes:
        state = query.get("state", "")
        purpose = self.states.take(state)
        same = secrets.compare_digest(cookies(headers).get(self._cookie("state", self.auth), "").encode(), state.encode())
        if purpose is None or not same:
            raise Refused("This sign-in is too old or began in another browser. Try again.")
        if "code" not in query:
            raise Refused("You did not sign in at Discord.")
        account, name = await asyncio.to_thread(self._who, query["code"])
        kind, value = purpose
        if kind == "launcher":
            self.link(value, account, name)
            self.on_link(value, f"Discord account {name} is linked")
            who = html.escape(self.store.name(value))
            return self._page("Discord is linked", f"{html.escape(name)} now signs in as {who}. You can go back to the launcher.",
                              self.site + "/login", "Open the website")  # fmt: skip
        return self._go(f"{self.site}/signed-in?pass={self.passes.add((value, account, name))}")

    async def _signed_in(self, query: Dict[str, str], headers: Dict[str, str]) -> bytes:
        browser, account, name = self.passes.take(query.get("pass", "")) or ("", "", "")
        if not browser or digest(cookies(headers).get(self._cookie("begun", self.site), "")) != browser:
            raise Refused("This sign-in is too old or began in another browser. Try again.")
        found = self.store.all("SELECT player FROM discord WHERE id=?", account)
        if not found:
            about = (
                f"The Discord account {html.escape(name)} doesn't belong to a player yet. Open PiMC Launcher, turn on <b>Friends</b> with your "
                "Microsoft account and press <b>Link Discord</b> there. Then sign in here again."
            )
            return self._page("Link your account first", about, LAUNCHER, "Get PiMC Launcher")
        player = found[0][0]
        if self.store.banned(player):
            raise Refused("You are banned from this server.")
        self.store.db.execute("UPDATE discord SET name=? WHERE id=?", (name, account))
        cookie = secrets.token_urlsafe(32)
        self.store.db.execute("INSERT INTO visits VALUES(?, ?, ?)", (digest(cookie), player, int(time.time()) + STAY_SECONDS))
        return self._go("/", self._set("visit", cookie, self.site, STAY_SECONDS), self._set("begun", "", self.site, 0))

    # Discord

    def _check_ready(self) -> None:
        if not self.ready:
            raise Refused("Signing in with Discord is not set up on this server yet.")

    def _who(self, code: str) -> Tuple[str, str]:
        form = {
            "client_id": self.app,
            "client_secret": self.secret_file.read_text().strip(),
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.auth + CALLBACK,
        }
        try:
            token = self._ask_discord("/api/v10/oauth2/token", urllib.parse.urlencode(form).encode())["access_token"]
            account = self._ask_discord("/api/v10/users/@me", None, {"Authorization": f"Bearer {token}"})
            name = re.sub(r"[^\w .-]", "", str(account.get("username")))[:32] or "Discord"
            if not re.fullmatch(r"\d{1,20}", str(account["id"])):
                raise ValueError("no ID")
            return str(account["id"]), name
        except (OSError, ValueError, KeyError, TypeError) as exc:
            code_ = exc.code if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            print(f"Discord sign-in failed: {code_}", flush=True)  # nothing secret in it
            raise Refused("Discord did not confirm this sign-in. Try again.") from None

    def _ask_discord(self, path: str, body: Optional[bytes], more: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        request = urllib.request.Request(self.discord + path, body, {"User-Agent": AGENT, "Accept": "application/json", **(more or {})})
        with urllib.request.urlopen(request, timeout=10) as answer:
            return json.loads(answer.read(1 << 16))

    # Answers

    @staticmethod
    def _cookie(name: str, base: str) -> str:
        return ("__Host-" if base.startswith("https:") else "") + "pimc-" + name

    def _set(self, name: str, value: str, base: str, seconds: int) -> str:
        secure = "; Secure" if base.startswith("https:") else ""
        return f"{self._cookie(name, base)}={value}; Path=/; HttpOnly; SameSite=Lax; Max-Age={seconds}{secure}"

    def _policy(self) -> List[str]:
        socket = "ws" + self.site.removeprefix("http")  # older Safari doesn't count it as 'self'
        return [
            "Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            f"connect-src 'self' {socket}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            "Permissions-Policy: camera=(self), microphone=(self), display-capture=(self), geolocation=()",
        ]

    def _page(self, title: str, about: str, link: str = "", label: str = "", status: str = "200 OK") -> bytes:
        """about is HTML, title too."""
        button = f'<p><a class=go href="{html.escape(link)}">{label}</a></p>' if link else ""
        policy = "Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"
        return self._reply(status, FILES[".html"], (PAGE % (title, title, about, button)).encode(), [policy])

    def _go(self, address: str, *new_cookies: str) -> bytes:
        return self._reply("302 Found", "text/plain", b"", ["Location: " + address, *("Set-Cookie: " + c for c in new_cookies)])

    @staticmethod
    def _reply(status: str, kind: str, body: bytes, more: List[str]) -> bytes:
        head = [
            "HTTP/1.1 " + status,
            "Content-Type: " + kind,
            f"Content-Length: {len(body)}",
            "Cache-Control: no-store",
            "Referrer-Policy: no-referrer",
            "X-Content-Type-Options: nosniff",
            "Connection: close",
            *more,
        ]
        return "\r\n".join(head).encode() + b"\r\n\r\n" + body
