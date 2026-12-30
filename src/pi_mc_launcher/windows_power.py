"""What Hyper Drive and the graphics switch do on Windows. None of it needs an administrator password."""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import default_data_dir, write_text_atomic

HIGH_PERFORMANCE = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"  # a power plan that every Windows knows, but not every one offers
ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"
BEST_MODE = "ded574b5-45a0-4f42-8737-46345c09c238"  # the "Best performance" power mode of newer laptops
GPU_KEY = r"Software\Microsoft\DirectX\UserGpuPreferences"  # Windows Settings > Display > Graphics
FAST_GPU = "GpuPreference=2"


class _Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, text: str) -> "_Guid":
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)

    def __str__(self) -> str:
        return str(uuid.UUID(bytes_le=bytes(self.bytes)))


def _power() -> Any:
    return ctypes.WinDLL("powrprof")  # type: ignore[attr-defined]


def _note() -> Path:
    return default_data_dir() / "power-plan.json"


def plan() -> str:
    """The power plan in use."""
    found = ctypes.POINTER(_Guid)()
    if _power().PowerGetActiveScheme(None, ctypes.byref(found)) != 0:
        return ""
    text = str(found.contents)
    free = ctypes.windll.kernel32.LocalFree  # type: ignore[attr-defined]
    free.argtypes = [ctypes.c_void_p]
    free(ctypes.cast(found, ctypes.c_void_p))
    return text


def _set_plan(which: str) -> bool:
    return _power().PowerSetActiveScheme(None, ctypes.byref(_Guid.of(which))) == 0


def _mode() -> str:
    found = _Guid()
    try:
        return str(found) if _power().PowerGetActualOverlayScheme(ctypes.byref(found)) == 0 else ""
    except AttributeError:
        return ""


def _set_mode(which: str) -> bool:
    try:
        change = _power().PowerSetActiveOverlayScheme
    except AttributeError:
        return False
    change.argtypes = [_Guid]
    return change(_Guid.of(which)) == 0


def full_speed() -> bool:
    """The processor stays fast until put_back(). What was set before is written down, in case this program is killed."""
    put_back()
    before, mode = plan(), _mode()
    if before in (HIGH_PERFORMANCE, ULTIMATE):
        return True
    if not before:
        return False
    try:
        write_text_atomic(_note(), json.dumps({"owner": os.getpid(), "plan": before, "mode": mode}))
    except OSError:
        return False  # it could stay that way forever
    if _set_plan(HIGH_PERFORMANCE) or mode and _set_mode(BEST_MODE):
        return True
    _note().unlink(missing_ok=True)
    return False


def put_back() -> None:
    """Does nothing while another running launcher needs it, or if the player has chosen something else meanwhile."""
    try:
        note = json.loads(_note().read_text(encoding="utf-8"))
        owner, before, mode = int(note["owner"]), str(uuid.UUID(note["plan"])), str(note["mode"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    if owner != os.getpid() and alive(owner):
        return
    if plan() == HIGH_PERFORMANCE:
        _set_plan(before)
    elif mode and _mode() == BEST_MODE:
        _set_mode(mode)
    _note().unlink(missing_ok=True)


def _process(pid: int, rights: int) -> Optional[ctypes.c_void_p]:
    open_process = ctypes.windll.kernel32.OpenProcess  # type: ignore[attr-defined]
    open_process.restype = ctypes.c_void_p
    handle = open_process(rights, False, pid)
    return ctypes.c_void_p(handle) if handle else None


def alive(pid: int) -> bool:
    handle = _process(pid, 0x00100000)  # SYNCHRONIZE
    if handle is None:
        return False
    kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
    try:
        return kernel.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: it has not ended
    finally:
        kernel.CloseHandle(handle)


def prioritize(pid: int, priority_class: int, always_fast: bool) -> bool:
    """`always_fast`: Windows doesn't slow it down to save power, also not in the background."""
    handle = _process(pid, 0x0200)  # PROCESS_SET_INFORMATION
    if handle is None:
        return False
    kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
    try:
        # Version, what we decide (speed and timers; 0 leaves it to Windows), and what of that is slowed down
        power = (ctypes.c_ulong * 3)(1, 0x1 | 0x4 if always_fast else 0, 0)
        kernel.SetProcessInformation(handle, 4, power, ctypes.sizeof(power))  # older versions of Windows say no
        return bool(kernel.SetPriorityClass(handle, priority_class))
    finally:
        kernel.CloseHandle(handle)


def choose_gpu(java: str, fast: bool) -> None:
    """Which graphics chip Windows gives to this Java. Only takes back what it has set itself."""
    if sys.platform != "win32":
        return
    import winreg

    program = str(Path(shutil.which(java) or java).resolve())
    file = default_data_dir() / "fast-gpu.json"
    try:
        mine: List[str] = [str(p) for p in json.loads(file.read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        mine = []
    if not fast and program not in mine:
        return
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, GPU_KEY, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            parts = [p for p in str(winreg.QueryValueEx(key, program)[0]).split(";") if p]
        except FileNotFoundError:
            parts = []
        if fast and FAST_GPU in parts:
            return
        others = [p for p in parts if not p.startswith("GpuPreference=")]
        if fast:
            others.append(FAST_GPU)
        elif FAST_GPU not in parts:
            others = parts  # the player has changed it
        if others:
            winreg.SetValueEx(key, program, 0, winreg.REG_SZ, "".join(p + ";" for p in others))
        elif parts:
            winreg.DeleteValue(key, program)
    known: Dict[str, None] = dict.fromkeys(mine)
    known.pop(program, None)
    if fast:
        known[program] = None
    write_text_atomic(file, json.dumps(list(known)))
