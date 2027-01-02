"""Messages and calls that only the players in them can read. The friends server passes them on without the keys.

Every device (launcher and game together, or a browser) has a P-256 key. A message is locked once with a new AES key, and
that key once for each device, with a secret that only the sender's and that device's private keys lead to. Secret.java and
secret.js do the same; tests/unit/test_secret.py compares them.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

# Only for old ways to encrypt. The AppImage doesn't find that part on Fedora, and then nothing would work
os.environ.setdefault("CRYPTOGRAPHY_OPENSSL_NO_LEGACY", "1")
try:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    POSSIBLE = True
except (ImportError, RuntimeError):  # then everything works as before, and says that it is not encrypted
    POSSIBLE = False

ZERO = bytes(12)  # fine as a nonce: each key made here locks only one thing
POINT = 65  # bytes of a public key
MARK = 16  # bytes that GCM adds
LOCKED = 16  # added to the kind of a packet in a call
MEDIA_HEAD = 9  # number of the key, and of the packet
SWITCH = 0.7  # seconds until a new key for a call is used, so that it is there before the first packet
UNSEEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u00a7\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")  # as in friends_server.py
LONGEST_TEXT = 256
MOST_KNOWN = 24
PARTY = "party"


class Unreadable(Exception):
    """Broken, changed on the way, or not for this device."""


def _text(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _bytes(text: Any, size: int = 0) -> bytes:
    try:
        data = base64.b64decode(text, validate=True)
    except (TypeError, ValueError):
        raise Unreadable("Not base64") from None
    if size and len(data) != size:
        raise Unreadable("Wrong size")
    return data


def device_id(key: str) -> str:
    return hashlib.sha256(_bytes(key, POINT)).hexdigest()[:16]


def _hkdf(salt: bytes, secret: bytes, info: bytes) -> bytes:
    """RFC 5869 with SHA-256, 32 bytes."""
    return hmac.new(hmac.new(salt, secret, hashlib.sha256).digest(), info + b"\x01", hashlib.sha256).digest()


def _public(key: str) -> Any:
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _bytes(key, POINT))
    except ValueError:
        raise Unreadable("Not a key") from None


def _raw(private: Any) -> bytes:
    return private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def code(one: str, ones: Iterable[str], other: str, others: Iterable[str]) -> str:
    """Two friends who see the same numbers use the real keys of each other."""
    sides = sorted([(one, sorted(ones)), (other, sorted(others))])
    digest = hashlib.sha256(("pimc code 1|" + "|".join(who + ":" + ",".join(keys) for who, keys in sides)).encode()).digest()
    return " ".join(f"{int.from_bytes(digest[i * 5 : i * 5 + 5], 'big') % 100000:05d}" for i in range(6))


class Device:
    def __init__(self, private: Any) -> None:
        self._private = private
        self.key = _text(_raw(private))
        self.id = device_id(self.key)

    @staticmethod
    def new() -> "Device":
        return Device(ec.generate_private_key(ec.SECP256R1()))

    @staticmethod
    def load(path: Path) -> "Device":
        """The one in this file, which the game reads too. Made if there is none."""
        try:
            return Device(serialization.load_der_private_key(_bytes(path.read_text().split()[0]), None))
        except (OSError, ValueError, IndexError, Unreadable):
            pass
        device = Device.new()
        data = device._private.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.unlink(missing_ok=True)
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(f"{_text(data)}\n{device.key}\n")
        os.replace(temp, path)
        return device

    def _wrap_key(self, new: bytes, one: bytes, two: bytes, sender: str, receiver: str) -> bytes:
        return _hkdf(new, one + two, b"pimc wrap 1|" + sender.encode() + b"|" + receiver.encode())

    def lock(self, data: bytes, about: str, devices: Iterable[str]) -> Dict[str, Any]:
        """about: what it is, from whom and to whom. It is not in the box, but the receiver has to say the same."""
        new = ec.generate_private_key(ec.SECP256R1())
        point, key = _raw(new), secrets.token_bytes(32)
        inside = AESGCM(key).encrypt(ZERO, data, about.encode())
        seal = hashlib.sha256(about.encode() + b"|" + inside).digest()  # nobody who got the key can put something else in
        keys = {}
        for device in dict.fromkeys(devices):
            public = _public(device)
            wrap = self._wrap_key(point, new.exchange(ec.ECDH(), public), self._private.exchange(ec.ECDH(), public), self.key, device)
            keys[device_id(device)] = _text(AESGCM(wrap).encrypt(ZERO, key, seal))
        return {"v": 1, "p": self.key, "e": _text(point), "c": _text(inside), "k": keys}

    def unlock(self, box: Any, about: str) -> bytes:
        """Also proves that whoever has the private key of box["p"] made it."""
        if not isinstance(box, dict) or box.get("v") != 1 or not isinstance(box.get("k"), dict):
            raise Unreadable("Unknown kind of box")
        locked = box["k"].get(self.id)
        if locked is None:
            raise Unreadable("Not for this device")
        sender, new, inside = _public(box.get("p")), _public(box.get("e")), _bytes(box.get("c"))
        wrap = self._wrap_key(_bytes(box["e"]), self._private.exchange(ec.ECDH(), new), self._private.exchange(ec.ECDH(), sender), box["p"], self.key)
        seal = hashlib.sha256(about.encode() + b"|" + inside).digest()
        try:
            return AESGCM(AESGCM(wrap).decrypt(ZERO, _bytes(locked, 32 + MARK), seal)).decrypt(ZERO, inside, about.encode())
        except InvalidTag:
            raise Unreadable("Changed on the way") from None


class Circle:
    """Who has which keys. Remembers them, so that the server can't quietly take the encryption away or add a device."""

    def __init__(self, device: Device, path: Optional[Path] = None) -> None:
        self.device, self._path = device, path
        self.me = ""
        self.now: Dict[str, List[str]] = {}  # what the server says
        self.party: List[str] = []
        self._read: Set[str] = set()  # ids of messages, so that none comes twice
        self._lock = threading.RLock()
        self.known = self._load(path)

    @staticmethod
    def _load(path: Optional[Path]) -> Dict[str, List[str]]:
        try:
            known = json.loads(path.read_text()) if path else {}
            return {w: [k for k in ks if isinstance(k, str)] for w, ks in known.items() if isinstance(ks, list)}
        except (OSError, ValueError, AttributeError):
            return {}

    def _save(self) -> None:
        if self._path:
            for who, keys in self._load(self._path).items():  # the game writes there too
                self.known[who] = list(dict.fromkeys(keys + self.known.get(who, [])))[-MOST_KNOWN:]
            try:
                temp = self._path.with_name(self._path.name + ".tmp")
                temp.write_text(json.dumps(self.known))
                os.replace(temp, self._path)
            except OSError:
                pass  # remembered until the end, then

    def told(self, of: Dict[str, Any]) -> List[str]:
        """The server sent keys. Returns who has a new device since the last time, and had some before."""
        with self._lock:
            self.now = {}
            for who, keys in of.items():
                good = []
                for key in keys if isinstance(keys, list) else []:
                    try:
                        _public(key)
                        good.append(key)
                    except Unreadable:
                        continue
                self.now[who] = good
            return [who for who, keys in self.now.items() if self.met(who, keys)]

    def met(self, who: str, keys: List[str]) -> bool:
        """Remembers them. Whether this is a new device of someone who had another one."""
        before = self.known.get(who, [])
        fresh = [k for k in keys if k not in before]
        if fresh:
            self.known[who] = (before + fresh)[-MOST_KNOWN:]
            self._save()
        return bool(before and [k for k in fresh if k != self.device.key])

    def keys(self, who: str) -> List[str]:
        """The server may forget old devices, but never that there are any."""
        return self.now.get(who) or self.known.get(who, [])

    def others(self, chat: str) -> List[str]:
        return [w for w in self.party if w != self.me] if chat == PARTY else [chat]

    def missing(self, chat: str) -> List[str]:
        """Who can't read what is encrypted."""
        return [w for w in self.others(chat) if not self.keys(w)]

    def safe(self, chat: str) -> bool:
        """Whether messages there are encrypted."""
        with self._lock:
            others = self.others(chat)
            return not others or len(self.missing(chat)) < len(others)

    def code(self, who: str) -> str:
        return code(self.me, {*self.now.get(self.me, []), self.device.key}, who, self.keys(who))

    def say(self, to: str, text: str) -> Dict[str, Any]:
        """What to send to the server instead of the text."""
        with self._lock:
            if not self.safe(to):
                return {"text": text}
            devices = [k for w in [*self.others(to), self.me] for k in self.keys(w)] + [self.device.key]
            inside = json.dumps({"text": text, "id": secrets.token_hex(8), "at": int(time.time())}).encode()
            return {"box": self.device.lock(inside, f"say|{self.me}|{to}", devices)}

    def read(self, message: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        """The same message with its text, and whether its sender has a new device. Nothing in it is trusted before."""
        who, to, box = str(message.get("from")), str(message.get("to")), message.get("box")
        plain = {k: v for k, v in message.items() if k not in ("box", "safe")}
        if box is None:
            with self._lock:
                strange = who != self.me and bool(self.keys(who))
            return {**plain, "safe": False, "odd": strange}, False
        try:
            inside = json.loads(self.device.unlock(box, f"say|{who}|{to}"))
            text, mark = UNSEEN.sub("", str(inside["text"])).strip()[:LONGEST_TEXT], str(inside["id"])
        except (Unreadable, ValueError, KeyError, TypeError):
            return {**plain, "text": "(A message that this device can't read)", "safe": False, "broken": True}, False
        with self._lock:
            if mark in self._read:
                raise Unreadable("It came twice")
            self._read.add(mark)
            new = self.met(who, [box["p"]])
        return {**plain, "text": text, "safe": True}, new


class CallKeys:
    """One call, from picking up to hanging up. Everyone has a key of their own for what they send, and a new one whenever
    someone comes or goes."""

    def __init__(self, circle: Circle) -> None:
        self._circle = circle
        self.nonce = secrets.token_hex(16)  # says that a key is for this call and not an old one
        self.state = "wait"  # "on", "off": nobody else can, "blocked": they could before, which is strange
        self.missing: List[str] = []  # names of who can't hear the others
        self._signature: Any = None
        self._mine: List[Tuple[int, bytes, float]] = []  # number, key, from when on
        self._number = -1
        self._count = 0
        self._theirs: Dict[str, Dict[int, List[Any]]] = {}  # who: number: cipher and the last packet
        self._lock = threading.Lock()

    def update(self, members: List[Dict[str, Any]], send: Callable[..., Any]) -> List[str]:
        """Who is in it now. Returns whose device is new."""
        me, circle = self._circle.me, self._circle
        others = [m for m in members if m.get("id") != me]
        keyed = [m for m in others if m.get("key")]
        new = []
        with self._lock:
            self.missing = [m["name"] for m in others if not m.get("key")]
            if not keyed:
                strange = [m for m in others if circle.keys(m["id"])]
                self.state = "wait" if not others else "blocked" if strange else "off"
                self._signature = None
                return []
            ready = [m for m in keyed if m.get("nonce")]
            signature = sorted((m["id"], m["key"], m["nonce"]) for m in ready)
            self.state = "on" if ready else "wait"
            self._theirs = {w: k for w, k in self._theirs.items() if any(m["id"] == w for m in ready)}
            if signature == self._signature or not ready:
                return []
            self._signature = signature
            self._number = (self._number + 1) % 256
            key = secrets.token_bytes(32)
            self._mine = self._mine[-1:] + [(self._number, key, time.monotonic() + (SWITCH if self._mine else 0))]
            for m in ready:
                try:
                    if circle.met(m["id"], [m["key"]]):
                        new.append(m["id"])
                    inside = json.dumps({"key": _text(key), "number": self._number}).encode()
                    box = circle.device.lock(inside, f"call|{me}|{m['id']}|{m['nonce']}", [m["key"]])
                except Unreadable:
                    continue
                send("call_key", id=m["id"], box=box)
        return new

    def got(self, message: Dict[str, Any]) -> None:
        who = str(message.get("from"))
        try:
            inside = json.loads(self._circle.device.unlock(message.get("box"), f"call|{who}|{self._circle.me}|{self.nonce}"))
            cipher, number = AESGCM(_bytes(inside["key"], 32)), int(inside["number"])
        except (Unreadable, ValueError, KeyError, TypeError):
            return
        with self._lock:
            keys = self._theirs.setdefault(who, {})
            if number not in keys:
                keys[number] = [cipher, -1]
                while len(keys) > 3:
                    del keys[next(iter(keys))]

    def lock(self, kind: int, data: bytes) -> Optional[bytes]:
        """A whole packet, or nothing while it would not be safe to send one. Only for the thread that sends."""
        with self._lock:
            if self.state == "off":
                return bytes([kind]) + data
            if self.state != "on":
                return None
            if len(self._mine) > 1 and time.monotonic() >= self._mine[1][2]:
                del self._mine[0]
                self._count = 0
            number, key, _ = self._mine[0]
            self._count += 1
            count = self._count.to_bytes(8, "big")
        head = bytes([kind + LOCKED, number])
        return head + count + AESGCM(key).encrypt(ZERO[:4] + count, data, head + bytes.fromhex(self._circle.me))

    def unlock(self, who: str, kind: int, data: bytes) -> Optional[Tuple[int, bytes]]:
        """Its real kind and what is in it, or nothing if it isn't what it should be."""
        with self._lock:
            if kind < LOCKED:
                return (kind, data) if self.state == "off" else None
            entry = self._theirs.get(who, {}).get(data[0]) if len(data) > MEDIA_HEAD + MARK else None
            count = int.from_bytes(data[1:MEDIA_HEAD], "big")
            if entry is None or count <= entry[1]:
                return None
            try:
                inside = entry[0].decrypt(ZERO[:4] + data[1:MEDIA_HEAD], data[MEDIA_HEAD:], bytes([kind, data[0]]) + bytes.fromhex(who))
            except InvalidTag:
                return None
            entry[1] = count
            return kind - LOCKED, inside
