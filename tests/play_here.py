#!/usr/bin/env python3
"""From the title screen straight into the world of its place, in real games.

Usage: play_here.py MINECRAFT_VERSION SCREENSHOT_FOLDER [essential]
Ann goes into the mini world of the village first. She captures a place in her own world, comes back later and goes there
with Bob, who is in her party. He captures it too, on a server for him, and gets a mini world of it. With "essential" she is
alone, and first holds herself over Essential's buttons. Needs the same things as call_of_two.py. Not part of the unit tests.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from typing import Callable

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import lobby  # noqa: E402
import two_players as two  # noqa: E402

two.OPTIONS = two.OPTIONS.replace("renderDistance:2", "renderDistance:5")
READY = "Lobby: the place is ready"
WARM = "Lobby: the place in that world is loaded"
IN = r"Server thread/INFO\]: .*{} joined the game"
PROBLEMS = "Lobby: can't draw|Can't load the place|could not enter|the usual way|can't wait behind|can't build the place"
AT = r"{}\[.*logged in with entity id \d+ at \(\S*?\]?(-?[\d.]+), (-?[\d.]+), (-?[\d.]+)\)"


def then(what: str, game: two.Game, pattern: str, action: Callable[[], object], seconds: float) -> None:
    """Something that has to happen because of this, not the time before."""
    before = game.count(pattern)
    action()
    two.wait(what, lambda: game.count(pattern) > before, seconds)


def say(game: two.Game, text: str) -> None:
    game.key("t")
    game.tool("type", "--delay", "60", text)
    game.key("Return")


def leave(game: two.Game) -> None:
    game.key("Escape")
    game.click(640, 408, 1)  # Save and Quit


def capture(game: two.Game) -> None:
    game.key("Escape")
    then("the place is saved", game, "Captured a place", lambda: game.click(108, 644, 1), 60)


def first_world(game: two.Game) -> None:
    game.press("Singleplayer", 8)
    two.choose_creative(game)
    then("a new world", game, IN.format("Ann"), lambda: game.click(440, 692), 180)
    time.sleep(20)
    capture(game)
    # Somewhere else afterwards, so that it shows who decides where she appears
    game.key("Escape")
    say(game, "/tp @s ~200 ~40 ~")
    time.sleep(5)


def enter(game: two.Game, name: str, shot: str) -> None:
    """Press Play here, with a picture of all that can be seen until the world is there."""
    x, y = re.findall(r"Lobby button: Play here (-?\d+) (-?\d+)", game.text())[-1]
    done, joined = game.count("Lobby: entered the world"), game.count(IN.format(name))
    game.tool("mousemove", int(x) * 2, int(y) * 2, "sleep", "0.2", "mousedown", 1, "sleep", "0.1", "mouseup", 1)
    start = time.monotonic()
    for number in range(60):
        game.shot(f"{shot}-enter-{number:02}-{time.monotonic() - start:04.1f}")
        if game.count("Lobby: entered the world") > done:
            break
        time.sleep(0.05)
    game.shot(f"{shot}-in-world")
    two.wait(f"{name} is in the world of the place", lambda: game.count("Lobby: entered the world") > done and game.count(IN.format(name)) > joined, 30)
    time.sleep(3)
    game.shot(f"{shot}-in-world-later")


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
    two.wait("the village's mini world waits already", lambda: game.count(WARM), 240)
    print("The title screen was", "there before it" if game.count("Lobby button: Singleplayer") else "not there yet")
    lobby.started(game)
    two.wait("the village", lambda: game.count(READY), 60)
    time.sleep(3)
    enter(game, "Ann", "0-village")
    for command in ("/tp @s ~6 ~ ~9", "/setblock ~2 ~3 ~ diamond_block"):
        say(game, command)
    then("its mini world waits again", game, WARM, lambda: leave(game), 90)
    game.shot("0-village-title")
    time.sleep(2)
    enter(game, "Ann", "0-village-again")
    before, after = [tuple(map(float, found)) for found in re.findall(AT.format("Ann"), game.text())[-2:]]
    print("In the mini world, Ann was at", before, "and came back at", after)
    assert abs(after[0] - before[0] - 6) < 1 and abs(after[2] - before[2] - 9) < 1, "she is not where she quit"
    then("what she built is still there", game, "Test passed", lambda: say(game, "/execute if block ~2 ~3 ~ diamond_block"), 10)
    then("the mini world is saved again", game, WARM, lambda: leave(game), 90)
    first_world(game)
    then("the world of the captured place waits", game, WARM, lambda: leave(game), 90)
    time.sleep(5)
    game.shot("1-title-with-world")

    # The list of worlds has to find it unlocked, and it is loaded again afterwards
    then("the world is closed", game, "the world behind the title screen is closed", lambda: game.press("Singleplayer", 5), 5)
    game.shot("2-list-of-worlds")
    then("it waits again", game, WARM, lambda: game.key("Escape"), 90)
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
    enter(game, "Ann", "5")
    first, second = [tuple(map(float, found)) for found in re.findall(AT.format("Ann"), game.text())[-2:]]
    print("Ann was at", first, "and came back at", second)
    assert abs(first[0] - second[0]) < 3 and abs(first[2] - second[2]) < 3, "she is somewhere else"
    if not essential:
        two.wait("Bob is there too", lambda: game.count(IN.format("Bob")) == 1, 90)
        theirs = tuple(map(float, re.findall(AT.format("Bob"), game.text())[-1]))
        print("Bob is at", theirs)
        # Or at the same spot, if there is a tree
        assert ((second[0] - theirs[0]) ** 2 + (second[2] - theirs[2]) ** 2) ** 0.5 < 2 and abs(second[1] - theirs[1]) < 2, "Bob is not next to her"
        time.sleep(12)
        game.shot("7-with-bob")
        guest.shot("7-bob-sees")
        bob.client.do("leave")
        capture(guest)  # on a server, for him
        time.sleep(1)
        guest.click(640, 408, 5)  # to the list of servers
        then("a mini world of it waits", guest, WARM, lambda: guest.key("Escape"), 90)
        two.wait("Bob sees that place", lambda: guest.count(READY) >= 2, 60)
        time.sleep(4)
        guest.shot("8-bobs-title")
        enter(guest, "Bob", "8-bob")
        assert not guest.count(PROBLEMS), "see Bob's log"
    then("it waits once more", game, WARM, lambda: leave(game), 90)
    game.shot("9-title-again")
    print("\n".join(re.findall(r".*(?:Lobby: (?:the world|enter|opening|the place|could)|[Mm]ixin.*piclient|Exception).*", game.text())[:60]))
    assert not game.count(PROBLEMS), "see the log"


if __name__ == "__main__":
    raise SystemExit(two.run(play))
