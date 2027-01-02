"""The launcher's side of Friends: who is online, chat, the party and which worlds are open. See server/friends_server.py."""

from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .. import USER_AGENT
from . import secret
from ..core.accounts import Account
from ..core.config import LauncherConfig, Profile
from ..game.pi_client import unavailable_reason
from ..core.websocket import TEXT, WebSocketClient

JOIN_URL = "https://sessionserver.mojang.com/session/minecraft/join"
QUIET_SECONDS = 90  # the server pings every 30


class LoginRefused(Exception):
    """Trying again won't help until the account changes."""


def prove_login(account: Account, proof: str, url: str = JOIN_URL) -> None:
    """Tell Mojang that this player signs in to the friends server, the same as joining a Minecraft server."""
    # A dishonest friends server could pass on the login of a Minecraft server here and sign in there as you
    if not re.fullmatch(r"pimc-[0-9a-f]{32}", proof):
        raise LoginRefused("The friends server asked for something strange")
    body = {"accessToken": account.access_token, "selectedProfile": account.uuid_str.replace("-", ""), "serverId": proof}
    request = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": USER_AGENT}, method="POST"
    )
    try:
        urllib.request.urlopen(request, timeout=15).close()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise LoginRefused("Mojang refused this login. Sign in again on the Accounts page") from None
        raise


def is_web_page(url: str) -> bool:
    return bool(re.fullmatch(r"https://[a-z0-9.-]+(:\d+)?(/[\w/?=&%.-]*)?", url))


def launch_flags(cfg: LauncherConfig, join: str = "", root: Optional[Path] = None) -> List[str]:
    """What the game needs to know. Only Pi Client reads these. root: where the launcher keeps its files."""
    if not cfg.friends:
        return []
    flags = [f"-Dpiclient.key={root / KEY_FILE}"] if root else []
    flags += [f"-Dpiclient.friends={cfg.friends_server}", "-Dpiclient.friends.on=true"]
    return flags + ([f"-Dpiclient.join={join}"] if re.fullmatch(r"[0-9a-f]{32}", join) else [])


def profile_for(cfg: LauncherConfig, version: str) -> Optional[Profile]:
    """A profile that can join a world of this version. The active one if possible."""
    return next(
        (
            p
            for p in [cfg.active_profile(), *cfg.profiles]
            if p.mc_version == version and p.pi_client and not unavailable_reason(p.loader, version)
        ),
        None,
    )


KEY_FILE, KNOWN_FILE = "friends_key", "friends_known.json"  # the game reads the first one too


class News:
    """Finds what is worth a notification when the server sends a new state."""

    AWAY = 120  # seconds; who was gone for less only restarted something, or the connection was bad

    def __init__(self, tell_waiting: bool = False) -> None:
        """`tell_waiting`: also about requests from before the launcher started, when nobody sees the Friends page."""
        self._here: Set[str] = set()
        self._left: Dict[str, float] = {}  # when friends went offline
        self._friends: Set[str] = set()
        self._asked: Optional[Set[Tuple[str, str]]] = set() if tell_waiting else None
        self._fresh = True

    def lost(self, now: float) -> None:
        """The connection is gone. Who is here when it returns is not news."""
        self._left.update(dict.fromkeys(self._here, now))
        self._here = set()
        self._fresh = True

    def update(self, state: Dict[str, Any], now: float) -> List[Tuple[str, Dict[str, Any]]]:
        """("requests" / "invites" / "online", who) for everything new."""
        news = []
        asked = {(kind, p["id"]): p for kind in ("requests", "invites") for p in state.get(kind, [])}
        if self._asked is not None:
            news += [(kind, p) for (kind, who), p in asked.items() if (kind, who) not in self._asked]
        self._asked = set(asked)
        friends = {p["id"]: p for p in state.get("friends", [])}
        here = {who for who, p in friends.items() if p["status"] != "offline"}
        self._left.update(dict.fromkeys(self._here - here, now))
        if not self._fresh:
            for who in friends:
                if who in here - self._here and who in self._friends and now - self._left.get(who, -self.AWAY) >= self.AWAY:
                    news.append(("online", friends[who]))
        self._here, self._friends, self._fresh = here, set(friends), False
        return news


