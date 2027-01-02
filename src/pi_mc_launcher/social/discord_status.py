"""Shows on Discord what the player does. Works with Discord itself and with Legcord, Vesktop and others that listen the same way."""

from __future__ import annotations

import json
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from ..core import windows_power
from ..core.system import NO_WINDOW

APP = "1467575385255448630"  # its name and picture are what Discord shows
SLOWEST = 4.0  # seconds between two changes. Discord takes 5 in 20 seconds
AGAIN = 20.0  # says it again, which also finds a Discord that started later
MOST_BYTES = 1 << 20
HANDSHAKE, FRAME, CLOSE, PING, PONG = range(5)
SANDBOXES = ("", "app/com.discordapp.Discord", "app/app.legcord.Legcord", "app/dev.vencord.Vesktop", "snap.discord", "snap.discord-canary")
MAIN_CLASS = "net.minecraft.client.main.Main"
Activity = Dict[str, Any]


def activity(since: float, version: str = "", place: str = "", busy: bool = False, party: Optional[Dict[str, Any]] = None) -> Activity:
    """`version`: of the running game. `party`: a public one, with its "id", "members", "most" and "link"."""
    if party:
        state = "in a public party"
    elif version:
        state = f"in {place or 'the main menu'}"
    else:
        state = "doing stuff" if busy else "idling..."
    shown: Activity = {
        "details": f"In Minecraft {version}" if version else "In Launcher",
        "state": state,
        "timestamps": {"start": int(since)},
        "instance": False,
    }
    if party:
        shown["party"] = {"id": party["id"], "size": [party["members"], party["most"]]}  # Discord writes it as (2 of 4)
        if party["members"] < party["most"]:
            shown["buttons"] = [{"label": "Ask to Join", "url": party["link"]}]
    return shown


def hide_game(jvm_args: List[str], main_class: str) -> str:
    """Discord finds Minecraft by the name of its main class. Leaves it out, and returns another way to write it for Java."""
    jvm_args[:] = [arg for arg in jvm_args if not arg.startswith("-DFabricMcEmu=")]  # is only there to be found
    return main_class.replace(".", "/") if main_class == MAIN_CLASS else main_class


def overlay(proc: Path = Path("/proc")) -> str:
    """How a running Discord draws over games on Linux: "x11", "wayland", or "" without a Discord that can. Only its own newer app can."""
    if not sys.platform.startswith("linux"):
        return ""
    for process in proc.glob("[0-9]*"):
        try:
            if (process / "comm").read_text().strip() != "discord-phoenix":
                continue
            own = (process / "environ").read_bytes().split(b"\0")
        except OSError:  # over by now, or someone else's
            continue
        return "wayland" if any(entry.startswith(b"WAYLAND_DISPLAY=") and entry[16:] for entry in own) else "x11"
    return ""


def show_window_to_x11(env: Dict[str, str]) -> None:
    """A Discord that runs with X11 can't find a game's Wayland window, and so can't draw over it."""
    if env.get("DISPLAY"):
        env.pop("WAYLAND_DISPLAY", None)
        env.update(XDG_SESSION_TYPE="x11", SDL_VIDEO_DRIVER="x11", SDL_VIDEODRIVER="x11")  # GLFW reads the first, SDL the others


class Place:
    """Where the player is, from what the game writes."""

    _PI_CLIENT = re.compile(r"The player is in (the main menu|a world|a server)\s*$")  # Where.java
    _OTHERS = (
        (re.compile(r"Starting integrated minecraft server"), "a world"),
        (re.compile(r"Connecting to [^\s,]+, \d+"), "a server"),
        (re.compile(r"Stopping singleplayer server|Stopping server|Client disconnected with reason|Disconnecting from server"), "the main menu"),
    )

    def __init__(self) -> None:
        self.now = "the main menu"
        self._certain = False

    def feed(self, line: str) -> None:
        if "[CHAT]" in line:
            return
        told = self._PI_CLIENT.search(line)
        if told:
            self.now, self._certain = told[1], True
        elif not self._certain:
            self.now = next((place for pattern, place in self._OTHERS if pattern.search(line)), self.now)


def _doors() -> Iterable[str]:
    if sys.platform == "win32":
        return [rf"\\.\pipe\discord-ipc-{n}" for n in range(10)]
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    folders = [os.path.join(runtime, box) for box in SANDBOXES] if runtime else [os.environ.get("TMPDIR") or "/tmp"]
    found = {os.path.realpath(p): p for folder in folders for n in range(10) if os.path.exists(p := os.path.join(folder, f"discord-ipc-{n}"))}
    return list(found)


