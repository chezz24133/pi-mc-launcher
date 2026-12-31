#!/usr/bin/env python3
"""The launcher's window while the game starts, on a real screen. Not part of the unit tests.

Usage: loading_window.py MINECRAFT_VERSION SCREENSHOT_FOLDER
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = ["Loading Minecraft 26.3 with Fabric Loader 0.20.1", "Loading 186 mods:", *(f"\t- mod-{n} 1.{n}" for n in range(60)),
         "SpongePowered MIXIN Subsystem Version=0.8.7", "Vanilla bootstrap took 1396 milliseconds", "Created window using SDL video driver: x11"]  # fmt: skip


def main() -> int:
    shots = Path(sys.argv[2])
    shots.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DISPLAY": ":95", "GDK_BACKEND": "x11"}
    screen = subprocess.Popen(["Xvfb", ":95", "-screen", "0", "1280x720x24"])
    time.sleep(2)
    window = subprocess.Popen([sys.executable, str(ROOT / "launcher.py"), "--loading", str(os.getpid())], env=env, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(3)
    for number, line in enumerate(START):
        window.stdin.write(f"[12:00:00] [main/INFO]: {line}\n".encode())
        window.stdin.flush()
        time.sleep(0.1)
        if number % 10 == 0:
            subprocess.run(["import", "-window", "root", str(shots / f"window-{number:02}.png")], env=env, check=True)
    window.stdin.write(b"Reloading ResourceManager: vanilla\n")
    window.stdin.flush()  # it closes by itself, although nobody closed what it reads
    _, said = window.communicate(timeout=10)
    screen.terminate()
    print(said.decode())
    found = re.search(r"Loading window: (\d+) pictures in ([\d.]+) s", said.decode())
    assert window.returncode == 0 and found and int(found[1]) / float(found[2]) > 20, "the window isn't smooth"
    print("Everything worked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