class FriendsClient:
    """Stays connected in the background. The callbacks run on its thread."""

    KIND = "launcher"

    def __init__(
        self,
        url: str,
        account: Callable[[], Account],
        on_message: Callable[[Dict[str, Any]], None],
        on_status: Callable[[str], None],
        root: Optional[Path] = None,
    ) -> None:
        """root: the folder with the key for encrypted messages. Without it there is no encryption."""
        self.circle: Optional[secret.Circle] = None
        self.call_keys: Optional[secret.CallKeys] = None
        self._names: Dict[str, str] = {}
        if root and secret.POSSIBLE:
            self.circle = secret.Circle(secret.Device.load(root / KEY_FILE), root / KNOWN_FILE)
        self._url, self._account, self._on_message, self._on_status = url, account, on_message, on_status
        self._stop = threading.Event()
        self._socket: Optional[WebSocketClient] = None
        self._encrypts = False  # the server knows how
        threading.Thread(target=self._run, name="friends", daemon=True).start()

    def do(self, kind: str, /, **data: Any) -> bool:
        if kind == "say" and self.circle and self._encrypts:
            return self._send("say", to=data["to"], **self.circle.say(data["to"], data["text"]))
        return self._send(kind, **data)

    def safe(self, chat: str) -> bool:
        """Whether what you write there is encrypted."""
        return bool(self.circle and self._encrypts and self.circle.safe(chat))

    def about(self, chat: str) -> str:
        """Who can read what you write there."""
        missing = [self._names.get(w, "Someone") for w in self.circle.missing(chat)] if self.circle and self._encrypts else []
        if not self.safe(chat):
            why = "This computer lacks the Python package cryptography" if not secret.POSSIBLE else ""
            why = why or (f"{', '.join(missing)} needs a newer PiMC Launcher" if missing else "It is too old for more")
            return f"The friends server could read these messages. {why}."
        about = "Only your party can read these messages, not the friends server." if chat == secret.PARTY else "Only you two can read these messages, not the friends server."
        return about + (f" {', '.join(missing)} can't: too old a version." if missing else "")

    def _hear(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Opens what is encrypted, and keeps the keys. Returns what is left for the window."""
        kind, circle = message.get("t"), self.circle
        if kind == "welcome":
            self._encrypts, self.call_keys = bool(circle and message.get("keys")), None
            if circle and self._encrypts:
                circle.me = message["id"]
                self._send("key", key=circle.device.key)
        if circle is None or not self._encrypts:
            return message
        if kind == "state":
            circle.party = [p["id"] for p in message.get("party", [])]
            self._names.update((p["id"], p["name"]) for group in ("friends", "party") for p in message.get(group, []))
        elif kind == "keys":
            self._new_devices(circle.told(message["of"]))
            return None
        elif kind == "say":
            try:
                message, new = circle.read(message)
            except secret.Unreadable:
                return None
            self._new_devices([message["from"]] if new else [])
        elif kind == "media":
            self.call_keys = secret.CallKeys(circle)
            self._send("call_ready", nonce=self.call_keys.nonce)
        elif kind == "call" and self.call_keys:
            self._new_devices(self.call_keys.update(message.get("members", []), self._send))
            message = {**message, "safe": self.call_keys.state, "missing": self.call_keys.missing}
        elif kind == "call_key":
            if self.call_keys:
                self.call_keys.got(message)
            return None
        return message

    def _new_devices(self, players: List[str]) -> None:
        for who in players:
            mine = self.circle and who == self.circle.me
            self._on_message({"t": "device", "id": who, "mine": mine, "name": self._names.get(who, "A friend")})

    def _send(self, kind: str, /, **data: Any) -> bool:
        socket = self._socket
        try:
            if socket is None:
                return False
            socket.send(TEXT, json.dumps({"t": kind, **data}).encode())
            return True
        except OSError:
            return False

    def stop(self) -> None:
        self._stop.set()
        socket = self._socket
        if socket is not None:
            socket.close()

    def _status(self, text: str) -> None:
        if not self._stop.is_set():
            self._on_status(text)

    def _run(self) -> None:
        pause = 5
        while not self._stop.is_set():
            self._status("Connecting…")
            try:
                self._talk()
            except LoginRefused as exc:
                self._status(str(exc))
                return
            except (OSError, ValueError, KeyError) as exc:
                was_on, self._socket = self._socket is not None, None
                pause = 5 if was_on else min(60, pause * 2)
                self._status(f"Not connected: {exc}")
            self._stop.wait(pause)

    def _talk(self) -> None:
        account = self._account()
        if not account.is_microsoft:
            raise LoginRefused("Friends needs a Microsoft account. Add one on the Accounts page")
        socket = WebSocketClient(self._url + "/ws", USER_AGENT)
        try:
            socket.send(TEXT, json.dumps({"t": "hello", "name": account.username, "kind": self.KIND, "calls": True}).encode())
            prove_login(account, str(json.loads(socket.receive(20)[1]).get("id")))
            socket.send(TEXT, b'{"t": "proved"}')
            while not self._stop.is_set():
                kind, data = socket.receive(QUIET_SECONDS)
                message = json.loads(data) if kind == TEXT else {}
                if message.get("t") == "welcome":
                    self._socket = socket
                    self._status(f"Online as {account.username}")
                heard = self._hear(message)
                if heard is not None and not self._stop.is_set():
                    self._on_message(heard)
        finally:
            socket.close()
