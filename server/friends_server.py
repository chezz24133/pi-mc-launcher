#!/usr/bin/env python3
"""The server behind Friends in PiMC Launcher and Pi Client: friends, chat, parties, calls and hosted worlds.

Everyone proves who they are through Mojang, the same way Minecraft servers check their players. The server never sees a
login token. It listens on this computer only; a Cloudflare tunnel makes it reachable.

Usage: friends_server.py [--port 8790] [--data FOLDER] [--site ADDRESS] [--auth ADDRESS] [--discord-app ID]
       friends_server.py discord-secret      asks for the client secret of the Discord application, for the website
       friends_server.py dev-key NAME       a new password for the developer's menu, which then works for this player only
       friends_server.py ban NAME | unban NAME | list
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import getpass
import html
import hashlib
import ipaddress
import json
import math
import os
import re
import secrets
import signal
import sqlite3
import struct
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src" / "pi_mc_launcher" / "core")]
import dev_menu  # noqa: E402
import website  # noqa: E402
import websocket as ws  # noqa: E402  (next to this file when installed)

SESSION_URL = "https://sessionserver.mojang.com/session/minecraft/hasJoined"
NAME = re.compile(r"[A-Za-z0-9_]{1,16}")
PLAYER_ID = re.compile(r"[0-9a-f]{32}")
DIMENSION = re.compile(r"[\w:./ \[\]-]{1,120}")
WEB_ADDRESS = re.compile(r"(?:https?|rtsp)://[^\s\x00-\x1f]{1,2000}", re.I)
EMOTE = re.compile(r"[a-z_]{1,24}")
ADDED_EMOTE = re.compile(r"my_[a-p]{20}")  # one that a player added. The letters are a fingerprint of its file
PARTY_CODE = re.compile(r"[A-Za-z0-9_-]{12}")
SERVER_ADDRESS = re.compile(r"(\[[0-9A-Fa-f:.]{2,45}\]|[A-Za-z0-9_-][A-Za-z0-9._-]{0,252})(?::(\d{1,5}))?")
PROJECT = re.compile(r"[A-Za-z0-9._-]{3,64}")  # on Modrinth
MOD_ID = re.compile(r"[a-z][a-z0-9_-]{1,63}")
UNSEEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u00a7\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")

LOGIN_SECONDS = 20
PING_SECONDS = 30
GROUP_SECONDS = 0.3  # one update for many changes
MOST_CONNECTIONS = 400
MOST_PER_ADDRESS = 40
MOST_PER_PLAYER = 5
SIGN_INS = (12, 1 / 10)  # for one address: at once, then per second. Each one asks Mojang
MOST_FRIENDS = 200
MOST_REQUESTS = 50
MOST_IN_PARTY = 8
MOST_PARTIES = 50  # public ones in the list
MOST_WAITING = 100  # messages kept for a friend who is offline
KEEP_WAITING = 14 * 24 * 3600
LONGEST_TEXT = 256
# End-to-end encryption, see secret.py of the launcher. The server only knows public keys, and passes locked boxes on
KEY = re.compile(r"B[A-Za-z0-9+/]{86}=")  # of a device: 65 bytes that begin with 4
BOX = {"p": KEY, "e": KEY, "c": re.compile(r"[A-Za-z0-9+/]{20,2400}={0,2}")}
DEVICE = re.compile(r"[0-9a-f]{16}")
WRAPPED = re.compile(r"[A-Za-z0-9+/]{64}")
NONCE = re.compile(r"[0-9a-f]{32}")
MOST_KEYS = 6  # devices of one player; the one that was away longest goes first
KEEP_KEYS = 60 * 24 * 3600
LOCKED = 16  # added to the first byte of an encrypted packet in a call
MOST_PUBLIC = 50  # worlds in the list
MOST_NEAR = 200  # players on the same Minecraft server
MOST_SCREENS = 16  # of one player in a world
MOST_VISITORS = 30  # tunnels into one world, a few for each player
MOST_MODS = 300  # told about one world
TICKET_SECONDS = 25
TUNNEL_FRAME = 1 << 17
MOST_IN_CALL = 8
RING_SECONDS = 40
MEDIA_FRAME = 1 << 16  # one picture, or a piece of sound
MEDIA_RATE = (500_000, 240_000)  # bytes from one player: at once, then per second
ALL_MEDIA_RATE = (3_000_000, 2_000_000)  # bytes to everyone together, or the internet connection here is full
SOUND, PICTURE, VIDEO_SOUND = 1, 2, 3  # the first byte of what a player sends in a call
SHOWS = ("", "webcam", "game", "world", "video")
# A face someone made: what each of its 8x8 pixels is, colors of lids, brows and mouth, and how lively brows, eyes and mouth are
FACE = re.compile(r"1[.ebm]{64}[0-9a-f]{18}[0-2]{3}[0-9a-c]?")
EMOTE_FILE = 8 + (1 << 16) + 1500 * 323  # the most that games before 1.29 take. A longer one is passed on while it comes in
EMOTE_KEPT = 4 << 20  # longer ones are only passed on, and not kept
EMOTE_LINES = 8  # long ones that come in at once
EMOTE_JOIN = 4.0  # seconds in which everyone who wants a long one has to be there
EMOTE_FILES = 32 << 20  # bytes of them kept at once, in memory only
EMOTE_RATE = (8_000_000, 600_000)  # bytes of them to everyone together: at once, then per second
SONG = 100  # letters of a title or an artist
PINGS = ("look", "chest", "danger")  # what a mark in the world says
GIFTS = ("picture", "place", "clip")  # what players show to their party
GIFT_FILE = 4 << 20
GIFT_FILES = 48 << 20  # bytes of them kept at once, in memory only
GIFT_SECONDS = 30 * 60
CLIP_FILE = 10 << 20
LINK_FILES = 80 << 20  # bytes of what has a link, also in memory only
LINK_SECONDS = 24 * 60 * 60
LINKS = 5  # for one player. The oldest one ends for a new one
LINK_RATE = (40_000_000, 2_500_000)  # bytes of them to everyone together: at once, then per second
PAGE_VIEWS = (60, 2)  # for one address: at once, then per second
# What the website may ask for. The rest needs a game, or a player who proved it through Mojang
WEB_ORDERS = {
    "add", "accept", "decline", "remove", "block", "unblock", "say", "invite", "enter", "party", "join", "refuse", "leave", "kick",
    "call", "answer", "reject", "hangup", "voice", "show", "signout", "key", "call_ready", "call_key",
}  # fmt: skip


PARTY_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Join a party</title>
<style>body{font:17px/1.5 system-ui,sans-serif;background:#1e1f22;color:#eee;display:grid;place-items:center;min-height:90vh;text-align:center}
a.go{display:inline-block;background:#3f9f5a;color:#fff;padding:12px 26px;border-radius:9px;text-decoration:none;font-weight:600}
a{color:#7fd197}p{max-width:30em}</style><main><h1>%s</h1><p>%s</p><p><a class=go href="pimc://party/%s">Open PiMC Launcher</a></p>
<p>Nothing happens? Turn on Friends in the launcher first. Public parties are also listed on its Friends page.
<br><a href="https://github.com/chezz24133/pi-mc-launcher/releases/latest">Get PiMC Launcher</a></p></main>"""


LINK_STYLE = """<style>body{font:17px/1.5 system-ui,sans-serif;background:#1e1f22;color:#eee;display:grid;place-items:center;min-height:90vh;margin:0;
text-align:center}video,img{max-width:min(96vw,1100px);max-height:78vh;border-radius:9px;background:#000}a{color:#7fd197}
a.go{display:inline-block;background:#3f9f5a;color:#fff;padding:12px 26px;border-radius:9px;text-decoration:none;font-weight:600}p{max-width:30em;margin:1em auto}
</style>"""
LINK_HEAD = '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><meta name=robots content=noindex>'
OPEN_PAGE = LINK_HEAD + "<title>%s</title>" + LINK_STYLE + """<main><h1>%s</h1><p>%s</p><p><a class=go href="%s">Open PiMC Launcher</a></p>
<p>Nothing happens? <a href="https://github.com/chezz24133/pi-mc-launcher/releases/latest">Get PiMC Launcher</a> and start it once.</p></main>"""


def server_address(text: Any) -> str:
    """The address of a Minecraft server that others can reach too, or nothing. Not this computer itself."""
    match = SERVER_ADDRESS.fullmatch(text) if isinstance(text, str) else None
    if match is None or match[2] and not 0 < int(match[2]) < 65536 or match[1].lower().rstrip(".").endswith("localhost"):
        return ""
    ip = _ip(text)
    return "" if ip and (ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local) else text


def _ip(address: str) -> Any:
    match = SERVER_ADDRESS.fullmatch(address)
    try:
        ip = ipaddress.ip_address(match[1].strip("[]")) if match else None
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def at_home(address: str) -> bool:
    """Only reachable in the leader's own network."""
    ip = _ip(address)
    name = address.rsplit(":", 1)[0].lower().rstrip(".")
    return not ip.is_global if ip else "." not in name or name.endswith((".local", ".lan", ".internal", ".home.arpa"))


def clean(text: Any, longest: int) -> str:
    """One line without color codes, control characters or tricks with the reading direction."""
    return UNSEEN.sub(" ", text if isinstance(text, str) else "").strip()[:longest]


class Refused(Exception):
    """Shown to the player."""


def emote_name(digest: bytes) -> str:
    """Emotes that players added are named after what is in them."""
    return "my_" + "".join(chr(97 + (b >> 4)) + chr(97 + (b & 15)) for b in digest[:10])


class Bucket:
    """Allows a burst, then a steady rate."""

    def __init__(self, burst: float, per_second: float) -> None:
        self.burst, self.rate = burst, per_second
        self.left, self.at = burst, time.monotonic()

    def take(self, amount: float = 1) -> bool:
        now = time.monotonic()
        self.left = min(self.burst, self.left + (now - self.at) * self.rate)
        self.at = now
        if self.left < amount:
            return False
        self.left -= amount
        return True


