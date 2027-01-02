"""How much of the computer the game gets when other programs want it too.

On Linux without root: systemd gives the game a larger share of the processor than other apps, RealtimeKit lets the
thread that draws go before the game's own helpers, and the disk serves the game first. On Windows it is the priority class.
Hyper Drive is Highest and more, for which hyper.py runs as root on Linux. windows_power.py has the parts for Windows.
"""

from __future__ import annotations

import atexit
import ctypes
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import windows_power
from .bundle import child_env
from .system import NO_WINDOW

LEVELS = ("low", "normal", "high", "highest", "hyper")
NAMES = ("Low", "Normal", "High", "Highest", "Hyper Drive")
SHARE = {"low": 20, "normal": 100, "high": 400, "highest": 2000, "hyper": 2000}  # of the processor, 100 is any other app
NICE = {"low": 0, "normal": 0, "high": -5, "highest": -11, "hyper": -11}  # for the threads below; RealtimeKit allows -15
DISK = {"low": 7, "normal": 4, "high": 2, "highest": 0, "hyper": 0}  # 0 is first
THREADS = ("Render thread", "Server thread")  # who draws, and who runs a world of your own
WINDOWS = {"low": 0x4000, "normal": 0x20, "high": 0x8000, "highest": 0x80, "hyper": 0x80}  # below normal, normal, above normal, high
ROOT = ("/usr/bin/pkexec",)  # shows the password dialog of the desktop
PYTHON = "/usr/bin/python3"  # of the system: root can't read inside a running AppImage
_NO_LIMIT = 2**64 - 1
_IOPRIO_SET = {"x86_64": 251, "aarch64": 30}
_SYSTEMD = ("org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager")
_RTKIT = ("org.freedesktop.RealtimeKit1", "/org/freedesktop/RealtimeKit1", "org.freedesktop.RealtimeKit1")
_GAMEMODE = ("com.feralinteractive.GameMode", "/com/feralinteractive/GameMode", "com.feralinteractive.GameMode")


def _call(system: bool, service: Tuple[str, str, str], method: str, signature: str, args: tuple) -> Any:
    """Raises OSError if this computer doesn't have the service or it says no."""
    try:
        from gi.repository import Gio, GLib
    except ImportError as exc:
        raise OSError("PyGObject is missing") from exc
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM if system else Gio.BusType.SESSION, None)
        return bus.call_sync(*service, method, GLib.Variant(signature, args), None, Gio.DBusCallFlags.NONE, 5000, None).unpack()
    except GLib.Error as exc:
        raise OSError(exc.message) from exc


def _variant(signature: str, value: Any) -> Any:
    from gi.repository import GLib

    return GLib.Variant(signature, value)


def has_gamemode() -> bool:
    if sys.platform == "win32":
        return False
    folders = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return any((Path(f) / "dbus-1/services/com.feralinteractive.GameMode.service").is_file() for f in folders.split(":"))


def _megabytes(name: str) -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith(name + ":"):
            return int(line.split()[1]) // 1024
    return 0


def _room_to_stay(pid: int) -> bool:
    """Can the whole game stay in memory while others move to swap? Java looks through all of its memory again and again, so
    a game that is partly in swap stands still each time. Only where plenty is left, or the computer would run out."""
    try:
        flags = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")
        heap = [re.fullmatch(r"-Xmx(\d+)([mMgG])", flag) for flag in flags]
        most = [int(m[1]) * (1024 if m[2] in "gG" else 1) for m in heap if m]
        if not most:
            return False
        need = most[-1] * 1.35 + 700  # Java and the graphics need more than the heap
        return _megabytes("MemTotal") >= need * 1.9 and _megabytes("SwapFree") >= need
    except OSError:
        return False


def names() -> Tuple[str, ...]:
    """The levels that this computer can offer."""
    hyper = sys.platform == "win32" or os.access(ROOT[0], os.X_OK) and os.access(PYTHON, os.X_OK)
    return NAMES if hyper else NAMES[:-1]


