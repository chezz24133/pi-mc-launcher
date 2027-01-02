"""The few things that Windows and Linux do differently."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

IS_WINDOWS = sys.platform == "win32"
JAVA_EXE = "java.exe" if IS_WINDOWS else "java"
# Without this, Windows opens a black console window for every program we start
NO_WINDOW: Dict[str, Any] = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def replace_file(src: Path, dest: Path) -> None:
    """Move src over dest. Windows refuses while another program, such as a virus scanner, has dest open."""
    for _ in range(20 if IS_WINDOWS else 0):
        try:
            os.replace(src, dest)
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(src, dest)


def open_path(target: object, env: Dict[str, str]) -> None:
    """Open a file, folder or web page in the program the player normally uses."""
    if sys.platform == "win32":
        os.startfile(str(target))
    else:
        subprocess.Popen(["xdg-open", str(target)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ask_to_close(proc: "subprocess.Popen[str]") -> None:
    """Ask a game to quit so that it saves its world. On Windows, terminate() would kill it at once."""
    if IS_WINDOWS:
        subprocess.Popen(
            ["taskkill", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **NO_WINDOW
        )
    else:
        proc.terminate()


def link(path: Path, target: Path) -> None:
    """Make path a symbolic link to target."""
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        if getattr(exc, "winerror", None) != 1314:
            raise
        raise PermissionError(
            "Windows only allows this in Developer Mode. Turn it on in Windows Settings, then try again."
        ) from exc


def java_roots() -> List[Path]:
    """Folders in which Java versions are usually installed."""
    if not IS_WINDOWS:
        return [Path("/usr/lib/jvm"), Path("/opt/jdk"), Path("/opt/java")]
    programs = [os.environ.get("ProgramFiles"), os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]
    vendors = ("Java", "Eclipse Adoptium", "Microsoft", "Zulu", "BellSoft", "Amazon Corretto")
    return [Path(base) / vendor for base in programs if base for vendor in vendors]


def windows_ram_mb() -> int:
    """Installed memory in MiB, or 0 if Windows doesn't say."""
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in ("total", "free", "tp", "fp", "tv", "fv", "ev")
        ]

    status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
    return int(status.total // (1024 * 1024)) if ok else 0


def nameservers() -> List[str]:
    """The DNS servers this computer uses."""
    if IS_WINDOWS:
        return _windows_nameservers()
    try:
        text = Path("/etc/resolv.conf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return re.findall(r"^\s*nameserver\s+(\S+)", text, re.MULTILINE)


def _windows_nameservers() -> List[str]:
    import ctypes

    class Address(ctypes.Structure):
        pass

    Address._fields_ = [
        ("next", ctypes.POINTER(Address)),
        ("ip", ctypes.c_char * 16),
        ("mask", ctypes.c_char * 16),
        ("context", ctypes.c_ulong),
    ]

    class FixedInfo(ctypes.Structure):
        _fields_ = [
            ("host", ctypes.c_char * 132),
            ("domain", ctypes.c_char * 132),
            ("current", ctypes.c_void_p),
            ("servers", Address),
        ]

    get_params = ctypes.windll.iphlpapi.GetNetworkParams  # type: ignore[attr-defined]
    size = ctypes.c_ulong(0)
    get_params(None, ctypes.byref(size))
    buf = ctypes.create_string_buffer(max(size.value, ctypes.sizeof(FixedInfo)))
    if get_params(buf, ctypes.byref(size)) != 0:
        return []
    found: List[str] = []
    entry = ctypes.cast(buf, ctypes.POINTER(FixedInfo)).contents.servers
    while True:
        if entry.ip:
            found.append(entry.ip.decode("ascii"))
        if not entry.next:
            return found
        entry = entry.next.contents


def create_windows_shortcut(dest: Path, command: List[str], description: str) -> None:
    """Save a .lnk file that runs command."""
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:PIMC_LNK);"
        "$s.TargetPath = $env:PIMC_TARGET; $s.Arguments = $env:PIMC_ARGS; $s.Description = $env:PIMC_ABOUT; $s.Save()"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "PIMC_LNK": str(dest),
        "PIMC_TARGET": shutil.which(command[0]) or command[0],
        "PIMC_ARGS": subprocess.list2cmdline(command[1:]),
        "PIMC_ABOUT": description,
    }
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env=env, capture_output=True, text=True, errors="replace", timeout=60, **NO_WINDOW,
    )  # fmt: skip
    if proc.returncode != 0 or not dest.is_file():
        raise OSError(f"Windows could not create the shortcut. {proc.stderr.strip()[:200]}".strip())