class Store:
    """What has to survive a restart."""

    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(folder / "friends.db", isolation_level=None, timeout=10)
        self.db.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS players(id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE, banned INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS names ON players(name);
            -- friends are stored in both directions
            CREATE TABLE IF NOT EXISTS friends(a TEXT, b TEXT, PRIMARY KEY(a, b)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS requests(sender TEXT, receiver TEXT, PRIMARY KEY(sender, receiver)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS blocks(a TEXT, b TEXT, PRIMARY KEY(a, b)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS waiting(receiver TEXT, sender TEXT, at INTEGER, text TEXT);
            CREATE INDEX IF NOT EXISTS mail ON waiting(receiver, at);
            CREATE TABLE IF NOT EXISTS faces(player TEXT PRIMARY KEY, face TEXT NOT NULL) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS keys(player TEXT, key TEXT, seen INTEGER, web INTEGER, PRIMARY KEY(player, key)) WITHOUT ROWID;
            """
        )
        if "box" not in {row[1] for row in self.all("PRAGMA table_info(waiting)")}:
            self.db.execute("ALTER TABLE waiting ADD COLUMN box TEXT")

    def all(self, sql: str, *args: Any) -> List[tuple]:
        return self.db.execute(sql, args).fetchall()

    def ids(self, sql: str, *args: Any) -> Set[str]:
        return {row[0] for row in self.all(sql, *args)}

    def count(self, sql: str, *args: Any) -> int:
        return self.all(sql, *args)[0][0]

    def seen(self, player: str, name: str) -> None:
        self.db.execute("DELETE FROM players WHERE name=? AND id<>? AND banned=0", (name, player))  # someone renamed
        self.db.execute(
            "INSERT INTO players(id, name) VALUES(?, ?) ON CONFLICT(id) DO UPDATE SET name=excluded.name", (player, name)
        )

    def name(self, player: str) -> str:
        row = self.all("SELECT name FROM players WHERE id=?", player)
        return row[0][0] if row else "Unknown player"

    def face(self, player: str) -> str:
        row = self.all("SELECT face FROM faces WHERE player=?", player)
        return row[0][0] if row else ""

    def keys(self, player: str) -> List[str]:
        return [row[0] for row in self.all("SELECT key FROM keys WHERE player=? ORDER BY key", player)]

    def find(self, name: str) -> Optional[str]:
        row = self.all("SELECT id FROM players WHERE name=?", name)
        return row[0][0] if row else None

    def banned(self, player: str) -> bool:
        return bool(self.count("SELECT count(*) FROM players WHERE id=? AND banned=1", player))

    def friends(self, player: str) -> Set[str]:
        return self.ids("SELECT b FROM friends WHERE a=?", player)

    def blocked(self, a: str, b: str) -> bool:
        return bool(self.count("SELECT count(*) FROM blocks WHERE (a=? AND b=?) OR (a=? AND b=?)", a, b, b, a))


class Socket:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, limit: int) -> None:
        self.reader, self.writer = reader, writer
        self.joiner = ws.Joiner(limit)
        self.limit = limit

    async def receive(self, timeout: Optional[float] = PING_SECONDS * 3) -> tuple:
        while True:
            message = await asyncio.wait_for(self._frame(), timeout)
            if message is None:
                continue
            kind, data = message
            if kind == ws.PING:
                self.send(ws.PONG, data)
            elif kind == ws.CLOSE:
                raise ws.Closed("Closed")
            else:
                return message

    async def _frame(self) -> Optional[tuple]:
        first, second = await self.reader.readexactly(2)
        size = second & 127
        if size == 126:
            size = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif size == 127:
            size = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        if not second & 128 or size > self.limit:
            raise ws.Closed("Bad frame")
        mask = await self.reader.readexactly(4)
        data = ws.apply_mask(await self.reader.readexactly(size), mask)
        return self.joiner.add(bool(first & 128), first & 15, data)

    def send(self, kind: int, data: bytes) -> None:
        if not self.writer.is_closing():
            self.writer.write(ws.encode(kind, data, masked=False))

    def close(self, why: str = "") -> None:
        if not self.writer.is_closing():
            self.send(ws.CLOSE, struct.pack("!H", 1000) + why.encode()[:120])
            self.writer.close()


class EmoteLine:
    """An emote with a long sound, on its way from one player to all who wait for it."""

    def __init__(self, size: int, expected: int) -> None:
        self.size, self.expected = size, expected
        self.takers: List[Socket] = []
        self.ready = asyncio.Event()  # all of them are here
        self.begun = False


class Gift:
    """A picture or a place for the title screen, for everyone who was in the party at that moment."""

    def __init__(self, me: "Connection", what: str, name: str, size: int, party: Set[str], link: bool = False) -> None:
        self.id = secrets.token_urlsafe(9)
        self.owner, self.owner_name = me.player, me.name
        self.what, self.name, self.size, self.party = what, name, size, party
        self.file = b""
        self.link = link  # it has a page that anyone with its address can open
        self.until = time.monotonic() + (LINK_SECONDS if link else GIFT_SECONDS)

    def kind(self) -> Optional[tuple]:
        """What a browser may take it for, and the ending. Only what it really is."""
        if self.what == "clip" and self.file.startswith(b"\x1a\x45\xdf\xa3"):
            return "video/webm", ".webm"
        if self.what == "picture" and self.file.startswith(b"\xff\xd8\xff"):
            return "image/jpeg", ".jpg"
        return None


class Connection:
    """One signed-in launcher or game."""

    def __init__(self, socket: Socket, player: str, name: str, kind: str, calls: bool) -> None:
        self.socket, self.player, self.name, self.kind = socket, player, name, kind
        self.calls = calls or kind != "launcher"
        self.cookie = ""  # of the website
        self.key = ""  # its public one, if it knows encryption
        self.keys_told: Dict[str, List[str]] = {}
        self.orders = Bucket(30, 5)
        self.talk = Bucket(6, 1)
        self.dances = Bucket(6, 1)
        self.moves = Bucket(10, 1)
        self.asks = Bucket(6, 1 / 5)  # for the mods of a world, a long answer
        self.props: Optional[tuple] = None  # screens, camera and video in the world, and since when
        self.near: Set[str] = set()  # who this game says is on the same Minecraft server
        self.here: Set[str] = set()  # those of them who say the same, as last told
        self.emote: Optional[tuple] = None  # which one, and since when
        self.emote_asks = Bucket(20, 1 / 3)  # for emotes that others added
        self.emote_gifts = Bucket(6, 1 / 20)  # files this game sent us
        self.pings = Bucket(6, 1)
        self.song: Optional[dict] = None  # what plays on the phone or computer, for the party
        self.songs = Bucket(6, 1 / 4)
        self.wishes = Bucket(5, 1 / 5)  # songs for the screen of another one
        self.gifts = Bucket(4, 1 / 15)
        self.gift_asks = Bucket(20, 1 / 3)

    def send(self, kind: str, /, **data: Any) -> None:
        transport = self.socket.writer.transport
        if transport.get_write_buffer_size() > 1 << 20:
            transport.abort()  # it stopped reading
            return
        self.socket.send(ws.TEXT, json.dumps({"t": kind, **data}, ensure_ascii=False).encode())


class World:
    def __init__(self, host: Connection) -> None:
        self.host = host
        self.title = self.version = ""
        self.players = self.most = 1
        self.public = False
        self.tunnels = 0
        self.mods: List[dict] = []
        self.mods_told = False  # all of them
        self.code = secrets.token_urlsafe(9)  # whoever has it may come in
        self.guests: Set[str] = set()  # who used it


class Party:
    def __init__(self, leader: str) -> None:
        self.members = [leader]  # the first one leads
        self.invited: Dict[str, str] = {}  # who, and who asked them
        self.code = secrets.token_urlsafe(9)  # whoever has it can join while the party is public
        self.public = False
        self.most = MOST_IN_PARTY
        self.removed: Set[str] = set()  # by the leader; they can't come back by themselves
        self.goal: Optional[dict] = None  # the server or world the leader is in
        self.voice: Optional[Call] = None  # who talks to the whole party. Everyone chooses that for themselves


class Caller:
    """One player in a call."""

    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.shows = ""
        self.mic = True
        self.secret = secrets.token_urlsafe(24)
        self.nonce = ""  # what the others need to send it their keys for this call
        self.media: Optional[Socket] = None
        self.rate = Bucket(*MEDIA_RATE)


class Call:
    """Nothing in it is kept: sound and pictures only pass through."""

    def __init__(self, party: Optional[Party] = None) -> None:
        self.party = party  # whose voice chat this is. It stays open with only one player in it
        self.members: Dict[str, Caller] = {}
        self.ringing: Dict[str, tuple] = {}  # who: when it stops, and who called them


class Ticket:
    """One connection from a guest into a hosted world. Each side gets its own secret."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.sides: Dict[str, Socket] = {}
        self.ready = asyncio.Event()
        self.over = asyncio.Event()


class FriendsServer:
    def __init__(self, folder: Path, session_url: str = SESSION_URL, **addresses: str) -> None:
        self.store = Store(folder)
        self.folder = folder
        self.clean = clean
        self.web = website.Website(self.store, folder, **addresses)
        self.web.on_link = self._linked
        self.web.on_unlink = self._unlinked
        self.views: Dict[str, Bucket] = {}
        self.session_url = session_url
        self.online: Dict[str, List[Connection]] = defaultdict(list)
        self.worlds: Dict[str, World] = {}
        self.parties: Dict[str, Party] = {}
        self.calls: Dict[str, Call] = {}  # by player
        self.media_rate = Bucket(*ALL_MEDIA_RATE)
        self.tickets: Dict[str, tuple] = {}  # secret -> (ticket, side)
        self.emotes: Dict[str, bytes] = {}  # the files of added ones, the one used last at the end
        self.emote_rate = Bucket(*EMOTE_RATE)
        self.gifts: Dict[str, Gift] = {}  # the oldest first
        self.links: Dict[str, Gift] = {}  # those with a page, the oldest first
        self.link_rate = Bucket(*LINK_RATE)
        self.gift_tickets: Dict[str, tuple] = {}  # secret -> (gift, whether we get it, until when)
        self.emote_tickets: Dict[str, tuple] = {}  # secret -> (which one, whether we get it, until when)
        self.emote_lines = 0
        self.emote_waiting: Dict[str, dict] = {}  # which one -> who waits for it, until when
        self.addresses: Counter = Counter()
        self.sign_ins: Dict[str, Bucket] = {}
        self.total = 0
        self.changed: Set[str] = set()
        self.wake = asyncio.Event()

    # Connections

    async def serve(self, port: int) -> asyncio.Server:
        self.jobs = [asyncio.create_task(self._push_states()), asyncio.create_task(self._housekeeping())]
        return await asyncio.start_server(self._client, "127.0.0.1", port, limit=1 << 18)

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        address = ""
        self.total += 1
        try:
            request = (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)).decode("latin-1").split("\r\n")
            path = (request[0].split() + ["", ""])[1]
            headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in request[1:])}
            # Only the tunnel on this computer can connect, so this header can be trusted
            address = headers.get("cf-connecting-ip", "local")
            self.addresses[address] += 1
            crowded = self.total > MOST_CONNECTIONS or address != "local" and self.addresses[address] > MOST_PER_ADDRESS
            key = headers.get("sec-websocket-key", "")
            if path.startswith("/party/") and not crowded:
                body = self._party_page(path.removeprefix("/party/")).encode()
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\n"
                    b"Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'\r\nReferrer-Policy: no-referrer\r\n"
                    b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body
                )
                await writer.drain()
                return
            if path.startswith(("/clip/", "/world/", "/modpack/")) and not crowded:
                if address != "local" and not self.views.setdefault(address, Bucket(*PAGE_VIEWS)).take():
                    writer.write(b"HTTP/1.1 503 Busy\r\nContent-Type: text/plain\r\nContent-Length: 5\r\nConnection: close\r\n\r\nBusy\n")
                else:
                    await self._link_page(writer, path.split("?")[0], headers, request[0].startswith("HEAD "))
                await asyncio.wait_for(writer.drain(), 60)
                return
            busy = crowded or address != "local" and not self.views.setdefault(address, Bucket(*PAGE_VIEWS)).take()
            if path not in ("/ws", "/web", "/tunnel", "/media", "/emote", "/gift", "/dev") or not key or busy:
                if busy:
                    writer.write(b"HTTP/1.1 503 Busy\r\nContent-Type: text/plain\r\nContent-Length: 5\r\nConnection: close\r\n\r\nBusy\n")
                else:
                    writer.write(await self.web.answer(path, headers))
                await writer.drain()
                return
            writer.write(
                "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {ws.accept_key(key)}\r\n\r\n".encode()
            )
            if path in ("/ws", "/dev"):
                socket = Socket(reader, writer, 1 << 13)
                if address != "local" and not self.sign_ins.setdefault(address, Bucket(*SIGN_INS)).take():
                    await socket.receive(LOGIN_SECONDS)  # closing with something unread could cut off the reason
                    return socket.close("Too many sign-ins. Wait a minute.")
                await (self._developer(socket) if path == "/dev" else self._player(socket))
            elif path == "/web":
                await self._visitor(Socket(reader, writer, 1 << 13), headers)
            elif path == "/media":
                await self._media(Socket(reader, writer, MEDIA_FRAME))
            elif path == "/emote":
                await self._emote_file(Socket(reader, writer, MEDIA_FRAME))
            elif path == "/gift":
                await self._gift_file(Socket(reader, writer, MEDIA_FRAME))
            else:
                await self._tunnel(Socket(reader, writer, TUNNEL_FRAME))
        except (OSError, EOFError, ValueError, TypeError, RecursionError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            pass  # gone, or not speaking our language
        finally:
            self.total -= 1
            if address:
                self.addresses[address] -= 1
                if not self.addresses[address]:
                    del self.addresses[address]
            writer.close()

    async def _sign_in(self, socket: Socket) -> Optional[tuple]:
        """The player as Mojang knows them, what they said first and last, and what they had to prove it with."""
        async with asyncio.timeout(LOGIN_SECONDS):
            hello = json.loads((await socket.receive())[1])
            if not isinstance(hello, dict) or not NAME.fullmatch(str(hello.get("name"))):
                return socket.close("Hello is missing")
            # A Minecraft server can only ask players for a hexadecimal id, so it can't use this one to sign in as them
            proof = "pimc-" + secrets.token_hex(16)
            socket.send(ws.TEXT, json.dumps({"t": "prove", "id": proof}).encode())
            proved = (await socket.receive())[1]
            player = await asyncio.to_thread(self._ask_mojang, hello["name"], proof)
        if player is None:
            return socket.close("Mojang doesn't know this login. Sign in with your Microsoft account.")
        return player, hello, proved, proof

    async def _player(self, socket: Socket) -> None:
        found = await self._sign_in(socket)
        if found is None:
            return
        player, hello = found[:2]
        me = Connection(socket, player["id"], player["name"], "game" if hello.get("kind") == "game" else "launcher", hello.get("calls") is True)
        self.store.seen(me.player, me.name)
        await self._listen(me)

    async def _developer(self, socket: Socket) -> None:
        """The developer's menu. It isn't a player who is online, and everyone else gets the same answer: no."""
        found = await self._sign_in(socket)
        if found is None:
            return
        player, _, proved, proof = found
        told = json.loads(proved)
        if not dev_menu.knows_key(self.folder, proof, player["id"], told.get("code") if isinstance(told, dict) else None):
            print(f"dev menu: {player['name']} was refused", flush=True)
            return socket.close("This menu is not for you.")
        menu, orders = dev_menu.DevMenu(self, player["id"]), Bucket(30, 5)
        socket.send(ws.TEXT, json.dumps({"t": "welcome", "id": player["id"], "name": player["name"]}).encode())
        while True:
            kind, data = await socket.receive()
            if kind != ws.TEXT:
                continue
            try:
                if not orders.take():
                    raise Refused("Slow down a little.")
                answer = menu.order(json.loads(data))
            except (Refused, dev_menu.Refused) as no:
                answer = {"t": "error", "text": str(no)}
            socket.send(ws.TEXT, json.dumps(answer, ensure_ascii=False).encode())

    async def _visitor(self, socket: Socket, headers: Dict[str, str]) -> None:
        """A page of the website. The cookie tells who it is."""
        found = self.web.visitor(headers) if self.web.from_here(headers) else None
        if found is None:
            return socket.close("Sign in")
        me = Connection(socket, found[0], self.store.name(found[0]), "web", True)
        me.cookie = found[1]
        await self._listen(me)

    async def _listen(self, me: Connection) -> None:
        socket = me.socket
        if self.store.banned(me.player):
            return socket.close("You are banned from this server.")
        if len(self.online[me.player]) >= MOST_PER_PLAYER:
            self.online[me.player][0].socket.close("Signed in somewhere else")
        self.online[me.player].append(me)
        me.send("welcome", id=me.player, name=me.name, emotes=True, pings=True, gifts=True, songs=True, clips=self.web.site, keys=True)
        self._touch_circle(me.player)
        self._deliver(me)
        try:
            while True:
                kind, data = await socket.receive()
                if kind != ws.TEXT:
                    continue
                if not me.orders.take():
                    me.send("error", text="Slow down a little.")
                    await asyncio.sleep(1)
                    continue
                order = json.loads(data)
                kind = str(order.get("t")) if isinstance(order, dict) else ""
                act = getattr(self, "do_" + kind, None) if me.kind != "web" or kind in WEB_ORDERS else None
                try:
                    if act:
                        act(me, order)
                except Refused as no:
                    me.send("error", text=str(no))
        finally:
            self._gone(me)

    def _ask_mojang(self, name: str, proof: str) -> Optional[dict]:
        url = self.session_url + "?" + urllib.parse.urlencode({"username": name, "serverId": proof})
        try:
            with urllib.request.urlopen(url, timeout=10) as answer:
                player = json.load(answer) if answer.status == 200 else {}
        except (OSError, ValueError):
            return None
        good = PLAYER_ID.fullmatch(str(player.get("id"))) and NAME.fullmatch(str(player.get("name")))
        return player if good else None

    def _gone(self, me: Connection) -> None:
        self._touch_circle(me.player)
        mine = self.online[me.player]
        mine.remove(me)
        self._look_around(me.near)
        world = self.worlds.get(me.player)
        if world and world.host is me:
            self._close_world(me.player)
        call = self.calls.get(me.player)
        if call and call.members[me.player].connection is me:
            self._hang_up(me.player)
        if not self._phones(me.player):
            self._stop_ringing(me.player)
        party = self.parties.get(me.player)
        if party and party.members[0] == me.player and me.kind == "game" and not self._games(me.player):
            party.goal = None
        if not mine:
            del self.online[me.player]
            self._leave(me.player)

    async def _housekeeping(self) -> None:
        while True:
            await asyncio.sleep(PING_SECONDS)
            for connections in list(self.online.values()):
                for c in list(connections):
                    if self.store.banned(c.player):
                        c.socket.close("You are banned from this server.")
                    c.socket.send(ws.PING, b"")
            for ticket, side in list(self.tickets.values()):
                for socket in ticket.sides.values():
                    socket.send(ws.PING, b"")
            for call in self._all_calls():
                for caller in call.members.values():
                    if caller.media:
                        caller.media.send(ws.PING, b"")
            self._end_links()
            self.sign_ins = {a: b for a, b in self.sign_ins.items() if time.monotonic() - b.at < b.burst / b.rate}
            self.views = {a: b for a, b in self.views.items() if time.monotonic() - b.at < b.burst / b.rate}
            self.web.clean_up()
            self.gifts = {k: g for k, g in self.gifts.items() if g.until > time.monotonic()}
            self.gift_tickets = {k: t for k, t in self.gift_tickets.items() if t[2] > time.monotonic()}
            self.emote_tickets = {k: t for k, t in self.emote_tickets.items() if t[2] > time.monotonic()}
            self.emote_waiting = {k: w for k, w in self.emote_waiting.items() if max(w.values()) > time.monotonic()}
            self.store.db.execute("DELETE FROM waiting WHERE at<?", (int(time.time()) - KEEP_WAITING,))
            self.store.db.execute("DELETE FROM keys WHERE seen<?", (int(time.time()) - KEEP_KEYS,))

    # What everyone sees

    def _touch(self, *players: str) -> None:
        self.changed.update(players)
        self.wake.set()

    def _touch_circle(self, player: str) -> None:
        """The player and everyone who can see them."""
        party = self.parties.get(player)
        self._touch(player, *self.store.friends(player), *(party.members if party else ()))

    def _touch_viewers(self, world: World, was_public: bool = False) -> None:
        if world.public or was_public:
            self._touch(*self.online)
        self._touch_circle(world.host.player)
        self._touch(*world.guests)

    async def _push_states(self) -> None:
        while True:
            await self.wake.wait()
            await asyncio.sleep(GROUP_SECONDS)
            self.wake.clear()
            players, self.changed = self.changed, set()
            public = [w for w in self.worlds.values() if w.public]
            for player in players:
                if player in self.online:
                    state = self._state(player, public)
                    for c in self.online[player]:
                        self._tell_keys(c)  # first, so that nobody writes to a friend without theirs
                        c.send("state", **state)

    def _status(self, player: str) -> str:
        if player in self.worlds:
            return "hosting"
        kinds = {c.kind for c in self.online.get(player, ())}
        return "game" if "game" in kinds else "launcher" if kinds else "offline"  # older launchers don't know another one for the website

    def _on_the_web(self, player: str) -> bool:
        """And nowhere else."""
        return {c.kind for c in self.online.get(player, ())} == {"web"}

    def _state(self, player: str, public: List[World]) -> Dict[str, Any]:
        def people(ids: Any) -> List[dict]:
            return [{"id": i, "name": self.store.name(i)} for i in ids]

        friends = self.store.friends(player)
        shown = [{**p, "status": self._status(p["id"]), "web": self._on_the_web(p["id"])} for p in people(friends)]
        shown.sort(key=lambda p: (p["status"] == "offline", p["name"].lower()))
        party = self.parties.get(player)
        close = friends | {i for i in (party.members if party else ()) if self._trusts(player, i)}
        near = [w for i, w in self.worlds.items() if i in close or i == player or player in w.guests]
        blocks = self.store.ids("SELECT b FROM blocks WHERE a=? UNION SELECT a FROM blocks WHERE b=?", player, player)
        far = [w for w in public if w not in near and w.host.player not in blocks][:MOST_PUBLIC]
        return {
            "web": {"site": self.web.site, "discord": self.web.linked(player)} if self.web.ready else None,
            "friends": shown,
            "requests": people(self.store.ids("SELECT sender FROM requests WHERE receiver=?", player)),
            "sent": people(self.store.ids("SELECT receiver FROM requests WHERE sender=?", player)),
            "blocked": people(self.store.ids("SELECT b FROM blocks WHERE a=?", player)),
            "party": [
                {**p, "status": self._status(p["id"]), "face": self.store.face(p["id"]), "song": self._song(p["id"])} for p in people(party.members)
            ]
            if party
            else [],
            "group": {
                "code": party.code,
                "public": party.public,
                "most": party.most,
                "voice": list(party.voice.members) if party.voice else [],
            }
            if party
            else None,
            "face": self.store.face(player),
            "parties": [
                {"code": p.code, "id": p.members[0], "name": self.store.name(p.members[0]), "members": len(p.members), "most": p.most}
                for p in self._all_parties()
                if p.public and p is not party and player not in p.removed and len(p.members) < p.most and not blocks & set(p.members)
            ][:MOST_PARTIES],
            "invites": people(p.members[0] for p in self._all_parties() if player in p.invited),
            "worlds": [
                {
                    "host": w.host.player,
                    "name": w.host.name,
                    "title": w.title,
                    "version": w.version,
                    "players": w.players,
                    "most": w.most,
                    "public": w.public,
                    "friend": w in near,
                }
                for w in near + far
            ],
        }

    def _song(self, player: str) -> Optional[dict]:
        return next((c.song for c in self.online.get(player, ()) if c.song), None)

    def _all_parties(self) -> List[Party]:
        return list({id(p): p for p in self.parties.values()}.values())

    def _tell(self, player: str, kind: str, /, **data: Any) -> bool:
        for c in self.online.get(player, ()):
            c.send(kind, **data)
        return player in self.online

    # Encryption

    def do_key(self, me: Connection, order: dict) -> None:
        """This device can read encrypted messages. Others get its public key."""
        key = order.get("key")
        if not isinstance(key, str) or not KEY.fullmatch(key) or me.key:
            raise Refused("That is not a key.")
        me.key = key
        fresh = key not in self.store.keys(me.player)
        self.store.db.execute("INSERT OR REPLACE INTO keys VALUES(?, ?, ?, ?)", (me.player, key, int(time.time()), bool(me.cookie)))
        self.store.db.execute(
            "DELETE FROM keys WHERE player=? AND key NOT IN (SELECT key FROM keys WHERE player=? ORDER BY seen DESC LIMIT ?)",
            (me.player, me.player, MOST_KEYS),
        )
        self._tell_keys(me)
        if fresh:
            self._touch_circle(me.player)
        self._deliver(me)

    def _tell_keys(self, c: Connection) -> None:
        if not c.key:
            return
        party = self.parties.get(c.player)
        keys = {i: self.store.keys(i) for i in {c.player, *self.store.friends(c.player), *(party.members if party else ())}}
        keys = {i: k for i, k in keys.items() if k}
        if keys != c.keys_told:
            c.keys_told = keys
            c.send("keys", of=keys)

    @staticmethod
    def _box(order: dict) -> Optional[dict]:
        """A locked box, if it looks like one. Nobody here can tell what is in it."""
        box = order.get("box")
        if box is None:
            return None
        good = isinstance(box, dict) and box.get("v") == 1 and all(isinstance(box.get(k), str) and like.fullmatch(box[k]) for k, like in BOX.items())
        keys = box.get("k") if good else None
        if not isinstance(keys, dict) or not 0 < len(keys) <= MOST_IN_PARTY * MOST_KEYS + 1:
            raise Refused("That is not an encrypted message.")
        if not all(DEVICE.fullmatch(i) and isinstance(k, str) and WRAPPED.fullmatch(k) for i, k in keys.items()):
            raise Refused("That is not an encrypted message.")
        return {"v": 1, **{k: box[k] for k in BOX}, "k": keys}

    @staticmethod
    def _opens(c: Connection, box: dict) -> bool:
        return bool(c.key) and hashlib.sha256(base64.b64decode(c.key)).hexdigest()[:16] in box["k"]

    def _tell_box(self, player: str, box: dict, **message: Any) -> bool:
        """Returns whether a device that can read it got it."""
        for c in self.online.get(player, ()):
            if c.key:
                c.send("say", box=box, **message)
            else:
                c.send("say", text="(Encrypted. Update PiMC Launcher to read it)", **message)
        return any(self._opens(c, box) for c in self.online.get(player, ()))

    def do_call_ready(self, me: Connection, order: dict) -> None:
        """Others in the call can send their keys for it now."""
        call, nonce = self.calls.get(me.player), order.get("nonce")
        if call and call.members[me.player].connection is me and me.key and isinstance(nonce, str) and NONCE.fullmatch(nonce):
            call.members[me.player].nonce = nonce
            self._show_call(call)

    def do_call_key(self, me: Connection, order: dict) -> None:
        other, box, call = self._who(order), self._box(order), self.calls.get(me.player)
        if box and call and call.members[me.player].connection is me and other in call.members:
            call.members[other].connection.send("call_key", box=box, **{"from": me.player})

    # The website

    def do_link(self, me: Connection, order: dict) -> None:
        """An address where this player can link a Discord account. Whoever opens it links theirs, so only the player gets it."""
        if not self.web.ready:
            raise Refused("Signing in with Discord is not set up on this server yet.")
        if not me.asks.take():
            raise Refused("Wait a moment before you try again.")
        try:
            me.send("link", url=f"{self.web.auth}/launcher?code={self.web.links.add(me.player)}")
        except website.Refused as no:
            raise Refused(str(no)) from None

    def do_unlink(self, me: Connection, order: dict) -> None:
        self.web.unlink(me.player)
        me.send("note", text="Discord is not linked any more")

    def _linked(self, player: str, text: str) -> None:
        self._tell(player, "note", text=text)
        self._touch(player)

    def _unlinked(self, player: str) -> None:
        self.store.db.execute("DELETE FROM keys WHERE player=? AND web=1", (player,))  # nobody writes to those browsers again
        self._touch_circle(player)
        for c in list(self.online.get(player, ())):
            if c.kind == "web":
                c.socket.close("Sign in")
        self._touch(player)

    def do_signout(self, me: Connection, order: dict) -> None:
        if me.cookie:
            self.store.db.execute("DELETE FROM keys WHERE player=? AND key=?", (me.player, me.key))  # the browser forgets its one too
            self.web.sign_out(me.cookie)
            for c in list(self.online[me.player]):
                if c.cookie == me.cookie:  # other tabs of the same browser too
                    c.socket.close("Sign in")

    # Friends

    def _who(self, order: dict) -> str:
        who = order.get("id")
        if not isinstance(who, str) or not PLAYER_ID.fullmatch(who):
            raise Refused("Who?")
        return who

    def do_add(self, me: Connection, order: dict) -> None:
        name = clean(order.get("name"), 16)
        other = self.store.find(name) if NAME.fullmatch(name) else None
        if other is None:
            raise Refused(f"{name or 'This player'} has never turned on Friends in PiMC Launcher or Pi Client.")
        if other == me.player:
            raise Refused("That is you.")
        if other in self.store.friends(me.player):
            raise Refused(f"{name} is already your friend.")
        if self.store.count("SELECT count(*) FROM blocks WHERE a=? AND b=?", me.player, other):
            raise Refused(f"You blocked {name}. Unblock them first.")
        if self.store.count("SELECT count(*) FROM requests WHERE sender=? AND receiver=?", other, me.player):
            return self.do_accept(me, {"id": other})
        if self.store.count("SELECT count(*) FROM requests WHERE sender=?", me.player) >= MOST_REQUESTS:
            raise Refused("You have too many open requests.")
        # Someone who blocked you gets nothing, and you aren't told
        if not self.store.blocked(me.player, other):
            self.store.db.execute("INSERT OR IGNORE INTO requests VALUES(?, ?)", (me.player, other))
            self._tell(other, "note", text=f"{me.name} wants to be friends")
        me.send("note", text=f"Asked {self.store.name(other)}")
        self._touch(me.player, other)

    def do_accept(self, me: Connection, order: dict) -> None:
        other = self._who(order)
        if not self.store.count("SELECT count(*) FROM requests WHERE sender=? AND receiver=?", other, me.player):
            raise Refused("There is no such request any more.")
        self._befriend(me.player, other)
        self._tell(other, "note", text=f"{me.name} is now your friend")

    def _befriend(self, a: str, b: str) -> None:
        if any(len(self.store.friends(player)) >= MOST_FRIENDS for player in (a, b)):
            raise Refused("One of you has too many friends already.")
        self._forget_requests(a, b)
        self.store.db.execute("INSERT OR IGNORE INTO friends VALUES(?, ?), (?, ?)", (a, b, b, a))
        self._touch(a, b)

    def _forget_requests(self, a: str, b: str) -> None:
        self.store.db.execute("DELETE FROM requests WHERE (sender=? AND receiver=?) OR (sender=? AND receiver=?)", (a, b, b, a))

    def do_decline(self, me: Connection, order: dict) -> None:
        """Says no to a request, or takes your own back."""
        other = self._who(order)
        self._forget_requests(me.player, other)
        self._touch(me.player, other)

    def do_remove(self, me: Connection, order: dict) -> None:
        self._part(me.player, self._who(order))

    def _part(self, a: str, b: str) -> None:
        self._forget_requests(a, b)
        self.store.db.execute("DELETE FROM friends WHERE (a=? AND b=?) OR (a=? AND b=?)", (a, b, b, a))
        self.store.db.execute("DELETE FROM waiting WHERE (sender=? AND receiver=?) OR (sender=? AND receiver=?)", (a, b, b, a))
        self._touch(a, b)

    def do_block(self, me: Connection, order: dict) -> None:
        other = self._who(order)
        if other == me.player:
            raise Refused("That is you.")
        if self.store.count("SELECT count(*) FROM blocks WHERE a=?", me.player) >= 500:
            raise Refused("You blocked too many players.")
        self.do_remove(me, order)
        self.store.db.execute("INSERT OR IGNORE INTO blocks VALUES(?, ?)", (me.player, other))
        party = self.parties.get(me.player)
        if party and party.invited.pop(other, None):
            self._end_if_alone(party)
        elif party and other in party.members and party.members[0] == me.player:
            party.removed.add(other)
            self._leave(other)
        elif party and other in party.members:
            self._leave(me.player)
        call = self.calls.get(me.player)
        if call and (other in call.members or other in call.ringing):
            self._hang_up(me.player)
        call = self.calls.get(other)
        if call and me.player in call.ringing:
            self._stop_ringing(me.player, call)
        self._look_around({me.player, other})
        self._touch(me.player, other)

    def do_unblock(self, me: Connection, order: dict) -> None:
        other = self._who(order)
        self.store.db.execute("DELETE FROM blocks WHERE a=? AND b=?", (me.player, other))
        self._touch(me.player, other)
        self._look_around({me.player, other})

    # Chat

    def do_say(self, me: Connection, order: dict) -> None:
        text, box = clean(order.get("text"), LONGEST_TEXT), self._box(order)
        if not text and not box:
            return
        if not me.talk.take():
            raise Refused("You are writing too fast.")
        at = int(time.time())
        message = {"from": me.player, "name": me.name, "at": at}

        def tell(player: str, to: str) -> bool:
            return self._tell_box(player, box, to=to, **message) if box else self._tell(player, "say", to=to, text=text, **message)

        if order.get("to") == "party":
            party = self.parties.get(me.player)
            if party is None:
                raise Refused("You are not in a party.")
            for member in party.members:
                tell(member, "party")
            return
        to = self._who({"id": order.get("to")})
        if to not in self.store.friends(me.player):
            raise Refused("You can only write to friends.")
        if not tell(to, to):
            if self.store.count("SELECT count(*) FROM waiting WHERE receiver=? AND sender=?", to, me.player) >= MOST_WAITING:
                raise Refused(f"{self.store.name(to)} has too many unread messages from you.")
            self.store.db.execute(
                "INSERT INTO waiting(receiver, sender, at, text, box) VALUES(?, ?, ?, ?, ?)", (to, me.player, at, text, json.dumps(box) if box else None)
            )
        tell(me.player, to)

    def _deliver(self, me: Connection) -> None:
        """What came while nobody was there to read it. An encrypted message waits for a device that can open it."""
        for row, sender, at, text, box in self.store.all(
            "SELECT rowid, sender, at, text, box FROM waiting WHERE receiver=? ORDER BY at, rowid", me.player
        ):
            inside = {"box": json.loads(box)} if box else {"text": text}
            if box and not self._opens(me, inside["box"]):
                continue
            me.send("say", to=me.player, at=at, name=self.store.name(sender), **{"from": sender}, **inside)
            self.store.db.execute("DELETE FROM waiting WHERE rowid=?", (row,))

    # Parties

    def do_invite(self, me: Connection, order: dict) -> None:
        other = self._who(order)
        if other not in self.store.friends(me.player):
            raise Refused("You can only invite friends.")
        if other not in self.online:
            raise Refused(f"{self.store.name(other)} is offline.")
        party = self.parties.get(me.player)
        if party is None:
            party = self.parties[me.player] = Party(me.player)
        if other in party.members:
            raise Refused(f"{self.store.name(other)} is already in your party.")
        if other in party.removed and party.members[0] != me.player:
            raise Refused("The leader removed them from the party.")
        if len(party.members) + len(party.invited) >= party.most:
            raise Refused(f"This party has {party.most} players at most.")
        party.invited[other] = me.player
        self._tell(other, "note", text=f"{me.name} invites you to a party")
        self._touch(other, *party.members)

    def do_enter(self, me: Connection, order: dict) -> None:
        """Says yes to an invitation. The id is the leader's."""
        party = self.parties.get(self._who(order))
        if party is None or me.player not in party.invited:
            raise Refused("This invitation is no longer valid.")
        if len(party.members) >= party.most:
            raise Refused("This party is full.")
        self._come_in(me, party)

    def _come_in(self, me: Connection, party: Party) -> None:
        self._leave(me.player)
        party.invited.pop(me.player, None)
        party.removed.discard(me.player)
        party.members.append(me.player)
        self.parties[me.player] = party
        self._tell_party(party, f"{me.name} joined the party")
        for other in (c for i in party.members if i != me.player for c in self._games(i)):
            for mine in self._games(me.player):
                if other.emote:
                    self._show_emote(other, mine)
                if mine.emote:
                    self._show_emote(mine, other)
        self._show_the_way(party, me.player)

    def do_party(self, me: Connection, order: dict) -> None:
        """Changes your party, or starts one. A public one is in everyone's list, and anyone can join it."""
        party = self.parties.get(me.player)
        if party and party.members[0] != me.player:
            raise Refused("Only the leader can do that.")
        if not me.moves.take():
            raise Refused("Slow down a little.")
        public, most = order.get("public") is True, order.get("most")
        if party is None:
            if not public:
                return
            party = self.parties[me.player] = Party(me.player)
        if isinstance(most, int) and not isinstance(most, bool):
            party.most = max(2, len(party.members), min(MOST_IN_PARTY, most))
        if party.public != public:
            if public:
                party.code = secrets.token_urlsafe(9)  # links from last time don't work any more
                if party.goal and at_home(party.goal["address"] or "public.example"):
                    party.goal = None
            else:
                self._touch(*self.online)
            party.public = public
            self._tell_party(party, "The party is public now. Anyone can join it" if public else "The party is private now")
        self._tell_party(party)
        self._end_if_alone(party)

    def do_join(self, me: Connection, order: dict) -> None:
        """Into a public party, from the list or with the code from a link or Discord."""
        code = str(order.get("code"))
        party = next((p for p in self._all_parties() if p.public and PARTY_CODE.fullmatch(code) and secrets.compare_digest(p.code, code)), None)
        if party and me.player in party.members:
            return
        if party is None or me.player in party.removed or any(self.store.blocked(me.player, m) for m in party.members):
            raise Refused("This party is not open any more.")
        if len(party.members) >= party.most:
            raise Refused("This party is full.")
        if not me.asks.take():
            raise Refused("Slow down a little.")
        self._come_in(me, party)

    def _party_page(self, code: str) -> str:
        party = next((p for p in self._all_parties() if p.public and p.code == code), None)
        if party is None:
            return PARTY_PAGE % ("This party is over", "Or it is not public any more.", "closed")
        about = f"{len(party.members)} of {party.most} players. The party goes to the Minecraft servers that its leader joins."
        return PARTY_PAGE % (html.escape(self.store.name(party.members[0])) + "'s party", about, code)

    def do_at(self, me: Connection, order: dict) -> None:
        """Where the leader's game is: a server, a world of someone in Friends, or nowhere. The party goes there too."""
        party = self.parties.get(me.player)
        if me.kind != "game" or party is None or party.members[0] != me.player:
            return
        if not me.moves.take():
            raise Refused("You change servers too fast for your party.")
        host, address = order.get("host"), server_address(order.get("address"))
        world = self.worlds.get(host) if isinstance(host, str) else None
        goal = None
        if world and (host == me.player or self._may_visit(me.player, world)):
            goal = {"host": host, "address": "", "version": world.version}
        elif address and not host:
            if party.public and at_home(address):
                me.send("note", text="Your party can't follow you to a server in your own network")
            else:
                goal = {"host": "", "address": address, "version": clean(order.get("version"), 24)}
        if goal != party.goal:
            party.goal = goal
            for member in party.members[1:]:
                self._show_the_way(party, member)

    def _show_the_way(self, party: Party, member: str) -> None:
        goal = party.goal
        if goal is None or member in (party.members[0], goal["host"]):
            return
        leader = self.store.name(party.members[0])
        world = self.worlds.get(goal["host"])
        if goal["host"] and (world is None or not self._may_visit(member, world)):
            self._tell(member, "note", text=f"{leader} went to a world that you can't visit")
            return
        self._tell(member, "follow", name=leader, **goal)

    def _trusts(self, player: str, other: str) -> bool:
        """Whether being in the same party is enough to see the other's world: in a public one, only for that of the leader."""
        party = self.parties.get(player)
        return bool(party and other in party.members and (not party.public or other == party.members[0]))

    def do_refuse(self, me: Connection, order: dict) -> None:
        party = self.parties.get(self._who(order))
        if party and party.invited.pop(me.player, None):
            self._touch(me.player)
            self._end_if_alone(party)

    def do_leave(self, me: Connection, order: dict) -> None:
        self._leave(me.player)

    def do_kick(self, me: Connection, order: dict) -> None:
        other, party = self._who(order), self.parties.get(me.player)
        if party is None or party.members[0] != me.player or other not in party.members:
            raise Refused("Only the leader can do that.")
        if other != me.player:
            party.removed.add(other)
        self._leave(other)

    def _leave(self, player: str) -> None:
        if player not in self.online:
            for open_party in self._all_parties():
                if open_party.invited.pop(player, None):
                    self._end_if_alone(open_party)
        party = self.parties.pop(player, None)
        if party is None:
            return
        if party.members[0] == player:
            party.goal = None  # the next leader's game tells where that one is
        party.members.remove(player)
        if party.voice:
            self._stop_ringing(player, party.voice)
            if party.voice and player in party.voice.members:
                self._hang_up(player)
        self._touch(player)
        self._tell_party(party, f"{self.store.name(player)} left the party")
        self._end_if_alone(party)

    def _end_if_alone(self, party: Party) -> None:
        if not party.members or len(party.members) + len(party.invited) < 2 and not party.public:
            if party.public:
                self._touch(*self.online)
            for other in list(party.voice.members) if party.voice else ():
                self._hang_up(other)
            for other in party.members:
                del self.parties[other]
            self._touch(*party.members, *party.invited)

    def _tell_party(self, party: Party, text: str = "") -> None:
        for member in party.members if text else ():
            self._tell(member, "note", text=text)
        self._touch(*(self.online if party.public else ()), *party.members, *party.invited)

    # Calls

    def _all_calls(self) -> List[Call]:
        return list({id(c): c for c in self.calls.values()}.values())

    def do_call(self, me: Connection, order: dict) -> None:
        """Rings a friend or someone from your party, and brings them into the call you are in."""
        other = self._who(order)
        if not me.calls:
            raise Refused("Update the launcher to call someone.")
        party = self.parties.get(me.player)
        close = other in self.store.friends(me.player) or party and not party.public and other in party.members  # strangers can't ring you
        if other == me.player or not close or self.store.blocked(me.player, other):
            raise Refused("You can only call friends and your private party.")
        self._ring(me, other)

    def _ring(self, me: Connection, other: str) -> None:
        name = self.store.name(other)
        if not self._phones(other):
            raise Refused(f"{name} can't be called right now.")
        call = self.calls.get(me.player)
        if call and call.members[me.player].connection is not me:
            raise Refused("You are in a call somewhere else.")
        if call and (other in call.members or other in call.ringing):
            raise Refused(f"{name} is already in this call.")
        if call and call.party and other not in call.party.members:
            raise Refused(f"This is the voice chat of your party. Invite {name} to the party first.")
        if call and len(call.members) + len(call.ringing) >= MOST_IN_CALL:
            raise Refused(f"A call has {MOST_IN_CALL} players at most.")
        if not me.dances.take():
            raise Refused("Wait a moment before you call again.")
        if call is None:
            call = Call()
            self._pick_up(call, me)
        timer = asyncio.get_running_loop().call_later(RING_SECONDS, self._stop_ringing, other, call)
        call.ringing[other] = (timer, me.player)
        for c in self._phones(other):
            c.send("ring", name=me.name, **{"from": me.player})
        self._show_call(call)

    def do_voice(self, me: Connection, order: dict) -> None:
        """Into the voice chat of your party, or out of it. Nobody is rung, and nobody is in it without asking for it."""
        party = self.parties.get(me.player)
        if order.get("on") is not True:
            if party and party.voice and me.player in party.voice.members:
                self._hang_up(me.player)
            return
        if not me.calls:
            raise Refused("Update the launcher to talk to your party.")
        if party is None:
            raise Refused("You are not in a party.")
        if party.voice and me.player in party.voice.members:
            if party.voice.members[me.player].connection is not me:
                raise Refused("You are in the party voice chat somewhere else.")
            return
        if party.voice and any(self.store.blocked(me.player, i) for i in party.voice.members):
            raise Refused("Someone you blocked, or who blocked you, is in the voice chat.")
        if not me.dances.take():
            raise Refused("Wait a moment before you join again.")
        self._hang_up(me.player)  # may have been a call with others
        if party.voice is None:
            party.voice = Call(party)
            for other in party.members:
                if other != me.player:
                    self._tell(other, "note", text=f"{me.name} is in the party voice chat")
        elif me.player in party.voice.ringing:
            self._quiet(party.voice, me.player)
        self._pick_up(party.voice, me)
        self._show_call(party.voice)

    def do_face(self, me: Connection, order: dict) -> None:
        """How the face of this player moves while they talk. Empty: the game finds out from the skin."""
        face = order.get("face")
        if not isinstance(face, str) or face and not FACE.fullmatch(face):
            raise Refused("That is not a face.")
        if not me.moves.take():
            raise Refused("Wait a moment before you change your face again.")
        if face:
            self.store.db.execute("INSERT OR REPLACE INTO faces VALUES(?, ?)", (me.player, face))
        else:
            self.store.db.execute("DELETE FROM faces WHERE player=?", (me.player,))
        party, call = self.parties.get(me.player), self.calls.get(me.player)
        self._touch(me.player, *(party.members if party else ()))
        if call:
            self._show_call(call)

    def do_answer(self, me: Connection, order: dict) -> None:
        """The id is the caller's."""
        call = self.calls.get(self._who(order))
        if not me.calls or call is None or me.player not in call.ringing:
            raise Refused("This call is over.")
        if any(self.store.blocked(me.player, member) for member in call.members):
            self._stop_ringing(me.player, call)
            raise Refused("Someone you blocked, or who blocked you, is in this call.")
        self._hang_up(me.player)
        self._quiet(call, me.player)
        self._pick_up(call, me)
        self._show_call(call)

    def do_reject(self, me: Connection, order: dict) -> None:
        call = self.calls.get(self._who(order))
        if call and me.player in call.ringing:
            self._stop_ringing(me.player, call)

    def do_hangup(self, me: Connection, order: dict) -> None:
        self._hang_up(me.player)

    def do_show(self, me: Connection, order: dict) -> None:
        """What you send right now. Only for the others to see: the game itself starts and stops it."""
        call = self.calls.get(me.player)
        if call and call.members[me.player].connection is me and order.get("what") in SHOWS:
            caller = call.members[me.player]
            caller.shows, caller.mic = order["what"], order.get("mic") is True
            self._show_call(call)

    def _pick_up(self, call: Call, me: Connection) -> None:
        caller = call.members[me.player] = Caller(me)
        self.calls[me.player] = call
        me.send("media", ticket=caller.secret)
        all_ = [c.connection for c in call.members.values()]
        if len(all_) > 1 and any(c.key for c in all_):
            for c in (c for c in all_ if not c.key):
                c.send("note", text="Others in this call use encryption. Update PiMC Launcher to hear them")

    def _hang_up(self, player: str) -> None:
        call = self.calls.pop(player, None)
        if call is None:
            return
        caller = call.members.pop(player)
        caller.connection.send("call", members=[], ringing=[])  # first, or it would look like a lost connection
        if caller.media:
            caller.media.close()
        for other in [i for i, (_, by) in call.ringing.items() if by == player]:
            self._quiet(call, other)
        self._end_or_show(call)

    def _stop_ringing(self, player: str, only: Optional[Call] = None) -> None:
        for call in [only] if only else self._all_calls():
            if player in call.ringing:
                self._quiet(call, player)
                self._end_or_show(call)

    def _quiet(self, call: Call, player: str) -> None:
        timer, caller = call.ringing.pop(player)
        timer.cancel()
        for c in self._phones(player):
            c.send("ringless", **{"from": caller})

    def _end_or_show(self, call: Call) -> None:
        if call.members and (call.party or len(call.members) + len(call.ringing) > 1):
            return self._show_call(call)
        for player in list(call.ringing):
            self._stop_ringing(player, call)
        for player in list(call.members):
            self._hang_up(player)
        if call.party and call.party.voice is call:
            call.party.voice = None
            self._touch(*call.party.members)

    def _show_call(self, call: Call) -> None:
        members = [
            {"id": i, "name": c.connection.name, "shows": c.shows, "mic": c.mic, "face": self.store.face(i), "key": c.connection.key, "nonce": c.nonce}
            for i, c in call.members.items()
        ]
        ringing = [{"id": i, "name": self.store.name(i)} for i in call.ringing]
        for caller in call.members.values():
            caller.connection.send("call", members=members, ringing=ringing, party=call.party is not None)
        if call.party:
            self._touch(*call.party.members)

    async def _media(self, socket: Socket) -> None:
        """Sound and pictures of one player, to everyone else in the call. Late ones are worthless, so a slow receiver
        misses some instead of slowing the others down."""
        kind, data = await socket.receive(10)
        secret = data.decode(errors="replace") if kind == ws.TEXT else ""
        found = [(call, i) for call in self._all_calls() for i, c in call.members.items() if c.secret == secret and not c.media]
        if not found:
            return socket.close("Ticket not valid")
        call, player = found[0]
        me = call.members[player]
        me.media = socket
        try:
            while call.members.get(player) is me:
                kind, data = await socket.receive()
                if kind != ws.BINARY or len(data) < 2 or data[0] & ~LOCKED not in (SOUND, PICTURE, VIDEO_SOUND) or not me.rate.take(len(data)):
                    continue
                packet = bytes.fromhex(player) + data
                for other in list(call.members.values()):
                    if other is me or other.media is None:
                        continue
                    waiting = other.media.writer.transport.get_write_buffer_size()
                    if waiting < (1 << 16 if data[0] & ~LOCKED == PICTURE else 1 << 18) and self.media_rate.take(len(packet)):
                        other.media.send(ws.BINARY, packet)
        finally:
            me.media = None

    def _phones(self, player: str) -> List[Connection]:
        """Where this player can answer a call: games, and launchers that know calls."""
        return [c for c in self.online.get(player, ()) if c.calls]

    # Playing on the same Minecraft server

    def _games(self, player: str) -> List[Connection]:
        return [c for c in self.online.get(player, ()) if c.kind == "game"]

    def do_near(self, me: Connection, order: dict) -> None:
        """Who else is on the Minecraft server this game is on."""
        ids = order.get("ids")
        if me.kind != "game" or not isinstance(ids, list) or len(ids) > MOST_NEAR:
            raise Refused("That is not a list of players.")
        before, me.near = me.near, {i for i in ids if isinstance(i, str) and PLAYER_ID.fullmatch(i)} - {me.player}
        self._look_around(before | me.near | {me.player})

    def _look_around(self, players: Set[str]) -> None:
        """Tells these players who uses Pi Client on their server. Both have to name each other, so that nobody can ask
        whether someone who isn't there is online."""
        for player in players:
            for c in self._games(player):
                here = {i for i in c.near if any(player in o.near for o in self._games(i)) and not self.store.blocked(i, player)}
                if here == c.here:
                    continue
                new, c.here = here - c.here, here
                c.send("here", ids=sorted(here))
                for other in (o for i in new for o in self._games(i)):
                    if other.emote:
                        self._show_emote(other, c)
                    if other.props:
                        self._show_props(other, c)

    def _show_emote(self, who: Connection, to: Connection) -> None:
        name, since = who.emote or ("", time.monotonic())
        to.send("emote", id=name, age=int((time.monotonic() - since) * 1000), **{"from": who.player})

    def do_emote(self, me: Connection, order: dict) -> None:
        """Starts an emote, or stops it with an empty id."""
        name = order.get("id")
        if me.kind != "game" or not isinstance(name, str) or name and not EMOTE.fullmatch(name):
            raise Refused("There is no such emote.")
        if name and not me.dances.take():
            return
        me.emote = (name, time.monotonic()) if name else None
        party = self.parties.get(me.player)
        lobby = {i for i in party.members if i != me.player} if party else set()  # they see each other on the title screen
        for c in (c for i in me.here | lobby for c in self._games(i) if i in lobby or me.player in c.here):
            self._show_emote(me, c)

    def do_emote_get(self, me: Connection, order: dict) -> None:
        """An emote that someone here added and this game doesn't have yet. Its file comes through /emote."""
        name = order.get("id")
        if me.kind != "game" or not isinstance(name, str) or not ADDED_EMOTE.fullmatch(name) or not me.emote_asks.take():
            return
        if name in self.emotes:
            return self._emote_ticket(me, name, False)
        party = self.parties.get(me.player)
        around = me.here | set(party.members if party else ())
        owner = next((c for i in around for c in self._games(i) if c.emote and c.emote[0] == name and c is not me), None)
        if owner is None:
            return
        now = time.monotonic()
        waiting = self.emote_waiting.setdefault(name, {})
        asked = any(until > now for until in waiting.values())
        waiting[me] = now + TICKET_SECONDS
        if not asked and owner.emote_gifts.take():
            self._emote_ticket(owner, name, True)

    def _emote_ticket(self, to: Connection, name: str, give: Any) -> None:
        """give: True to get it from them, False if we have it, or the EmoteLine that it comes through."""
        secret = secrets.token_urlsafe(24)
        self.emote_tickets[secret] = (name, give, time.monotonic() + TICKET_SECONDS)
        to.send("emote_want" if give is True else "emote_file", id=name, ticket=secret)

    def _emote_waiters(self, name: str) -> List[Connection]:
        now = time.monotonic()
        waiting = self.emote_waiting.pop(name, {})
        return [c for c, end in waiting.items() if end > now and c in self.online.get(c.player, ())]

    async def _emote_piece(self, piece: bytes, takers: List[Socket]) -> None:
        """To all of them, no faster than our connection allows. Whoever can't keep up is left behind."""
        while not self.emote_rate.take(len(piece) * max(1, len(takers))):
            await asyncio.sleep(0.05)

        async def give(taker: Socket) -> None:
            try:
                taker.send(ws.BINARY, piece)
                await asyncio.wait_for(taker.writer.drain(), 30)
            except (OSError, asyncio.TimeoutError):
                taker.writer.close()

        await asyncio.gather(*(give(t) for t in list(takers)))

    async def _emote_line(self, giver: Socket, name: str, size: int) -> None:
        """Nobody has to wait until all of it is here, and we don't have to keep it."""
        if self.emote_lines >= EMOTE_LINES:
            return giver.close("Too many at once")
        waiting = self._emote_waiters(name)
        line = EmoteLine(size, len(waiting))
        for c in waiting:
            self._emote_ticket(c, name, line)
        self.emote_lines += 1
        whole = False
        try:
            if waiting:
                try:
                    await asyncio.wait_for(line.ready.wait(), EMOTE_JOIN)
                except asyncio.TimeoutError:
                    pass  # the others don't wait for them
            line.begun = True
            kept, digest, got = bytearray(), hashlib.sha256(), 0
            while got < size and line.takers:
                kind, piece = await giver.receive()
                if kind != ws.BINARY or got + len(piece) > size:
                    return giver.close("That is another file")
                digest.update(piece)
                got += len(piece)
                if size <= EMOTE_KEPT:
                    kept += piece
                await self._emote_piece(piece, line.takers)
            whole = got == size and name == emote_name(digest.digest())
            if whole and kept:
                self._keep_emote(name, bytes(kept))
            giver.close("Thank you" if whole else "Nobody waits for it")
        finally:
            self.emote_lines -= 1
            line.begun = True
            for taker in line.takers:  # they close it themselves once they have everything
                asyncio.get_running_loop().call_later(30 if whole else 0, taker.writer.close)

    def _keep_emote(self, name: str, file: bytes) -> None:
        self.emotes[name] = file
        while sum(map(len, self.emotes.values())) > EMOTE_FILES:
            del self.emotes[next(iter(self.emotes))]

    async def _emote_file(self, socket: Socket) -> None:
        """One file, from a player or to one. Nothing of it is written to the disk."""
        kind, data = await socket.receive(10)
        secret, _, size = data.decode(errors="replace").partition(" ") if kind == ws.TEXT else ("", "", "")
        name, give, until = self.emote_tickets.pop(secret, ("", False, 0))
        if until < time.monotonic():
            return socket.close("Ticket not valid")
        if isinstance(give, EmoteLine):
            if give.begun:
                return socket.close("It has begun already")
            give.takers.append(socket)
            socket.send(ws.TEXT, str(give.size).encode())
            if len(give.takers) >= give.expected:
                give.ready.set()
            try:
                await socket.receive(None)
            finally:
                give.takers.remove(socket)
            return
        if not give:
            file = self.emotes.pop(name, None)
            if file is None:
                return socket.close("It is gone")
            self.emotes[name] = file  # the last one to be forgotten
            socket.send(ws.TEXT, str(len(file)).encode())
            for at in range(0, len(file), 1 << 15):
                await self._emote_piece(file[at : at + (1 << 15)], [socket])
            await socket.receive(30)  # they close it once they have everything
            return
        if not re.fullmatch(r"[0-9]{1,12}", size) or int(size) <= 8:
            return socket.close("That is not an emote")
        if int(size) > EMOTE_FILE:
            return await self._emote_line(socket, name, int(size))
        file, most = bytearray(), int(size)
        async with asyncio.timeout(60):
            while len(file) < most:
                kind, data = await socket.receive()
                file += data if kind == ws.BINARY else b""
        if len(file) != most or name != emote_name(hashlib.sha256(file).digest()):
            return socket.close("That is another file")
        self._keep_emote(name, bytes(file))
        for c in self._emote_waiters(name):
            self._emote_ticket(c, name, False)
        socket.close("Thank you")

    # Marks in the world, and what players show to their party

    def do_ping(self, me: Connection, order: dict) -> None:
        """Marks a place for those of the party who are on the same Minecraft server."""
        if me.kind != "game" or order.get("kind") not in PINGS:
            raise Refused("There is no such mark.")
        place = self._place({**order, "yaw": 0, "pitch": 0})
        party = self.parties.get(me.player)
        if party is None or not me.pings.take():
            return
        mark = {"kind": order["kind"], "name": me.name, "from": me.player, **{k: place[k] for k in ("in", "x", "y", "z")}}
        for c in (c for i in me.here.intersection(party.members) for c in self._games(i) if me.player in c.here):
            c.send("ping", **mark)

    def do_song(self, me: Connection, order: dict) -> None:
        """What this player listens to, for the party only and never stored. Without a title: nothing."""
        if me.kind != "game":
            raise Refused("Only the game shares songs.")
        title = clean(order.get("title"), SONG)
        if title and not me.songs.take():
            return
        me.song = {"title": title, "artist": clean(order.get("artist"), SONG)} if title else None
        party = self.parties.get(me.player)
        if party:
            self._touch(*party.members)

    def do_queue(self, me: Connection, order: dict) -> None:
        """Wishes a song for the screen of someone in the party, on the same Minecraft server."""
        to, title, party = str(order.get("to")), clean(order.get("title"), SONG), self.parties.get(me.player)
        if me.kind != "game" or not title:
            raise Refused("That is no song.")
        if party is None or to not in party.members or to not in me.here:
            raise Refused("That screen is not there any more.")
        if not me.wishes.take():
            raise Refused("Wait a moment before you add more songs.")
        for c in (c for c in self._games(to) if me.player in c.here):
            c.send("queue", **{"from": me.player}, name=me.name, title=title, artist=clean(order.get("artist"), SONG))

    def do_gift(self, me: Connection, order: dict) -> None:
        """Wants to show something to the party. Its file comes through /gift."""
        size, party = order.get("size"), self.parties.get(me.player)
        if me.kind != "game" or order.get("what") not in GIFTS or isinstance(size, bool) or not isinstance(size, int) or size < 1:
            raise Refused("That can't be shared.")
        only_link = order.get("link") is True
        if only_link and order["what"] == "place":
            raise Refused("That can't be shared.")
        if not only_link and (party is None or len(party.members) < 2):
            raise Refused("There is nobody else in your party.")
        if size > (CLIP_FILE if order["what"] == "clip" else GIFT_FILE):
            raise Refused("That is too big to share.")
        if not me.gifts.take():
            raise Refused("Wait a moment before you share more.")
        link = only_link or order["what"] == "clip"  # clips play in the browser
        self._gift_ticket(me, Gift(me, order["what"], clean(order.get("name"), 80), size, set() if only_link else set(party.members), link), True)

    def do_end_link(self, me: Connection, order: dict) -> None:
        gift = self.links.get(str(order.get("id")))
        if gift and gift.owner == me.player:
            del self.links[gift.id]

    def _end_links(self) -> None:
        now = time.monotonic()
        self.links = {i: g for i, g in self.links.items() if g.until > now and not self.store.banned(g.owner)}

    def _add_link(self, gift: Gift) -> None:
        self.links[gift.id] = gift
        mine = [g.id for g in self.links.values() if g.owner == gift.owner]
        for old in mine[:-LINKS]:
            del self.links[old]
        while sum(g.size for g in self.links.values()) > LINK_FILES:
            del self.links[next(iter(self.links))]

    async def _link_page(self, writer: asyncio.StreamWriter, path: str, headers: Dict[str, str], only_head: bool) -> None:
        """What someone shared by a link, and the pages that open a world or a modpack in the launcher."""
        what, name = path.strip("/").split("/", 1)
        status, kind, more, body = "404 Not Found", "text/html; charset=utf-8", [], b""
        page = OPEN_PAGE % ("Not there", "This link is over", "It only works for a while.", "pimc://open")
        if what == "world":
            world = next((w for w in self.worlds.values() if w.code == name), None)
            if world:
                title = html.escape(f"{world.host.name}'s world")
                about = html.escape(f"{world.title}, Minecraft {world.version}")
                status, page = "200 OK", OPEN_PAGE % (title, "Join " + title, about, "pimc://world/" + world.code)
        elif what == "modpack" and PROJECT.fullmatch(name):
            status = "200 OK"
            page = OPEN_PAGE % ("Modpack", "Install a modpack", f"<b>{name}</b> from Modrinth. The launcher asks you first.", "pimc://modpack/" + name)
        elif what == "clip":
            self._end_links()
            gift = self.links.get(name.split(".")[0])
            found = gift.kind() if gift else None
            if gift and found and name == gift.id + found[1]:
                status, kind, body = "200 OK", found[0], gift.file
                more.append("Accept-Ranges: bytes")
                part = re.fullmatch(r"bytes=(\d{1,12})-(\d{0,12})", headers.get("range", ""))
                if part:  # Safari plays nothing without this, and the others need it to jump
                    first, last = int(part[1]), min(int(part[2] or len(body)), len(body) - 1)
                    if first > last:
                        status, body = "416 Range Not Satisfiable", b""
                        more.append(f"Content-Range: bytes */{gift.size}")
                    else:
                        status, body = "206 Partial Content", body[first : last + 1]
                        more.append(f"Content-Range: bytes {first}-{last}/{gift.size}")
            elif gift and found and name == gift.id:
                by, file = html.escape(gift.owner_name), f"/clip/{gift.id}{found[1]}"
                title = f"{'A clip' if gift.what == 'clip' else 'A picture'} by {by}"
                shown = f'<video src="{file}" controls autoplay muted playsinline loop></video>' if gift.what == "clip" else f'<img src="{file}" alt="">'
                about = f'<meta property="og:title" content="{title}"><meta property="og:{"video" if gift.what == "clip" else "image"}" content="{self.web.site}{file}">'
                status = "200 OK"
                page = (
                    f"{LINK_HEAD}<title>{title}</title>{about}{LINK_STYLE}<main>{shown}<p>{title}. This page ends by itself after a day.</p>"
                    '<p><a href="https://github.com/chezz24133/pi-mc-launcher">Made with PiMC Launcher</a></p></main>'
                )
        if kind.startswith("text/"):
            body = page.encode()
            more.append("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; media-src 'self'; img-src 'self'; frame-ancestors 'none'")
        lines = [f"HTTP/1.1 {status}", f"Content-Type: {kind}", f"Content-Length: {len(body)}", "Cache-Control: no-store", "Referrer-Policy: no-referrer"]
        lines += ["X-Content-Type-Options: nosniff", "X-Robots-Tag: noindex", "Connection: close", *more]
        writer.write(("\r\n".join(lines) + "\r\n\r\n").encode())
        for at in range(0, 0 if only_head else len(body), 1 << 16):
            piece = body[at : at + (1 << 16)]
            while not self.link_rate.take(len(piece)):
                await asyncio.sleep(0.05)
            writer.write(piece)
            await asyncio.wait_for(writer.drain(), 60)

    def do_gift_get(self, me: Connection, order: dict) -> None:
        gift = self.gifts.get(str(order.get("id")))
        if gift is None or me.player not in gift.party or gift.until < time.monotonic():
            raise Refused("That is not there any more.")
        if not me.gift_asks.take():
            raise Refused("Wait a moment.")
        self._gift_ticket(me, gift, False)

    def _gift_ticket(self, to: Connection, gift: Gift, give: bool) -> None:
        secret = secrets.token_urlsafe(24)
        self.gift_tickets[secret] = (gift, give, time.monotonic() + TICKET_SECONDS)
        to.send("gift_want" if give else "gift_file", id=gift.id, size=gift.size, ticket=secret)

    async def _gift_file(self, socket: Socket) -> None:
        """One file, from a player or to one. Nothing of it is written to the disk."""
        kind, data = await socket.receive(10)
        gift, give, until = self.gift_tickets.pop(data.decode(errors="replace") if kind == ws.TEXT else "", (None, False, 0))
        if gift is None or until < time.monotonic():
            return socket.close("Ticket not valid")
        if not give:
            socket.send(ws.TEXT, str(len(gift.file)).encode())
            for at in range(0, len(gift.file), 1 << 15):
                await self._emote_piece(gift.file[at : at + (1 << 15)], [socket])
            await socket.receive(30)  # they close it once they have everything
            return
        file = bytearray()
        async with asyncio.timeout(180):
            while len(file) < gift.size:
                kind, data = await socket.receive()
                file += data if kind == ws.BINARY else b""
        if len(file) != gift.size:
            return socket.close("That is another file")
        gift.file = bytes(file)
        if gift.link:
            if gift.kind() is None:
                return socket.close("That is no picture or video")
            self._add_link(gift)
            for c in self._games(gift.owner):
                c.send("shared_link", id=gift.id, name=gift.name, party=bool(gift.party))
        else:
            self.gifts[gift.id] = gift
        while sum(g.size for g in self.gifts.values()) > GIFT_FILES:
            del self.gifts[next(iter(self.gifts))]
        for member in gift.party:
            if member == gift.owner or not self.store.blocked(member, gift.owner):
                self._tell(member, "gift", id=gift.id, what=gift.what, name=gift.name, owner=gift.owner_name, **{"from": gift.owner})
        socket.close("Thank you")

    def _show_props(self, who: Connection, to: Connection) -> None:
        props, since = who.props or ({"screens": [], "camera": None, "video": None}, time.monotonic())
        to.send("props", age=int((time.monotonic() - since) * 1000), **{"from": who.player}, **props)

    def do_props(self, me: Connection, order: dict) -> None:
        """The screens and the camera this player put into the world, and the video on the screens. For the others there."""
        if me.kind != "game":
            raise Refused("Only the game has screens.")
        if not me.moves.take():
            raise Refused("Wait a moment before you change your screens again.")
        screens, camera, video = order.get("screens"), order.get("camera"), order.get("video")
        if not isinstance(screens, list) or len(screens) > MOST_SCREENS:
            raise Refused("Those are too many screens.")
        props = {
            "screens": [{**self._place(s), "shows": self._shown(s.get("shows"))} for s in screens],
            "camera": {**self._place(camera), "live": camera.get("live") is True} if camera else None,
            "video": self._video(video) if video else None,
        }
        me.props = (props, time.monotonic()) if screens or camera or video else None
        for c in (c for i in me.here for c in self._games(i) if me.player in c.here):
            self._show_props(me, c)

    @staticmethod
    def _place(thing: Any) -> dict:
        if not isinstance(thing, dict) or not DIMENSION.fullmatch(str(thing.get("in"))):
            raise Refused("That is no place in a world.")
        numbers = {k: thing.get(k) for k in ("x", "y", "z", "yaw", "pitch")}
        for value in numbers.values():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > 3.1e7:
                raise Refused("That is no place in a world.")
        return {"in": str(thing["in"]), **numbers}

    @staticmethod
    def _shown(what: Any) -> str:
        return what if isinstance(what, str) and (what == "video" or PLAYER_ID.fullmatch(what)) else ""

    @staticmethod
    def _video(video: Any) -> dict:
        if not isinstance(video, dict) or not WEB_ADDRESS.fullmatch(str(video.get("url"))):
            raise Refused("That is no web address.")
        number, at = video.get("number"), video.get("at")
        if any(isinstance(n, bool) or not isinstance(n, int) or not -1 <= n < 1 << 53 for n in (number, at)):
            raise Refused("That is no video.")
        return {"url": video["url"], "number": number, "at": at}  # at: in milliseconds, or -1 for live

    # Worlds

    def do_host(self, me: Connection, order: dict) -> None:
        """Opens a world, or updates what is shown about it."""
        if me.kind != "game":
            raise Refused("Open a world in the game first.")
        world = self.worlds.get(me.player)
        if world and world.host is not me:  # the game reconnected before the old connection was missed
            self._close_world(me.player)
            world = None
        if world is None:
            world = self.worlds[me.player] = World(me)
            me.send("hosted", link=f"{self.web.site}/world/{world.code}")
        was_public = world.public
        world.title = clean(order.get("title"), 40) or "World"
        world.version = clean(order.get("version"), 24)
        world.players = max(1, min(999, int(order.get("players") or 1)))
        world.most = max(1, min(999, int(order.get("most") or 8)))
        world.public = order.get("public") is True
        self._touch_viewers(world, was_public)

    def do_mods(self, me: Connection, order: dict) -> None:
        """The mods of your hosted world, in pieces. Names and fingerprints only: the files come from Modrinth."""
        world = self.worlds.get(me.player)
        if world is None or world.host is not me or not isinstance(order.get("mods"), list):
            return
        if order.get("first") is True:
            world.mods, world.mods_told = [], False
        for mod in order["mods"][: MOST_MODS - len(world.mods)]:
            if not isinstance(mod, dict) or not MOD_ID.fullmatch(str(mod.get("id"))):
                continue
            needs = mod.get("needs") if isinstance(mod.get("needs"), list) else []
            fingerprint = str(mod.get("sha1"))
            world.mods.append(
                {
                    "id": mod["id"],
                    "name": clean(mod.get("name"), 48) or mod["id"],
                    "version": clean(mod.get("version"), 64),
                    "sha1": fingerprint if re.fullmatch(r"[0-9a-f]{40}", fingerprint) else "",
                    "adds": mod.get("adds") is True,
                    "needs": [n for n in needs[:40] if isinstance(n, str) and MOD_ID.fullmatch(n)],
                }
            )
        world.mods_told = order.get("last") is True

    def do_wants(self, me: Connection, order: dict) -> None:
        """Someone who may join a world asks for its mods. None: its game didn't say."""
        host = self._who(order)
        world = self.worlds.get(host)
        if world is None or not self._may_visit(me.player, world):
            raise Refused("This world is not open any more.")
        if not me.asks.take():
            raise Refused("Slow down a little.")
        me.send("mods", id=host, mods=world.mods if world.mods_told else None)

    def do_knock(self, me: Connection, order: dict) -> None:
        """Opened the link of a world. From now on it is shown to this player like the world of a friend."""
        code = str(order.get("code"))
        if not me.asks.take():
            raise Refused("Slow down a little.")
        world = next((w for w in self.worlds.values() if secrets.compare_digest(w.code.encode(), code.encode())), None)
        if world is None or me.player != world.host.player and self.store.blocked(me.player, world.host.player):
            raise Refused("This world is not open any more.")
        if me.player != world.host.player and me.player not in world.guests:
            world.guests.add(me.player)
            self._touch(me.player)
            world.host.send("note", text=f"{me.name} opened the link to your world")
        me.send("knocked", id=world.host.player)

    def do_unhost(self, me: Connection, order: dict) -> None:
        world = self.worlds.get(me.player)
        if world and world.host is me:
            self._close_world(me.player)

    def _close_world(self, player: str) -> None:
        world = self.worlds.pop(player)
        self._touch_viewers(world)
        for ticket, _ in list(self.tickets.values()):
            if ticket.world is world:
                ticket.over.set()

    def _may_visit(self, player: str, world: World) -> bool:
        host = world.host.player
        if player == host or self.store.blocked(player, host):
            return False
        return world.public or player in world.guests or host in self.store.friends(player) or self._trusts(player, host)

    def do_visit(self, me: Connection, order: dict) -> None:
        """A guest's game wants one connection into a world."""
        world = self.worlds.get(self._who(order))
        if world is None or not self._may_visit(me.player, world):
            raise Refused("This world is not open any more.")
        if world.tunnels >= MOST_VISITORS:
            raise Refused("This world is full.")
        ticket = Ticket(world)
        for side, connection in (("guest", me), ("host", world.host)):
            secret = secrets.token_urlsafe(24)
            self.tickets[secret] = (ticket, side)
            connection.send("tunnel", side=side, ticket=secret, id=str(order.get("ref", ""))[:16], name=me.name)
        world.tunnels += 1
        task = asyncio.create_task(self._watch(ticket))
        self.jobs.append(task)
        task.add_done_callback(self.jobs.remove)

    async def _watch(self, ticket: Ticket) -> None:
        """Ends a ticket when nobody shows up, either side leaves or the world closes."""
        try:
            await asyncio.wait_for(ticket.ready.wait(), TICKET_SECONDS)
            await ticket.over.wait()
        except asyncio.TimeoutError:
            pass
        ticket.over.set()
        ticket.world.tunnels -= 1
        self.tickets = {k: v for k, v in self.tickets.items() if v[0] is not ticket}
        for socket in ticket.sides.values():
            socket.close()

    def do_go(self, me: Connection, order: dict) -> None:
        """The launcher asks your running game to join a world."""
        host = self._who(order)
        games = [c for c in self.online[me.player] if c.kind == "game"]
        if not games:
            raise Refused("Your game is not running.")
        games[-1].send("go", id=host)

    async def _tunnel(self, socket: Socket) -> None:
        kind, data = await socket.receive(10)
        ticket, side = self.tickets.get(data.decode(errors="replace"), (None, "")) if kind == ws.TEXT else (None, "")
        if ticket is None or side in ticket.sides or ticket.over.is_set():
            return socket.close("Ticket not valid")
        ticket.sides[side] = socket
        if len(ticket.sides) == 2:
            ticket.ready.set()
        try:
            await asyncio.wait_for(ticket.ready.wait(), TICKET_SECONDS)
            other = ticket.sides["host" if side == "guest" else "guest"]
            while True:
                kind, data = await socket.receive()
                if kind == ws.BINARY:
                    other.send(ws.BINARY, data)
                    await other.writer.drain()  # a slow receiver slows the sender down
        finally:
            ticket.over.set()


async def run(folder: Path, port: int, session_url: str, addresses: Dict[str, str]) -> None:
    server = await FriendsServer(folder, session_url, **addresses).serve(port)
    stop = asyncio.Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(number, stop.set)
    print(f"Listening on 127.0.0.1:{server.sockets[0].getsockname()[1]}, data in {folder}", flush=True)
    await stop.wait()
    server.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Friends server for PiMC Launcher and Pi Client")
    parser.add_argument("action", nargs="?", choices=["serve", "ban", "unban", "list", "discord-secret", "dev-key"], default="serve")
    parser.add_argument("name", nargs="?", default="")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--data", type=Path, default=Path.home() / ".local/share/pimc-friends")
    parser.add_argument("--session-url", default=SESSION_URL, help="for tests: another place to check logins")
    parser.add_argument("--site", default=website.SITE, help="where the website is reached")
    parser.add_argument("--auth", default=website.AUTH, help="where people sign in; Discord comes back to /discord/callback there")
    parser.add_argument("--discord-app", default=website.DISCORD_APP, help="the ID of the Discord application")
    parser.add_argument("--discord", default=website.DISCORD, help="for tests: another place instead of Discord")
    args = parser.parse_args()
    if args.action == "serve":
        addresses = {"site": args.site, "auth": args.auth, "app": args.discord_app, "discord": args.discord}
        asyncio.run(run(args.data, args.port, args.session_url, addresses))
        return 0
    if args.action == "discord-secret":
        secret = getpass.getpass("Client secret of the Discord application (it stays hidden while you paste it): ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", secret):
            print("That doesn't look like a client secret. Nothing changed.")
            return 1
        args.data.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(os.open(args.data / "discord_secret", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            file.write(secret)
        print("Saved. Signing in with Discord works from now on, no restart needed.")
        return 0
    store = Store(args.data)
    if args.action == "list":
        for name, banned in store.all("SELECT name, banned FROM players ORDER BY name"):
            print(name, "(banned)" if banned else "")
        return 0
    player = store.find(args.name)
    if player is None:
        print("No such player")
        return 1
    if args.action == "dev-key":
        dev_menu.make_key(args.data, player)
        print(f"The developer's menu works for {args.name} only, with a new password. Build the menu again now. No restart needed.")
        return 0
    store.db.execute("UPDATE players SET banned=? WHERE id=?", (args.action == "ban", player))
    print(f"{args.name}: {args.action} done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
