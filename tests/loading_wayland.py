#!/usr/bin/env python3
"""The loading screen's own thread in a Wayland window, without a screen. Not part of the unit tests.

Usage: loading_wayland.py MINECRAFT_VERSION SCREENSHOT_FOLDER [MOD...]
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time

MODS = sys.argv[3:]
import two_players as two  # noqa: E402
from lobby import open_game  # noqa: E402


def play(mc: str) -> None:
    two.serve_friends()
    runtime = os.environ["XDG_RUNTIME_DIR"]
    two.processes.append(subprocess.Popen(["weston", "--backend=headless", "--renderer=gl", "--width=1280", "--height=720", "--socket=pi-test",
                                           "--idle-time=0", "--debug"]))
    two.DRIVER = f"SDL_VIDEODRIVER=wayland SDL_VIDEO_DRIVER=wayland WAYLAND_DISPLAY=pi-test XDG_RUNTIME_DIR={runtime}"
    time.sleep(3)
    game = open_game("Ann", 91, mc, two.install(mc), MODS)

    def shot() -> None:
        subprocess.run(["weston-screenshooter"], cwd=two.SHOTS, env={**os.environ, "WAYLAND_DISPLAY": "pi-test"}, check=False, stderr=subprocess.DEVNULL)

    end = time.time() + 240
    while not game.count("Lobby button: Multiplayer") and time.time() < end:
        shot()
        time.sleep(1)
    time.sleep(10)
    shot()
    print(re.findall(r"Loading screen: .*|.*can't have a thread.*|Created window using.*", game.text()))
    assert game.count("SDL video driver: wayland") and game.count(r"Loading screen: \d{2,} pictures"), "no thread on Wayland"


if __name__ == "__main__":
    raise SystemExit(two.run(play))
