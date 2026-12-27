"""Pure-Python Minecraft Server List Ping (SLP) and Direct Jump server bookmarks."""

from __future__ import annotations

import ipaddress
import json
import random
import re
import socket
import struct
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Tuple

MC_COLOR_RE = re.compile(r"§[0-9a-fk-orx]", re.IGNORECASE)


@dataclass(frozen=True)
class ServerEntry:
    """A bookmarked Minecraft server linked to a specific launcher profile."""

    name: str
    address: str
    profile_id: str


@dataclass(frozen=True)
class BrowserServer:
    """A public server entry in the built-in Server Browser."""

    name: str
    address: str
    category: str  # "Minigames" | "Survival" | "PvP" | "RPG" | "Anarchy"
    description: str
    version_hint: str = "1.20+"


SERVER_CATEGORIES = ("All", "Minigames", "Survival", "PvP", "RPG", "Anarchy")

FEATURED_SERVERS: Tuple[BrowserServer, ...] = (
    BrowserServer("Hypixel", "mc.hypixel.net", "Minigames", "SkyBlock, BedWars, SkyWars, Duels & Arcade", "1.8 – 1.21+"),
    BrowserServer("MCC Island", "play.mccisland.net", "Minigames", "Official Noxcrew MCC minigames & cosmetics", "1.20 – 1.21+"),
    BrowserServer("CubeCraft", "play.cubecraft.net", "Minigames", "EggWars, SkyWars, Lucky Islands & Parkour", "1.19 – 1.21+"),
    BrowserServer("DonutSMP", "donutsmp.net", "Survival", "Hardcore economy & lifesteal survival SMP", "1.20 – 1.21+"),
    BrowserServer("Wynncraft", "play.wynncraft.com", "RPG", "Full MMORPG with quests, classes & custom bosses", "1.20 – 1.21+"),
    BrowserServer("Origin Realms", "play.originrealms.com", "Survival", "Enhanced vanilla survival with custom mobs & biomes", "1.20 – 1.21+"),
    BrowserServer("PvP Legacy", "play.pvplegacy.net", "PvP", "Modern 1.9+ combat duels, kits & custom arenas", "1.20 – 1.21+"),
    BrowserServer("Minemen Club", "na.minemen.club", "PvP", "Competitive practice PvP, Boxing & BedFight", "1.8 – 1.21+"),
    BrowserServer("Hoplite", "hoplite.gg", "PvP", "Battle Royale UHC with legendary custom weapons", "1.20 – 1.21+"),
    BrowserServer("2b2t", "2b2t.org", "Anarchy", "The oldest anarchy server in Minecraft", "1.20 – 1.21+"),
    BrowserServer("Complex Gaming", "hub.mc-complex.com", "Survival", "Pixelmon, Skyblock, Factions & Survival", "1.16 – 1.21+"),
    BrowserServer("ManaCube", "play.manacube.com", "Minigames", "Parkour, Olympus Prison, Skyblock & Earth", "1.18 – 1.21+"),
)


def filter_browser_servers(query: str = "", category: str = "All") -> list[BrowserServer]:
    """Filter featured browser servers by search text and category."""
    q = query.strip().lower()
    cat = (category or "All").strip()
    out: list[BrowserServer] = []
    for s in FEATURED_SERVERS:
        if cat != "All" and s.category.lower() != cat.lower():
            continue
        if q and q not in s.name.lower() and q not in s.address.lower() and q not in s.description.lower() and q not in s.category.lower():
            continue
        out.append(s)
    return out


@dataclass(frozen=True)
class ServerStatus:
    """Live ping result from a Minecraft server."""

    online: bool
    players_online: int = 0
    players_max: int = 0
    motd: str = ""
    version_name: str = ""
    ping_ms: int = -1
    error: str = ""


DEFAULT_PORT = 25565
MAX_STATUS_BYTES = 2 * 1024 * 1024


def parse_server_address(address: str) -> Tuple[str, int]:
    """Parse 'host', 'host:port', '[ipv6]:port' or a bare IPv6 address, with default port 25565."""
    cleaned = address.strip()
    m = re.fullmatch(r"\[([^\]]+)\](?::(\d+))?", cleaned)
    if m:
        host, port_s = m.group(1), m.group(2) or ""
    elif cleaned.count(":") == 1:
        host, port_s = cleaned.split(":")
    else:
        host, port_s = cleaned, ""
    port_s = port_s.strip()
    port = int(port_s) if port_s.isdigit() else DEFAULT_PORT
    return host.strip(), port if 0 < port < 65536 else DEFAULT_PORT


