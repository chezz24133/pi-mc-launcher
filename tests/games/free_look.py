#!/usr/bin/env python3
"""Looks past straight up and down in a real game, and walks upside down. The world's own server has to agree on the direction.

Usage: free_look.py MINECRAFT_VERSION SCREENSHOT_FOLDER
Needs the same things as lobby.py. Not part of the unit tests.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402
from lobby import open_game, started  # noqa: E402
from play_here import say  # noqa: E402

two.FEATURES["FREE_LOOK"] = True
LOOK = r"Look: (-?\d+) there (-?\d+) apart (\S+) at (\S+) (\S+) to (\S+) (\S+)"


def look(game: two.Game) -> list:
    """Your pitch, that on the server, how far apart they look, where you are, and where you look."""
    time.sleep(1.2)  # until both have told
    return [float(n) for n in re.findall(LOOK, game.text())[-1]]


def turn(game: two.Game, step: int, least: int, most: int) -> list:
    for _ in range(80):
        now = look(game)
        if least <= now[0] <= most:
            return now
        game.tool("mousemove_relative", "--", 0, step)
    raise AssertionError(f"the view stays at {now}")


def walk(game: two.Game) -> float:
    """How far forward that went, as you see it."""
    before = look(game)
    game.tool("keydown", "w", "sleep", "0.8", "keyup", "w")
    time.sleep(1)
    after = look(game)
    return (after[3] - before[3]) * before[5] + (after[4] - before[4]) * before[6]


def play(mc: str) -> None:
    game = open_game("Ann", 91, mc, two.install(mc), [])
    started(game)
    game.press("Singleplayer", 8)
    two.choose_creative(game)
    game.click(440, 692)
    two.wait("a world", lambda: "Ann joined the game" in game.text(), 180)
    time.sleep(15)
    game.shot("1-usual")
    say(game, "/gamemode spectator")  # nothing is in the way then
    say(game, "/tp @s ~ 120 ~ 0 0")
    for name, step, least, most in (("down", 40, 125, 150), ("up", -40, -150, -125)):
        forward = walk(game) if name == "down" else None
        print("the usual way forward:", forward)
        assert forward is None or forward > 1, "walking is broken"
        mine, there, apart, *_ = turn(game, step, least, most)
        game.shot(f"2-{name}")
        print(name, mine, there, apart)
        assert abs(there) <= 90 and apart < 0.03, "the server thinks you look somewhere else"
        forward = walk(game)
        print("upside down forward:", forward)
        assert forward > 0.5, "forward is not where you look"
    turn(game, -40, 0, 60)  # on and on the same way, until you are upright again
    game.shot("3-around")
    assert walk(game) > 0.5, "walking is broken after going around"
    assert not re.search(r"InvalidInjection|Mixin apply.*failed|InvalidMixin", game.text()), "a mixin failed"


if __name__ == "__main__":
    raise SystemExit(two.run(play))
