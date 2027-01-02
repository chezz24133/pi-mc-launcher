"""One launcher per data folder: starting it again only brings the one that already runs to the front."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import socket
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict

from .bundle import launch_command
from .config import write_text_atomic
from .system import create_windows_shortcut

FILE = "running.json"  # the port on this computer, and the word that proves that you may read this folder
LONGEST = 4096


def ask(folder: Path, order: Dict[str, Any]) -> bool:
    """Sends an order to the running launcher. False if there is none."""
    try:
        there = json.loads((folder / FILE).read_text(encoding="utf-8"))
        with socket.create_connection(("127.0.0.1", int(there["port"])), timeout=3) as line:
            if sys.platform == "win32":
                import ctypes

                ctypes.windll.user32.AllowSetForegroundWindow(int(there["pid"]))
            line.sendall(json.dumps({**order, "word": there["word"]}).encode() + b"\n")
            return line.recv(16) == b"ok\n"
    except (OSError, ValueError, KeyError, TypeError):
        return False


class Doorbell:
    """Listens for `ask`. `on_order` is called on another thread."""

    def __init__(self, folder: Path, on_order: Callable[[Dict[str, Any]], None]) -> None:
        self._file, self._on_order, self._word = folder / FILE, on_order, secrets.token_hex(16)
        self._server = socket.create_server(("127.0.0.1", 0))
        folder.mkdir(parents=True, exist_ok=True)
        there = {"port": self._server.getsockname()[1], "pid": os.getpid(), "word": self._word}
        write_text_atomic(self._file, json.dumps(there), mode=0o600)
        threading.Thread(target=self._listen, name="doorbell", daemon=True).start()

    def _listen(self) -> None:
        while True:
            try:
                line, _address = self._server.accept()
            except OSError:
                return  # closed
            with line:
                try:
                    line.settimeout(2)
                    data = b""
                    while not data.endswith(b"\n") and len(data) < LONGEST:
                        more = line.recv(LONGEST)
                        if not more:
                            break
                        data += more
                    order = json.loads(data)
                    if not hmac.compare_digest(str(order.pop("word")).encode(), self._word.encode()):
                        continue
                    line.sendall(b"ok\n")
                except (OSError, ValueError, KeyError, AttributeError):
                    continue
            self._on_order(order)

    def close(self) -> None:
        try:
            if json.loads(self._file.read_text(encoding="utf-8")).get("word") == self._word:
                self._file.unlink()
        except (OSError, ValueError):
            pass
        try:
            self._server.shutdown(socket.SHUT_RDWR)  # wakes the thread up
        except OSError:
            pass
        self._server.close()


# Starting together with the computer


def login_file() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/PiMC Launcher.lnk"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "dev.local.PiMcLauncher.desktop"


def starts_at_login() -> bool:
    return login_file().is_file()


def start_at_login(on: bool, launcher_py: Path) -> None:
    file = login_file()
    if not on:
        file.unlink(missing_ok=True)
        return
    command = [*launch_command(launcher_py), "--background"]
    if sys.platform == "win32":
        create_windows_shortcut(file, command, "PiMC Launcher in the background")
        return
    from ..content.extras import desktop_command

    write_text_atomic(
        file,
        "[Desktop Entry]\nType=Application\nName=PiMC Launcher\n"
        "Comment=Friends and notifications in the background\n"
        f"Exec={desktop_command(command)}\nIcon=dev.local.PiMcLauncher\nTerminal=false\n",
    )
