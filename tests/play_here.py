#!/usr/bin/env python3
"""From the title screen straight into the world of its place, in real games.

Usage: play_here.py MINECRAFT_VERSION SCREENSHOT_FOLDER [essential]
Ann captures a place in her world, comes back later and goes there with Bob, who is in her party. With "essential" she is
alone, and first holds herself over Essential's buttons. Needs the same things as call_of_two.py. Not part of the unit tests.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import lobby  # noqa: E402
import two_players as two  # noqa: E402

two.OPTIONS = two.OPTIONS.replace("renderDistance:2", "renderDistance:5")
READY = "Lobby: the place is ready"
WARM = "Lobby: the place in that world is loaded"
IN = r"Server thread/INFO\]: .*{} joined the game"
AT = r"{}\[.*logged in with entity id \d+ at \(\S*?\]?(-?[\d.]+), (-?[\d.]+), (-?[\d.]+)\)"


def capture(game: two.Game) -> None:
    two.wait("the village", lambda: game.count(READY), 90)
    time.sleep(2)
    game.press("Play here", 1)
    game.shot("0-nothing-captured")
    assert not game.count("entering the world"), "there is nothing to enter"
    game.press("Singleplayer", 8)
    two.choose_creative(game)
    game.click(440, 692)
    two.wait("the world", lambda: "Ann joined the game" in game.text(), 180)
    time.sleep(20)
    game.key("Escape")
    game.click(108, 644, 1)  # Capture for title
    two.wait("the place is saved", lambda: game.count("Captured a place"), 60)
    # Somewhere else afterwards, so that it shows who decides where she appears
    game.key("Escape")
    game.key("t")
    game.tool("type", "--delay", "60", "/tp @s ~200 ~40 ~")
    game.key("Return")
    time.sleep(6)
    game.key("Escape")
    game.click(640, 408, 8)  # Save and Quit


def hold_over_essential(game: two.Game) -> None:
    buttons = re.findall(r"Lobby mod button: (<essential_\S+>) (-?\d+) (-?\d+)", game.text())
    print("Essential has", buttons)
    x, y = (int(n) * 2 for n in buttons[-1][1:])
    game.tool("mousemove", *lobby.CHEST, "sleep", "0.4", "mousedown", 1, "sleep", "0.3", "mousemove", x + 200, y, "sleep", "0.5", "mousemove", x, y)
    time.sleep(1.5)
    game.shot("4-held-over-essential")
    game.tool("mousemove", 640, 300, "sleep", "0.5", "mouseup", 1)
    time.sleep(6)


def play(mc: str) -> None:
    essential = "essential" in sys.argv[3:]
    two.serve_friends()
    time.sleep(2)
    ann, bob = two.Launcher("Ann"), two.Launcher("Bob")
    two.wait("two players online", lambda: ann.state and bob.state, 20)
    prepared = two.install(mc)
    game = lobby.open_game("Ann", 91, mc, prepared, ["essential"] if essential else [])
    lobby.started(game)
    capture(game)
    two.wait("the captured place", lambda: game.count(READY) >= 2, 90)
    two.wait("its world waits behind it", lambda: game.count(WARM), 90)
    time.sleep(3)
    game.shot("1-title-with-world")
    assert game.count(IN.format("Ann")) == 1, "she is in it already"

    # The list of worlds has to find it unlocked, and it is loaded again afterwards
    game.press("Singleplayer", 5)
    game.shot("2-list-of-worlds")
    assert game.count("the world behind the title screen is closed") == 1
    game.key("Escape")
    two.wait("it waits again", lambda: game.count(WARM) == 2, 90)
    time.sleep(2)

    if essential:
        hold_over_essential(game)
    else:
        two.befriend(ann, bob)
        guest = lobby.open_game("Bob", 92, mc, prepared, [])
        lobby.started(guest)
        ann.client.do("invite", id=two.player_id("Bob"))
        two.wait("an invitation", lambda: bob.state["invites"], 10)
        bob.client.do("enter", id=two.player_id("Ann"))
        two.wait("a party of two", lambda: len(ann.state["party"]) == 2, 10)
        time.sleep(6)
        game.shot("4-party")

    # Held and thrown to the side, right before the click
    game.tool("mousemove", *lobby.CHEST, "sleep", "0.3", "mousedown", 1, "sleep", "0.2", "mousemove", 420, 200, "sleep", "0.5", "mouseup", 1)
    x, y = re.findall(r"Lobby button: Play here (-?\d+) (-?\d+)", game.text())[-1]
    game.tool("mousemove", int(x) * 2, int(y) * 2, "sleep", "0.2", "mousedown", 1, "sleep", "0.1", "mouseup", 1)
    start = time.monotonic()
    for number in range(60):
        game.shot(f"5-enter-{number:02}-{time.monotonic() - start:04.1f}")
        if game.count("Lobby: entered the world"):
            break
        time.sleep(0.05)
    game.shot("6-in-world")
    time.sleep(1)
    game.shot("6-in-world-later")
    two.wait("Ann is in her world", lambda: game.count(IN.format("Ann")) == 2, 30)
    two.wait("without the usual way", lambda: game.count("Lobby: entered the world"), 30)
    first, second = [tuple(map(float, found)) for found in re.findall(AT.format("Ann"), game.text())]
    print("Ann was at", first, "and came back at", second)
    assert abs(first[0] - second[0]) < 3 and abs(first[2] - second[2]) < 3, "she is somewhere else"
    if not essential:
        two.wait("Bob is there too", lambda: game.count(IN.format("Bob")) == 1, 90)
        theirs = tuple(map(float, re.findall(AT.format("Bob"), game.text())[-1]))
        print("Bob is at", theirs)
        assert 0.5 < ((second[0] - theirs[0]) ** 2 + (second[2] - theirs[2]) ** 2) ** 0.5 < 2, "Bob is not next to her"
        time.sleep(12)
        game.shot("7-with-bob")
        guest.shot("7-bob-sees")
    game.key("Escape")
    game.shot("8-pause")
    game.click(640, 408, 8)
    two.wait("it waits once more", lambda: game.count(WARM) == 3, 90)
    game.shot("9-title-again")
    print("\n".join(re.findall(r".*(?:Lobby: (?:the world|enter|opening|the place|could)|[Mm]ixin.*piclient|Exception).*", game.text())[:60]))
    for pattern in ("Lobby: can't draw", "Can't load the place", "could not enter", "the usual way", "can't wait behind"):
        assert not game.count(pattern), pattern


if __name__ == "__main__":
    raise SystemExit(two.run(play))
