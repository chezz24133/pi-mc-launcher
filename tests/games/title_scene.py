#!/usr/bin/env python3
"""The 3D place behind the title screen in a real game: the village, the ragdoll, a place captured in a world, and Minecraft's own picture.

Usage: title_scene.py MINECRAFT_VERSION SCREENSHOT_FOLDER [MOD...]
Needs the same things as call_of_two.py. Not part of the unit tests.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import lobby  # noqa: E402
import two_players as two  # noqa: E402

two.OPTIONS = two.OPTIONS.replace("renderDistance:2", "renderDistance:6")
READY = "Lobby: the place is ready"


def pick(game: two.Game, row: int) -> None:
    """In the list of places, which is drawn at twice the size."""
    game.click(150, (32 + row * 20 + 9) * 2, 4)


def play(mc: str) -> None:
    two.serve_friends()
    time.sleep(2)
    ann = two.Launcher("Ann")
    two.wait("Ann is online", lambda: ann.state, 20)
    game = lobby.open_game("Ann", 91, mc, two.install(mc), sys.argv[3:])
    lobby.started(game)
    two.wait("the village", lambda: game.count(READY), 90)
    time.sleep(3)
    game.shot("1-village")
    lobby.grab(game)
    game.tool("mousemove", 1270, 300)
    time.sleep(2)
    game.shot("3-looked-aside")

    game.press("Place", 3)
    game.shot("4-places")
    pick(game, 1)
    game.shot("4-picture")
    pick(game, 0)
    game.key("Escape")

    game.press("Singleplayer", 8)
    two.choose_creative(game)
    game.click(440, 692)
    two.wait("the world", lambda: "Ann joined the game" in game.text(), 180)
    time.sleep(25)
    game.shot("5-world")
    game.key("Escape")
    game.shot("5-pause")
    game.click(108, 644, 1)
    game.shot("5-capturing")
    two.wait("the place is saved", lambda: game.count("Captured a place"), 60)
    time.sleep(1)
    game.shot("5-captured")
    before = game.count(READY)
    game.click(640, 408, 10)
    two.wait("the captured place", lambda: game.count(READY) > before, 90)
    time.sleep(4)
    game.shot("6-captured-place")
    game.press("Place", 3)
    game.shot("6-places")
    for pattern in ("Lobby: can't draw", "Could not save the place", "Lobby: can't build", "Can't load the place"):
        assert not game.count(pattern), pattern
    print("\n".join(re.findall(r".*(?:Lobby: the place|Lobby: place|Captured a place|Stutter:|[Mm]ixin.*piclient).*", game.text())[:40]))


if __name__ == "__main__":
    raise SystemExit(two.run(play))
