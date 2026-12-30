"""How much of the computer the game gets when other programs want it too.

On Linux without root: systemd gives the game a larger share of the processor than other apps, RealtimeKit lets the
thread that draws go before the game's own helpers, and the disk serves the game first. On Windows it is the priority class.
"""

from __future__ import annotations

import ctypes
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

LEVELS = ("low", "normal", "high", "highest")
NAMES = ("Low", "Normal", "High", "Highest")
SHARE = {"low": 20, "normal": 100, "high": 400, "highest": 2000}  # of the processor, 100 is any other app
NICE = {"low": 0, "normal": 0, "high": -5, "highest": -11}  # for the threads below; RealtimeKit allows -15
DISK = {"low": 7, "normal": 4, "high": 2, "highest": 0}  # 0 is first
THREADS = ("Render thread", "Server thread")  # who draws, and who runs a world of your own
WINDOWS = {"low": 0x4000, "normal": 0x20, "high": 0x8000, "highest": 0x80}  # below normal, normal, above normal, high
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


class Booster:
    """Looks after one running game until it ends."""

    def __init__(self, pid: int, level: str = "normal", gamemode: bool = False) -> None:
        self.pid, self.level = pid, level if level in LEVELS else "normal"
        self.scope = ""
        self._applied = "normal"
        self.done: Dict[str, str] = {}  # what works right now, in words
        self._threads: Dict[int, int] = {}  # thread: its nice level
        self._changed = threading.Event()
        self._lock = threading.Lock()
        self._over = False
        if gamemode:
            self._gamemode()
        self._apply()
        threading.Thread(target=self._watch, name="priority", daemon=True).start()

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

    def _alive(self) -> bool:
        if sys.platform == "win32":
            return True  # its owner calls stop()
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
            self._applied = level
            self._nice(level)

    def _windows(self, level: str) -> None:
        if self.done.get("level") == NAMES[LEVELS.index(level)]:
            return
        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x0200, False, self.pid)  # PROCESS_SET_INFORMATION
        if handle:
            if kernel.SetPriorityClass(ctypes.c_void_p(handle), WINDOWS[level]):
                self.done["level"] = NAMES[LEVELS.index(level)]
            kernel.CloseHandle(ctypes.c_void_p(handle))

    def _share(self, level: str) -> None:
        share = [("CPUWeight", _variant("t", SHARE[level]))]
        try:
            if self.scope:
                _call(False, _SYSTEMD, "SetUnitProperties", "(sba(sv))", (self.scope, True, share))
            else:
                scope = f"pimc-game-{self.pid}-{int(time.time())}.scope"
                more = [("PIDs", _variant("au", [self.pid])), ("Slice", _variant("s", "app.slice")), ("Description", _variant("s", "Minecraft"))]
                _call(False, _SYSTEMD, "StartTransientUnit", "(ssa(sv)a(sa(sv)))", (scope, "fail", more + share, []))
                self.scope = scope
            self.done["share"] = "Same share as other apps" if level == "normal" else f"{SHARE[level] / 100:g}× the processor share of other apps"
        except OSError:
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

    def _gamemode(self) -> None:
        try:
            if _call(False, _GAMEMODE, "RegisterGameByPID", "(ii)", (os.getpid(), self.pid))[0] == 0:
                self.done["gamemode"] = "GameMode on"
        except OSError:
            pass


def look_after(pid: int, level: str, gamemode: bool) -> int:
    """`launcher.py --priority`: for a game that outlives the launcher."""
    booster = Booster(pid, level, gamemode)
    while booster._alive():
        time.sleep(5)
    return 0


def helper_command(launcher: List[str], pid: int, level: str, gamemode: bool) -> List[str]:
    return [*launcher, "--priority", f"{pid}:{level}:{int(gamemode)}"]


def start_helper(launcher: List[str], pid: int, level: str, gamemode: bool, env: Dict[str, str]) -> None:
    if level == "normal" and not gamemode:
        return
    if sys.platform == "win32":
        Booster(pid, level).stop()  # once is enough
        return
    subprocess.Popen(
        helper_command(launcher, pid, level, gamemode),
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )  # fmt: skip