def _nameservers() -> List[str]:
    try:
        text = Path("/etc/resolv.conf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return re.findall(r"^\s*nameserver\s+(\S+)", text, re.MULTILINE)


def _read_dns_name(data: bytes, pos: int) -> Tuple[str, int]:
    """Read a possibly compressed DNS name. Returns (name, position after it)."""
    labels: List[str] = []
    end = -1
    for _ in range(128):  # bounds pointer loops
        length = data[pos]
        if length & 0xC0 == 0xC0:
            if end < 0:
                end = pos + 2
            pos = ((length & 0x3F) << 8) | data[pos + 1]
        elif length == 0:
            return ".".join(labels), end if end >= 0 else pos + 1
        else:
            labels.append(data[pos + 1 : pos + 1 + length].decode("ascii", errors="replace"))
            pos += 1 + length
    raise ValueError("DNS name too long")


def _parse_srv_response(data: bytes, query_id: int) -> Optional[Tuple[str, int]]:
    """Return the (host, port) of the best SRV answer in a DNS response."""
    rid, flags, qdcount, ancount = struct.unpack(">HHHH", data[:8])
    if rid != query_id or flags & 0x000F:
        return None
    pos = 12
    for _ in range(qdcount):
        pos = _read_dns_name(data, pos)[1] + 4
    best: Optional[Tuple[int, int, str, int]] = None
    for _ in range(ancount):
        pos = _read_dns_name(data, pos)[1]
        rtype, _cls, _ttl, rdlen = struct.unpack(">HHIH", data[pos : pos + 10])
        pos += 10
        if rtype == 33:
            prio, weight, port = struct.unpack(">HHH", data[pos : pos + 6])
            target = _read_dns_name(data, pos + 6)[0]
            if target and port and (best is None or (prio, -weight) < best[:2]):
                best = (prio, -weight, target, port)
        pos += rdlen
    return (best[2], best[3]) if best else None


def lookup_srv(host: str, timeout: float = 1.5) -> Optional[Tuple[str, int]]:
    """Look up _minecraft._tcp.<host>, which many servers use to point at another host or port."""
    try:
        labels = [b"_minecraft", b"_tcp", *host.rstrip(".").encode("idna").split(b".")]
    except UnicodeError:
        return None
    query_id = random.getrandbits(16)
    question = b"".join(bytes([len(p)]) + p for p in labels) + b"\x00" + struct.pack(">HH", 33, 1)
    packet = struct.pack(">HHHHHH", query_id, 0x0100, 1, 0, 0, 0) + question
    for server in _nameservers()[:2]:
        try:
            family = socket.AF_INET6 if ":" in server else socket.AF_INET
            with socket.socket(family, socket.SOCK_DGRAM) as sock:
                sock.settimeout(timeout)
                sock.connect((server, 53))
                sock.send(packet)
                return _parse_srv_response(sock.recv(4096), query_id)
        except (OSError, ValueError, IndexError, struct.error):
            continue
    return None


def resolve_server_address(address: str) -> Tuple[str, int]:
    """Return the real (host, port) to connect to, following an SRV record like Minecraft does."""
    host, port = parse_server_address(address)
    if port != DEFAULT_PORT or not host or "." not in host or re.search(r":\d+$", address.strip()):
        return host, port
    try:
        ipaddress.ip_address(host)
        return host, port
    except ValueError:
        return lookup_srv(host) or (host, port)


def _pack_varint(val: int) -> bytes:
    out = bytearray()
    v = val & 0xFFFFFFFF
    while True:
        byte = v & 0x7F
        v >>= 7
        if v:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            break
    return bytes(out)


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("Connection closed by server")
        buf.extend(chunk)
    return bytes(buf)


def _read_varint(sock: socket.socket) -> int:
    num = 0
    shift = 0
    for _ in range(5):
        b = _recv_exact(sock, 1)[0]
        num |= (b & 0x7F) << shift
        if not (b & 0x80):
            return num
        shift += 7
    raise ValueError("VarInt too long")


def _extract_motd(desc: Any) -> str:
    """Flatten Mojang JSON text components (str, dict, list) and strip § color codes."""
    parts: list[str] = []

    def _walk(node: Any) -> None:
        if isinstance(node, str):
            parts.append(node)
        elif isinstance(node, dict):
            if isinstance(node.get("text"), str):
                parts.append(node["text"])
            for ex in node.get("extra") or []:
                _walk(ex)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(desc)
    plain = MC_COLOR_RE.sub("", "".join(parts))
    return " ".join(plain.split())


def ping_minecraft_server(address: str, timeout: float = 3.0) -> ServerStatus:
    """Perform a standard Minecraft Server List Ping (SLP) over TCP."""
    if not parse_server_address(address)[0]:
        return ServerStatus(online=False, error="Empty address")

    try:
        host, port = resolve_server_address(address)
        t0 = time.perf_counter()
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            connect_ms = int((time.perf_counter() - t0) * 1000)

            # 1. Handshake packet (ID 0x00, protocol -1 / 767, next state 1 = status)
            host_bytes = host.encode("utf-8")
            hs_data = (
                b"\x00"
                + _pack_varint(767)
                + _pack_varint(len(host_bytes))
                + host_bytes
                + struct.pack(">H", port)
                + _pack_varint(1)
            )
            sock.sendall(_pack_varint(len(hs_data)) + hs_data)

            # 2. Status Request packet (ID 0x00)
            sock.sendall(b"\x01\x00")

            # 3. Read Status Response
            _pkt_len = _read_varint(sock)
            pkt_id = _read_varint(sock)
            if pkt_id != 0:
                return ServerStatus(online=False, error=f"Unexpected packet ID {pkt_id}")
            json_len = _read_varint(sock)
            if json_len > MAX_STATUS_BYTES:
                return ServerStatus(online=False, error="Server sent an oversized status reply")
            raw_json = _recv_exact(sock, json_len).decode("utf-8", errors="replace")
            info = json.loads(raw_json)

            # 4. Ping packet (ID 0x01 + 8-byte payload) for accurate latency
            ping_ms = connect_ms
            try:
                t_ping = time.perf_counter()
                payload = struct.pack(">q", int(time.time() * 1000))
                ping_pkt = b"\x01" + payload
                sock.sendall(_pack_varint(len(ping_pkt)) + ping_pkt)
                _rlen = _read_varint(sock)
                _rid = _read_varint(sock)
                _recv_exact(sock, 8)
                ping_ms = max(1, int((time.perf_counter() - t_ping) * 1000))
            except Exception:
                pass

            players = info.get("players") or {}
            ver = info.get("version") or {}
            return ServerStatus(
                online=True,
                players_online=int(players.get("online", 0)),
                players_max=int(players.get("max", 0)),
                motd=_extract_motd(info.get("description", "")),
                version_name=str(ver.get("name", "")),
                ping_ms=ping_ms,
            )
    except Exception as exc:
        return ServerStatus(online=False, error=str(exc))