class _Line:
    """One Discord. Each question is answered before the next: a Windows pipe can't be read and written at once."""

    def __init__(self, door: str) -> None:
        self._socket: Optional[socket.socket] = None
        if sys.platform == "win32":
            self._file: Any = open(door, "r+b", buffering=0)  # noqa: SIM115
        else:
            self._socket = socket.socket(socket.AF_UNIX)
            self._socket.settimeout(5)
            try:
                self._socket.connect(door)
            except OSError:
                self._socket.close()
                raise
        try:
            self._send(HANDSHAKE, {"v": 1, "client_id": APP})
            self._answer(lambda m: m.get("evt") == "READY")
        except (OSError, ValueError):
            self.close()
            raise

    def _send(self, kind: int, data: Any) -> None:
        body = json.dumps(data).encode()
        packet = struct.pack("<ii", kind, len(body)) + body
        self._socket.sendall(packet) if self._socket else self._file.write(packet)

    def _read(self, count: int) -> bytes:
        data = b""
        while len(data) < count:
            more = self._socket.recv(count - len(data)) if self._socket else self._file.read(count - len(data))
            if not more:
                raise OSError("Discord has closed")
            data += more
        return data

    def _answer(self, right: Callable[[Dict[str, Any]], bool]) -> Dict[str, Any]:
        while True:
            kind, size = struct.unpack("<ii", self._read(8))
            if not 0 <= size <= MOST_BYTES:
                raise ValueError("not Discord")
            message = json.loads(self._read(size) or b"{}")
            if kind == PING:
                self._send(PONG, message)
            elif kind == CLOSE:
                raise OSError("Discord doesn't want this")
            elif kind == FRAME and isinstance(message, dict) and right(message):
                return message

    def show(self, what: Optional[Activity], pid: int = 0) -> None:
        nonce = str(uuid.uuid4())
        args: Dict[str, Any] = {"pid": pid or os.getpid()}
        if what:
            args["activity"] = what
        self._send(FRAME, {"cmd": "SET_ACTIVITY", "args": args, "nonce": nonce})
        self._answer(lambda m: m.get("nonce") == nonce)

    def close(self) -> None:
        try:
            self._socket.close() if self._socket else self._file.close()
        except OSError:
            pass


class DiscordStatus:
    """Tells every Discord on this computer, also one that starts later. Nothing happens without one."""

    def __init__(self, slowest: float = SLOWEST) -> None:
        self._slowest = slowest
        self._wanted: Optional[Activity] = None
        self._pid = 0
        self._changed = threading.Event()
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._run, name="discord", daemon=True)
        self._thread.start()

    def show(self, what: Optional[Activity], pid: int = 0) -> None:
        """`pid`: of the game, for Discord's overlay. Without one it is the launcher."""
        if (what, pid) != (self._wanted, self._pid):
            self._wanted, self._pid = what, pid
            self._changed.set()

    def close(self) -> None:
        self._over.set()
        self._changed.set()
        self._thread.join(1)

    def _run(self) -> None:
        lines: Dict[str, _Line] = {}
        while not self._over.is_set():
            self._changed.wait(AGAIN)
            self._changed.clear()
            wanted = None if self._over.is_set() else self._wanted
            if wanted:
                for door in _doors():
                    if door not in lines:
                        try:
                            lines[door] = _Line(door)
                        except (OSError, ValueError):
                            pass
            for door, line in list(lines.items()):
                try:
                    line.show(wanted, self._pid)
                except (OSError, ValueError):
                    line.close()
                    del lines[door]
                    self._changed.set()  # it may only have started again
            self._over.wait(self._slowest)
        for line in lines.values():
            line.close()


# A game that outlives the launcher


def follow(pid: int, log: Path, alive: Callable[[int], bool], tell: Callable[[str], None]) -> None:
    """Calls `tell` with the player's place until the game is over."""
    place, told, rest = Place(), "", ""
    with log.open(encoding="utf-8", errors="replace") as text:
        while True:
            going = alive(pid)
            rest += text.read()
            *lines, rest = rest.split("\n")
            for line in lines:
                place.feed(line)
            if not going:
                return
            if place.now != told:
                told = place.now
                tell(told)
            time.sleep(1)


def alive(pid: int) -> bool:
    if sys.platform == "win32":
        return windows_power.alive(pid)
    try:
        return "\nState:\tZ" not in Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return False


def start_helper(launcher: List[str], pid: int, since: float, version: str, log: Path, env: Dict[str, str]) -> None:
    subprocess.Popen(
        [*launcher, "--discord", f"{pid}:{int(since)}:{version}", "--log", str(log)],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, **NO_WINDOW,
    )  # fmt: skip


def look_after(order: str, log: str) -> int:
    """`launcher.py --discord`"""
    pid, since, version = order.split(":", 2)
    status = DiscordStatus()
    follow(int(pid), Path(log), alive, lambda place: status.show(activity(int(since), version, place), int(pid)))
    status.close()
    return 0


# Links


def party_link(friends_server: str, code: str) -> str:
    """The friends server has a page for it, because Discord only opens web addresses."""
    return re.sub(r"^ws", "http", friends_server) + f"/party/{code}"


LINK = re.compile(r"pimc://(party|world)/([A-Za-z0-9_-]{12})/?")
MODPACK_LINK = re.compile(r"pimc://modpack/([A-Za-z0-9._-]{3,64})/?")  # on Modrinth, and nowhere else


def modpack_link(friends_server: str, project: str) -> str:
    return re.sub(r"^ws", "http", friends_server) + f"/modpack/{project}"


def link_order(link: str) -> Dict[str, str]:
    """What the running launcher should do with a pimc:// address."""
    match = LINK.fullmatch(link)
    if match:
        return {"do": match[1], "code": match[2]}
    match = MODPACK_LINK.fullmatch(link)
    return {"do": "modpack", "project": match[1]} if match else {}


def handle_links(command: List[str]) -> Tuple[str, str]:
    """Windows: the browser opens pimc:// addresses with this launcher. Linux: returns the name and text of the desktop entry for it."""
    if sys.platform == "win32":
        import winreg

        line = subprocess.list2cmdline(command) + ' "%1"'
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Classes\pimc") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:PiMC Launcher")
            winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
            winreg.SetValue(key, r"shell\open\command", winreg.REG_SZ, line)
        return "", line
    from ..content.extras import desktop_command

    return "dev.local.PiMcLauncher.links.desktop", (
        "[Desktop Entry]\nType=Application\nName=PiMC Launcher\nNoDisplay=true\n"
        f"Exec={desktop_command(command)} %u\nIcon=dev.local.PiMcLauncher\nTerminal=false\nMimeType=x-scheme-handler/pimc;\n"
    )
