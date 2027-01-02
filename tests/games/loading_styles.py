#!/usr/bin/env python3
"""Loading animations in a real game, and the list to choose one there. Not part of the unit tests.

Usage: loading_styles.py MINECRAFT_VERSION SCREENSHOT_FOLDER STYLE...
Needs the same things as call_of_two.py.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402
from lobby import open_game  # noqa: E402

from pi_mc_launcher.game.loading_art import STYLES, choose, chosen  # noqa: E402


def load(mc: str, prepared: object, style: str, screen: int) -> two.Game:
    choose(two.ROOT, style)
    game = open_game(f"Ann{screen}", screen, mc, prepared, [])  # each with a log of its own
    number = 0
    end = time.monotonic() + 240
    while not game.count("Lobby button: Multiplayer") and time.monotonic() < end:
        # The first ones are of an empty screen
        if game.count("Created window|Backend library|LWJGL"):
            game.shot(f"load-{style}-{number:02}")
            number += 1
        time.sleep(0.6)
    time.sleep(8)
    game.shot(f"title-after-{style}")
    print(style, re.findall(r"Loading screen: .*|.*can't have a thread.*", game.text()), flush=True)
    assert game.count("Lobby button: Multiplayer"), "the title screen didn't come"
    return game


def pick(game: two.Game) -> None:
    """In the game's own list, which is drawn at twice the size."""
    game.press("Pi Client", 2)
    game.click(540, 212)
    game.shot("menu")
    game.click(842, 516, 2)
    game.shot("list")
    names = list(STYLES)
    for name in names:
        game.tool("mousemove", 120, (32 + names.index(name) * 20 + 9) * 2)
        time.sleep(2)
        game.shot(f"list-{name}")
    for name in ("mine", "ring"):
        game.click(120, (32 + names.index(name) * 20 + 9) * 2)
        two.wait(f"the launcher knows that {name} was chosen", lambda name=name: chosen(two.ROOT) == name, 5)
    game.shot("list-chosen")
    game.key("Escape")
    game.shot("menu-again")


def play(mc: str) -> None:
    two.serve_friends()
    prepared = two.install(mc)
    for number, style in enumerate(sys.argv[3:]):
        game = load(mc, prepared, style, 91 + number)
        if number == 0:
            pick(game)
        assert not game.count("Loading screen can't|LoadingArt.*Exception|Could not save the loading screen")
        game.process.terminate()
        game.process.wait(30)


if __name__ == "__main__":
    raise SystemExit(two.run(play))
