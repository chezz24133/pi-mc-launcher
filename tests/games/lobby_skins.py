#!/usr/bin/env python3
"""A player with a see-through outer skin in the lobby, together with mods that change how players are drawn.

Usage: lobby_skins.py MINECRAFT_VERSION SCREENSHOT_FOLDER [MOD...]
Looks at the colors of the arms, which must be there from every side. Not part of the unit tests.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
MODS = sys.argv[3:]
import two_players as two  # noqa: E402
from lobby import CHEST, open_game, started  # noqa: E402

BASE, SHELL, HAT, ARM = "#4f86d8", "#a040c060", "#5a90e0", "#20d040"
two.OPTIONS = two.OPTIONS.replace("maxFps:20", "maxFps:60")


def skin() -> bytes:
    """Arms are green. The hat covers nearly the whole face, and everything else of the outer skin is see-through."""
    draw = [f"-fill '{BASE}' -draw 'rectangle 0,0 31,15 rectangle 0,16 55,31 rectangle 16,48 47,63'",
            f"-fill '{ARM}' -draw 'rectangle 40,16 55,31 rectangle 32,48 47,63'",
            f"-fill '{SHELL}' -draw 'rectangle 0,32 55,47 rectangle 0,48 15,63 rectangle 48,48 63,63 rectangle 32,0 63,15'",
            f"-fill '{HAT}' -draw 'rectangle 40,9 47,15'"]
    eyes = " ".join(f"-fill white -draw 'point {x + 1},12 point {x + 6},12' -fill black -draw 'point {x + 2},12 point {x + 5},12'"
                    f" -fill '#702030' -draw 'point {x + 3},14 point {x + 4},14'" for x in (8, 40))
    command = f"convert -size 64x64 xc:none -alpha set -channel RGBA {' '.join(draw)} {eyes} png32:-"
    return subprocess.run(["bash", "-c", command], capture_output=True, check=True).stdout


def add_skin(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    picture = skin()
    with zipfile.ZipFile(folder / "skin.zip", "w") as pack:
        pack.writestr("pack.mcmeta", json.dumps({"pack": {"pack_format": 34, "description": "skins", "min_format": 34, "max_format": 999}}))
        for name in ("alex", "ari", "efe", "kai", "makena", "noor", "steve", "sunny", "zuri"):
            for arms in ("slim", "wide"):
                pack.writestr(f"assets/minecraft/textures/entity/player/{arms}/{name}.png", picture)
    two.OPTIONS += 'resourcePacks:["vanilla","file/skin.zip"]\nincompatibleResourcePacks:["file/skin.zip"]\n'


def green(shot: str) -> int:
    """Pixels of the arms in a screenshot, also behind the purple shell."""
    raw = subprocess.run(["convert", str(two.SHOTS / f"{shot}.png"), "-crop", "560x440+360+120", "-depth", "8", "rgb:-"], capture_output=True, check=True).stdout
    return sum(raw[i + 1] > raw[i] + 25 and raw[i + 1] > raw[i + 2] + 25 for i in range(0, len(raw) - 2, 3))


def play(mc: str) -> None:
    two.serve_friends()
    time.sleep(2)
    add_skin(two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version=mc)) / "resourcepacks")
    tries = [m for m in MODS if m in ("naked", "apart")]
    game = open_game("Ann", 91, mc, two.install(mc), [m for m in MODS if m not in tries], [f"-Dpiclient.test.{m}=true" for m in tries])
    number = 0
    while not game.count("Lobby button: Multiplayer") and number < 200:  # the loading screen
        game.shot(f"load-{number:03}")
        number += 1
        time.sleep(0.4)
    started(game)
    print("packs", re.findall(r"Reloading ResourceManager.*?(file/[^,\n]+)", game.text()))
    game.press("Face", 3)
    for number in range(3):
        game.shot(f"face-{number}")
    for name, to in (("low", 580), ("high", 900)):  # the slider for the brows
        game.tool("mousemove", 660, 490, "sleep", "0.2", "mousedown", 1, "sleep", "0.2", "mousemove", to, 490, "sleep", "0.2", "mouseup", 1, "sleep", "0.3")
        game.shot(f"face-{name}")
    game.tool("mousemove", 660, 490, "sleep", "0.2", "mousedown", 1, "sleep", "0.2", "mouseup", 1)
    game.key("Escape")
    print(re.findall(r"Loading screen: .*|.*can't have a thread.*|Lobby: the usual body.*", game.text()))
    if not mc.startswith("1."):
        assert game.count(r"Loading screen: \d{2,} pictures"), "the loading screen has no thread"
    seen = []
    x, y = CHEST
    for number in range(8):
        for corner, place in enumerate(((60, 700), (980, 60), (950, 560))):
            game.tool("mousemove", *place, "sleep", "0.5")
            game.shot(f"turn-{number}-{corner}")
            seen.append(green(f"turn-{number}-{corner}"))
        game.tool("mousemove", x, y, "sleep", "0.2", "mousedown", 3, "sleep", "0.2", "mousemove", x + 26, y, "sleep", "0.2", "mousemove", x + 52, y, "sleep", "0.2", "mouseup", 3)
    game.tool("mousemove", *CHEST, "sleep", "0.4", "mousedown", 1, "sleep", "0.2", "mousemove", 700, 260)
    for number, (x, y) in enumerate(((620, 280), (720, 260), (600, 300), (700, 280))):
        game.tool("mousemove", x, y, "sleep", "0.15")
        game.shot(f"held-{number}")
    game.tool("mouseup", 1)
    time.sleep(6)
    for emote in ("Wave", "Disco Miner"):
        game.press(emote, 0.3)
        game.tool("mousemove", 60, 700)
        for number in range(4):
            time.sleep(0.5)
            game.shot(f"emote-{emote.split()[0].lower()}-{number}")
        time.sleep(6)
    print("green pixels of the arms from 24 sides:", seen)
    print(set(re.findall(r"Lobby: (?:hidden|Essential).*", game.text())))
    if "essential" in MODS:
        assert game.count("Lobby: Essential's left side is gone"), "its red label could be there"
        game.shot("essential")
    if "naked" not in MODS:
        assert min(seen) > 1500, "an arm is missing"


if __name__ == "__main__":
    raise SystemExit(two.run(play))
