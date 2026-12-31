#!/usr/bin/env python3
"""Exclusive fullscreen in real games, as the launcher starts them for Discord's overlay: at every resolution the window has to
be as large as the screen, or the overlay doesn't fit. Not part of the unit tests.

Usage: fullscreen_overlay.py MINECRAFT_VERSION SCREENSHOT_FOLDER BACKEND RESOLUTION...
Needs the same things as call_of_two.py, and openbox, x11-utils and Xorg with its dummy driver.
"""

from __future__ import annotations

import functools
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402
from lobby import open_game  # noqa: E402

SCREEN = (1280, 720)
MODES = {  # each exactly 60 pictures a second
    "640x350": "24 640 656 720 800 350 387 389 500 -hsync -vsync",
    "800x600": "37.5 800 840 900 1000 600 601 605 625 -hsync -vsync",
    "1024x576": "45 1024 1060 1130 1250 576 577 580 600 -hsync -vsync",
}
LINES = "\n".join(f'  Modeline "{name}" {line}' for name, line in MODES.items())
NAMES = " ".join(f'"{name}"' for name in MODES)
# Xvfb has only one mode
CONFIG = f"""
Section "Device"
  Identifier "card"
  Driver "dummy"
  VideoRam 64000
EndSection
Section "Monitor"
  Identifier "monitor"
  HorizSync 5-200
  VertRefresh 5-200
  Modeline "1280x720" 72 1280 1300 1400 1600 720 722 728 750
{LINES}
EndSection
Section "Screen"
  Identifier "screen"
  Device "card"
  Monitor "monitor"
  DefaultDepth 24
  SubSection "Display"
    Depth 24
    Virtual 1280 720
    Modes "1280x720" {NAMES}
  EndSubSection
EndSection
Section "ServerFlags"
  Option "AutoAddDevices" "false"
  Option "AutoAddGPU" "false"
EndSection
"""
PLAIN = two.OPTIONS
start_game = two.start_game


def ask(display: str, *command: str) -> str:
    return subprocess.run(command, env={**os.environ, "DISPLAY": display}, capture_output=True, text=True, check=False).stdout


def start(display: str, *args: object, **more: object) -> object:
    """The screen is there by now, the game is not."""
    two.processes.append(subprocess.Popen(["openbox"], env={**os.environ, "DISPLAY": display}, stderr=subprocess.DEVNULL))
    screens = ask(display, "xrandr")
    print(screens, flush=True)
    assert all(name in screens for name in MODES), "the screen has not all modes"
    return start_game(*args, **more, x11=True)


def window(game: two.Game) -> tuple:
    """The one in front, which is what Discord asks for too."""
    front = re.search(r"0x[0-9a-f]+", ask(game.display, "xprop", "-root", "_NET_ACTIVE_WINDOW"))
    text = ask(game.display, "xwininfo", "-id", front[0]) if front else ""
    assert "Minecraft" in text, f"in front is {text}"
    return tuple(int(n) for n in re.findall(r"(?:Absolute upper-left [XY]|Width|Height): +(-?\d+)", text))


def colours(picture: Path, box: str) -> int:
    """How many there are in a part of a picture. A part that the game doesn't reach has one."""
    return int(subprocess.run(["convert", str(picture), "-crop", box, "+repage", "-format", "%k", "info:"], capture_output=True, text=True, check=True).stdout)


