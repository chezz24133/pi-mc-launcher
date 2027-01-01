#!/usr/bin/env python3
"""Two players in one world: the fun switches, then both die and have to fall over as ragdolls.

Usage: ragdolls.py MINECRAFT_VERSION SCREENSHOT_FOLDER [mods]
Needs the same things as two_players.py. Not part of the unit tests.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402
from lobby import open_game  # noqa: E402
from play_here import say  # noqa: E402

two.FEATURES.update(LOOK_AROUND=True, LEAN=True)
two.KEYS.update(BIG_HEADS="key.keyboard.u", PAPER="key.keyboard.g", FAR_CAMERA="key.keyboard.h")
VIEW = r"View: (-?\d+) right, (-?\d+) down, leans (-?\d+), you look at (-?\d+)"
STILL = r"Body of {}: lies still, (\S+) in blocks, elbows (\S+) (\S+), knees (\S+) (\S+)"


def views(game: two.Game) -> list:
    return [tuple(map(int, found)) for found in re.findall(VIEW, game.text())]


def switches(ann: two.Game) -> None:
    before = len(views(ann))
    ann.tool("keydown", "Alt_L")
    for _ in range(6):
        ann.tool("mousemove_relative", "--", 60, 0, "sleep", "0.2")
    time.sleep(1)
    ann.shot("1-looks-around")
    seen = views(ann)[before:]
    ann.tool("keyup", "Alt_L")
    print("looked around:", seen)
    assert seen and abs(seen[-1][0]) > 15 and len({v[3] for v in seen}) == 1, "the camera must turn, and you must not"
    time.sleep(2)
    after = len(views(ann))
    time.sleep(1.5)
    assert len(views(ann)) == after, "the camera does not come back"
    for key, sign in (("d", 1), ("a", -1)):
        before = len(views(ann))
        ann.tool("keydown", key, "sleep", "1.2")
        ann.shot(f"2-leans-{key}")
        ann.tool("keyup", key)
        leans = [v[2] for v in views(ann)[before:]]
        print("leans", key, leans)
        assert leans and max(n * sign for n in leans) > 1, "no leaning"
    for key, name in (("u", "big-heads"), ("g", "paper")):
        ann.key(key)
        ann.shot(f"3-{name}")
        ann.key(key)
    ann.key("F5")
    ann.shot("4-usual-camera")
    ann.key("h")
    ann.shot("4-far-camera")
    ann.key("h")
    ann.key("F5")
    ann.key("F5")


def limp(ann: two.Game, bob: two.Game) -> None:
    """Bob goes limp with the key. Ann sees it, and he can't walk until he gets up."""
    at = r"Limp: at (\S+) (\S+) (\S+), body (\S+) away"
    bob.key("x")
    for game in (ann, bob):
        two.wait(f"Bob is limp in {game.name}'s game", lambda: game.count("Body of Bob: falls") == 1, 5)
    time.sleep(3)
    ann.shot("4-Bob-limp")
    bob.shot("4-own-limp")
    before = re.findall(at, bob.text())[-1]
    bob.tool("keydown", "w", "sleep", "1", "keyup", "w")
    time.sleep(1)
    after = re.findall(at, bob.text())[-1]
    print("limp at", before, after)
    assert before[:3] == after[:3], "he walks while he is limp"
    say(ann, "/tp Bob ~ ~3 ~4 150 0")  # falls, and the body with him
    time.sleep(3)
    away = [float(a[3]) for a in re.findall(at, ann.text())]
    print("the body was away by", away)
    assert away[-1] < 1.6 and max(away) < 6, "the body is not where he is"
    bob.key("space")
    for game in (ann, bob):
        two.wait(f"he gets up in {game.name}'s game", lambda: game.count("Body of Bob: gets up") == 1, 5)
    time.sleep(2)
    ann.shot("4-Bob-up")
    bob.tool("keydown", "a", "sleep", "0.5", "keyup", "a")
    bob.shot("4-own-up")


def falls(watcher: two.Game, who: str, before: dict) -> None:
    def more(what: str) -> bool:
        return watcher.count(f"Body of {who}: {what}") > before.get(what, 0)

    two.wait(f"{who} falls in {watcher.name}'s game", lambda: more("falls"), 10)
    for number in range(4):
        watcher.shot(f"5-{who}-dies-for-{watcher.name}-{number}")
    two.wait(f"{who} lies still", lambda: more("lies still"), 12)
    deep, *bends = map(float, re.findall(STILL.format(who), watcher.text())[-1])
    print(who, "deep", deep, "bends", bends)
    assert deep < 0.08, "a body inside of blocks"
    watcher.shot(f"6-{who}-lies-for-{watcher.name}")


def play(mc: str) -> None:
    mods = sys.argv[3:]
    two.serve_friends()
    time.sleep(2)
    first, second = two.Launcher("Ann"), two.Launcher("Bob")
    two.wait("both online", lambda: first.state and second.state, 20)
    two.befriend(first, second)
    prepared = two.install(mc)
    ann = open_game("Ann", 91, mc, prepared, mods)
    two.open_world(ann, lambda: second.state["friends"][0]["status"] == "game")
    two.wait("Bob sees the world", second.worlds, 20)
    bob = two.Game("Bob", 92, mc, prepared, join=two.player_id("Ann"))
    two.wait("Bob joins", lambda: ann.count(r"Server thread/INFO\]: .*Bob joined the game"), 240)
    time.sleep(15)
    ann.key("Escape")
    for order in ("time set noon", "fill ~-9 249 ~-9 ~9 249 ~9 stone", "fill ~-9 249 ~6 ~9 251 ~9 oak_planks", "fill ~1 250 ~4 ~3 250 ~4 stone_slab",
                  "tp @s ~ 250 ~ 0 10", "tp Bob ~ ~ ~4 150 0"):
        say(ann, "/" + order)
    time.sleep(3)
    switches(ann)
    say(ann, "/tp @s ~ 250 ~ 0 10")
    say(ann, "/tp Bob ~ ~ ~4 150 0")
    time.sleep(2)
    limp(ann, bob)
    lay = ann.count("Body of Bob: lies still")
    say(ann, "/kill Bob")
    falls(ann, "Bob", {"falls": 1, "lies still": lay})
    two.wait("he stays there after the game took him away", lambda: ann.count("Body of Bob: stays"), 5)
    assert bob.count("Body of Bob: falls") == 2, "Bob doesn't see himself fall"
    bob.shot("7-own-death")
    two.wait("the body goes away", lambda: ann.count("Body of Bob: gone"), 20)
    say(ann, "/kill @s")
    falls(ann, "Ann", {})
    two.wait("her body stays too", lambda: ann.count("Body of Ann: stays"), 5)
    time.sleep(8)
    assert not ann.count("Body of Ann: gone"), "her body goes away while she looks at it"
    ann.click(640, 344, 3)  # Respawn
    two.wait("and goes away", lambda: ann.count("Body of Ann: gone"), 20)
    ann.key("F5")
    ann.shot("8-alive-again")
    for game in (ann, bob):
        assert not re.search(r"InvalidInjection|Mixin apply.*failed|InvalidMixin", game.text()), "a mixin failed"
    ann.key("Shift_R")
    ann.click(530, 210)
    ann.shot("9-menu")
    ann.tool("mousemove", 640, 360, "click", 5, "click", 5, "click", 5, "click", 5)
    time.sleep(1)
    ann.shot("9-menu-below")


if __name__ == "__main__":
    raise SystemExit(two.run(play))
