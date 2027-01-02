"""Just enough of the WebSocket protocol (RFC 6455) for the friends server and the launcher, without extra packages."""

from __future__ import annotations

import base64
import hashlib
import os
import socket
import ssl
import struct
import threading
import urllib.parse
from typing import Callable, Dict, Optional, Tuple

TEXT, BINARY, CLOSE, PING, PONG = 1, 2, 8, 9, 10
MAX_MESSAGE = 1 << 20


class Closed(OSError):
    """The other side is gone."""


def accept_key(key: str) -> str:
    digest = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
    return base64.b64encode(digest).decode()


def apply_mask(data: bytes, mask: bytes) -> bytes:
    if not data:
        return data
    size = len(data)
    pattern = (mask * (size // 4 + 1))[:size]
    return (int.from_bytes(data, "little") ^ int.from_bytes(pattern, "little")).to_bytes(size, "little")


def encode(kind: int, data: bytes, masked: bool) -> bytes:
    size = len(data)
    bit = 0x80 if masked else 0
    if size < 126:
        head = struct.pack("!BB", 0x80 | kind, bit | size)
    elif size < 1 << 16:
        head = struct.pack("!BBH", 0x80 | kind, bit | 126, size)
    else:
        head = struct.pack("!BBQ", 0x80 | kind, bit | 127, size)
    if not masked:
        return head + data
    mask = os.urandom(4)
    return head + mask + apply_mask(data, mask)


class Joiner:
    """Puts messages that arrive in several frames back together."""

    def __init__(self, limit: int = MAX_MESSAGE) -> None:
        self.limit = limit
        self._kind = 0
        self._data = bytearray()

    def add(self, final: bool, kind: int, data: bytes) -> Optional[Tuple[int, bytes]]:
        if kind >= CLOSE:
            return kind, data
        if kind == 0 and not self._kind or kind != 0 and self._kind:
            raise Closed("Frames in the wrong order")
        self._kind = self._kind or kind
        if len(self._data) + len(data) > self.limit:
            raise Closed("Message too long")
        self._data += data
        if not final:
            return None
        message = self._kind, bytes(self._data)
        self._kind, self._data = 0, bytearray()
        return message


class WebSocketClient:
    """A blocking connection. One thread reads; any thread may send."""

    def __init__(self, url: str, agent: str, timeout: float = 15, headers: Optional[Dict[str, str]] = None) -> None:
        parts = urllib.parse.urlsplit(url)
        secure = parts.scheme == "wss"
        host = parts.hostname or ""
        self._lock = threading.Lock()
        self._joiner = Joiner()
        more = "".join(f"{k}: {v}\r\n" for k, v in (headers or {}).items())
        self._sock = socket.create_connection((host, parts.port or (443 if secure else 80)), timeout)
        try:
            if secure:
                self._sock = ssl.create_default_context().wrap_socket(self._sock, server_hostname=host)
            key = base64.b64encode(os.urandom(16)).decode()
            self._sock.sendall(
                (
                    f"GET {parts.path or '/'} HTTP/1.1\r\nHost: {parts.netloc}\r\nUpgrade: websocket\r\n"
                    f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                    f"User-Agent: {agent}\r\n{more}\r\n"
                ).encode()
            )
            self._file = self._sock.makefile("rb")
            status = self._file.readline(4096).split()
            answer = {}
            while (line := self._file.readline(4096)) not in (b"\r\n", b"\n", b""):
                name, _, value = line.decode("latin-1").partition(":")
                answer[name.strip().lower()] = value.strip()
            if len(status) < 2 or status[1] != b"101" or answer.get("sec-websocket-accept") != accept_key(key):
                raise Closed(f"The server answered {b' '.join(status[1:]).decode('latin-1') or 'nothing'}")
        except BaseException:
            self._sock.close()
            raise

    def _exactly(self, size: int) -> bytes:
        data = self._file.read(size)
        if len(data) != size:
            raise Closed("Connection lost")
        return data

    def receive(self, timeout: float) -> Tuple[int, bytes]:
        """The next text or binary message. Fails if nothing at all arrives in time, not even a ping."""
        self._sock.settimeout(timeout)
        while True:
            first, second = self._exactly(2)
            size = second & 127
            if size == 126:
                size = struct.unpack("!H", self._exactly(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self._exactly(8))[0]
            if second & 128 or size > MAX_MESSAGE:
                raise Closed("Bad frame")
            message = self._joiner.add(bool(first & 128), first & 15, self._exactly(size))
            if message is None:
                continue
            if message[0] == PING:
                self.send(PONG, message[1])
            elif message[0] == CLOSE:
                raise Closed(message[1][2:].decode(errors="replace") or "Closed")
            elif message[0] != PONG:
                return message

    def send(self, kind: int, data: bytes) -> None:
        with self._lock:
            self._sock.sendall(encode(kind, data, masked=True))

    def close(self) -> None:
        for step in (lambda: self._sock.shutdown(socket.SHUT_RDWR), self._sock.close):  # the first wakes up the reader
            _quietly(step)


def _quietly(step: Callable[[], object]) -> None:
    try:
        step()
    except OSError:
        pass