def play_in(mc: str, prepared: object, backend: str, mode: str, screen: int) -> None:
    width, height = map(int, mode.split("x"))
    value = f"{mode}@60:24" if mc.startswith("1.") else json.dumps(
        {"width": width, "height": height, "red_bits": 8, "green_bits": 8, "blue_bits": 8, "refresh_rate": 60.0}, separators=(",", ":")
    )  # fmt: skip
    two.OPTIONS = PLAIN + f'fullscreen:true\nexclusiveFullscreen:true\nfullscreenResolution:{value}\npreferredGraphicsBackend:"{backend}"\n'
    two.start_game = functools.partial(start, f":{screen}")
    game = open_game(f"Full{screen}", screen, mc, prepared, [])
    two.wait("the title screen", lambda: game.count("Lobby button: Multiplayer"), 240)
    time.sleep(10)
    name = f"{backend}-{mode}"
    game.shot(name)
    print(name, re.findall(r"Fullscreen in .*|(?:Using|Failed|Trying|Skipping|Unable|Could).*(?:[Bb]ackend|ulkan).*|.*ulkan.*|Exclusive target.*|falling back.*", game.text()), flush=True)
    whole = (0, 0, *SCREEN)

    def fits(when: str) -> None:
        print(name, when, window(game), flush=True)
        assert window(game) == whole, f"{name}: the window is {window(game)} {when}"
        assert f"current {SCREEN[0]} x {SCREEN[1]}" in ask(game.display, "xrandr"), f"{name}: the screen's mode was changed"

    fits("at the start")
    assert game.count(f"Fullscreen in {mode}"), f"{name}: not asked for"
    for corner in ("300x160+0+0", "300x160+980+0", "300x160+0+560", "300x160+980+560"):
        assert colours(two.SHOTS / f"{name}.png", corner) > 20, f"{name}: nothing is drawn at {corner}"

    pictures = two.PATHS.game_dir(two.Profile(id=game.name.lower(), name=game.name, mc_version=mc)) / "screenshots"
    game.key("F2")
    two.wait("a picture of what the game draws", lambda: any(pictures.glob("*.png")), 20)
    time.sleep(2)
    size = subprocess.run(["identify", "-format", "%wx%h", str(next(pictures.glob("*.png")))], capture_output=True, text=True, check=True).stdout
    assert size == mode, f"{name}: the game draws in {size}"

    # A click has to land where the button is seen
    scale = next(s for s in (2, 1) if s == 1 or (width // s >= 320 and height // s >= 240))
    x, y = map(int, re.findall(r"Lobby button: Pi Client (-?\d+) (-?\d+)", game.text())[-1])
    game.click(round(x * scale * SCREEN[0] / width), round(y * scale * SCREEN[1] / height), 3)
    game.shot(f"{name}-menu")
    different = subprocess.run(
        ["compare", "-metric", "AE", "-fuzz", "8%", str(two.SHOTS / f"{name}.png"), str(two.SHOTS / f"{name}-menu.png"), "null:"], capture_output=True, text=True, check=False
    ).stderr  # fmt: skip
    print(name, "pixels changed by the click:", different)
    assert float(different.split()[0]) > 150_000, f"{name}: the click missed the button"
    game.key("Escape")

    game.key("F11")
    time.sleep(4)
    game.shot(f"{name}-window")
    print(name, "in a window", window(game))
    game.key("F2")
    time.sleep(3)
    newest = max(pictures.glob("*.png"), key=lambda p: p.stat().st_mtime)
    size = subprocess.run(["identify", "-format", "%wx%h", str(newest)], capture_output=True, text=True, check=True).stdout
    assert size == "{2}x{3}".format(*window(game)), f"{name}: in a window of {window(game)} the game draws in {size}"
    game.key("F11")
    time.sleep(4)
    game.shot(f"{name}-again")
    fits("after a window")
    options = (pictures.parent / "options.txt").read_text()
    print(name, re.findall(r".*ullscreen.*", options))
    assert mc.startswith("1.") or "exclusiveFullscreen:true" in options, f"{name}: the setting was lost"
    game.process.terminate()
    game.process.wait(30)


def play(mc: str) -> None:
    config = two.ROOT / "xorg.conf"
    config.write_text(CONFIG)
    # With a seat of its own it doesn't look for a console
    two.X_SERVER = ["sudo", "-n", "/usr/lib/xorg/Xorg", "{}", "-config", str(config), "-noreset", "-ac", "-seat", "seat-9"]
    two.serve_friends()
    prepared = two.install(mc)
    for number, mode in enumerate(sys.argv[4:]):
        play_in(mc, prepared, sys.argv[3], mode, 91 + number)


if __name__ == "__main__":
    raise SystemExit(two.run(play))