class Booster:
    """Looks after one running game until it ends."""

    def __init__(self, pid: int, level: str = "normal", gamemode: bool = False) -> None:
        self.pid, self.level = pid, level if level in LEVELS else "normal"
        self.scope = ""
        self._applied = ""
        self.done: Dict[str, str] = {}  # what works right now, in words
        self._threads: Dict[int, int] = {}  # thread: its nice level
        self._root: Optional[subprocess.Popen] = None
        self._changed = threading.Event()
        self._lock = threading.Lock()
        self._over = False
        self._windows_level = ""
        self._fast = False
        if sys.platform == "win32":
            atexit.register(self._hyper, False)
        if gamemode:
            self._gamemode()
        self._apply()
        self.thread = threading.Thread(target=self._watch, name="priority", daemon=True)
        self.thread.start()

    def set(self, level: str) -> None:
        self.level = level
        self._changed.set()

    def stop(self) -> None:
        self._over = True
        self._changed.set()

    def about(self) -> str:
        return " • ".join(self.done.values())

    def _watch(self) -> None:
        began = time.monotonic()
        while not self._over and self._alive():
            # The threads come one after the other while the game starts, and with each world
            if self._changed.wait(3 if time.monotonic() - began < 180 else 15):
                self._changed.clear()
            if not self._over:
                self._apply()
        with self._lock:
            self._hyper(False)

    def _alive(self) -> bool:
        if sys.platform == "win32":
            return windows_power.alive(self.pid)
        try:
            return "\nState:\tZ" not in Path(f"/proc/{self.pid}/status").read_text()
        except OSError:
            return False

    def _apply(self) -> None:
        with self._lock:
            level = self.level
            if sys.platform == "win32":
                self._windows(level)
                return
            if self._applied != level:
                self._share(level)
                self._disk(level)
                self._hyper(level == "hyper")
            self._applied = level
            if "hyper" not in self.done:
                self._nice(level)

    def _windows(self, level: str) -> None:
        if self._windows_level == level or not windows_power.prioritize(self.pid, WINDOWS[level], level == "hyper"):
            return
        self._windows_level = level
        self.done["level"] = NAMES[LEVELS.index(level)]
        if level == "hyper":
            self._fast = windows_power.full_speed()
            self.done["level"] += " on" + (", processor at full speed" if self._fast else "")
        elif self._fast:
            self._hyper(False)

    def _share(self, level: str) -> None:
        try:
            stay = level != "low" and _room_to_stay(self.pid)
            share = [("CPUWeight", _variant("t", SHARE[level])), ("MemorySwapMax", _variant("t", 0 if stay else _NO_LIMIT))]
            if self.scope:
                _call(False, _SYSTEMD, "SetUnitProperties", "(sba(sv))", (self.scope, True, share))
            else:
                scope = f"pimc-game-{self.pid}-{int(time.time())}.scope"
                more = [("PIDs", _variant("au", [self.pid])), ("Slice", _variant("s", "app.slice")), ("Description", _variant("s", "Minecraft"))]
                _call(False, _SYSTEMD, "StartTransientUnit", "(ssa(sv)a(sa(sv)))", (scope, "fail", more + share, []))
                self.scope = scope
            self.done["share"] = "Same share as other apps" if level == "normal" else f"{SHARE[level] / 100:g}× the processor share of other apps"
            self.done.pop("memory", None)
            if stay:
                self.done["memory"] = "Stays in memory"
        except (OSError, ImportError):
            self.done.pop("share", None)  # no systemd, or not for users

    def _disk(self, level: str) -> None:
        number = _IOPRIO_SET.get(platform.machine())
        if number:
            libc = ctypes.CDLL(None, use_errno=True)
            for task in self._tasks():
                libc.syscall(number, 1, task, 2 << 13 | DISK[level])  # one thread, "best effort"

    def _tasks(self) -> List[int]:
        try:
            return [int(t) for t in os.listdir(f"/proc/{self.pid}/task")]
        except OSError:
            return []

    def _nice(self, level: str) -> None:
        goal, reached = NICE[level], None
        for task in self._tasks():
            try:
                name = Path(f"/proc/{self.pid}/task/{task}/comm").read_text().strip()
            except OSError:
                continue
            if name not in THREADS:
                continue
            if self._threads.get(task, 0) != goal:
                try:
                    _call(True, _RTKIT, "MakeThreadHighPriorityWithPID", "(tti)", (self.pid, task, goal))
                    self._threads[task] = goal
                except OSError:
                    continue
            reached = goal
        if reached:
            self.done["nice"] = f"Drawing goes first ({reached})"
        else:
            self.done.pop("nice", None)

    def _hyper(self, on: bool) -> None:
        if sys.platform == "win32":  # only called to end it
            if self._fast:
                self._fast = False
                windows_power.put_back()
            return
        if not on:
            helper, self._root = self._root, None
            if helper is not None:
                helper.stdin.close()
                try:
                    helper.wait(8)  # it puts everything back
                except subprocess.TimeoutExpired:
                    pass  # the password dialog is still open, and what it starts then ends at once
                self._threads = {}
            for part in ("hyper", "asks"):
                self.done.pop(part, None)
            return
        # Handed over in a pipe, so that no other program can change the file between the password and the start
        code = Path(__file__).with_name("hyper.py").read_bytes()
        start = f"import sys;exec(sys.stdin.buffer.raw.read({len(code)}))"
        try:
            helper = subprocess.Popen(
                [*ROOT, PYTHON, "-I", "-c", start, str(self.pid)],
                env=child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
            )  # fmt: skip
            helper.stdin.write(code)
            helper.stdin.flush()
        except OSError:
            self.done["asks"] = "Hyper Drive could not start"
            return
        self._root = helper
        self.done["asks"] = "Hyper Drive waits for your password"
        threading.Thread(target=self._hear, args=(helper,), name="hyper", daemon=True).start()

    def _hear(self, helper: subprocess.Popen) -> None:
        line = helper.stdout.readline()
        with self._lock:
            if self._root is not helper:
                return
            self.done.pop("asks", None)
            if not line:
                self.done["asks"] = "Hyper Drive is off, because it did not get your password"
                return
            did = json.loads(line)
            self.done.pop("nice", None)
            self.done["hyper"] = "Hyper Drive on" + (", processor at full speed" if did["fast"] else "")

    def _gamemode(self) -> None:
        try:
            if _call(False, _GAMEMODE, "RegisterGameByPID", "(ii)", (os.getpid(), self.pid))[0] == 0:
                self.done["gamemode"] = "GameMode on"
        except OSError:
            pass


def look_after(pid: int, level: str, gamemode: bool) -> int:
    """`launcher.py --priority`: for a game that outlives the launcher."""
    booster = Booster(pid, level, gamemode)
    if level != "normal" or gamemode:  # else there is nothing left to look after
        booster.thread.join()
    return 0


def put_back() -> None:
    """What a killed launcher could not."""
    if sys.platform == "win32":
        windows_power.put_back()


def helper_command(launcher: List[str], pid: int, level: str, gamemode: bool) -> List[str]:
    return [*launcher, "--priority", f"{pid}:{level}:{int(gamemode)}"]


def start_helper(launcher: List[str], pid: int, level: str, gamemode: bool, env: Dict[str, str]) -> None:
    if level == "normal" and not gamemode and sys.platform != "linux":
        return
    if sys.platform == "win32" and level != "hyper":
        windows_power.prioritize(pid, WINDOWS[level], False)  # once is enough
        return
    subprocess.Popen(
        helper_command(launcher, pid, level, gamemode),
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, **NO_WINDOW,
    )  # fmt: skip
