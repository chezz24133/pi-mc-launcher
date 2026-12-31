#!/usr/bin/env python3
"""The title screen in real games: grab, throw, party, emotes, party voice, faces, and buttons of other mods.

Usage: lobby.py MINECRAFT_VERSION SCREENSHOT_FOLDER
Needs the same things as call_of_two.py. Not part of the unit tests.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402
from emotes_with_mods import add_mods  # noqa: E402

two.OPTIONS = two.OPTIONS.replace("maxFps:20", "maxFps:60")
CHEST = (640, 370)


def open_game(name: str, screen: int, mc: str, prepared: object, mods: list, more: list = []) -> two.Game:
    folder = two.PATHS.game_dir(two.Profile(id=name.lower(), name=name, mc_version=mc)) / "mods"
    folder.mkdir(parents=True, exist_ok=True)
    add_mods(mods, mc, folder, set())
    return two.Game(name, screen, mc, prepared, more=more)


def started(game: two.Game) -> None:
    two.wait(f"{game.name}'s game started", lambda: game.count(two.LOADED), 240)
    two.wait("the lobby has its buttons", lambda: game.count("Lobby button: Multiplayer"), 60)
    time.sleep(10)


def grab(game: two.Game) -> None:
    game.tool("mousemove", *CHEST, "sleep", "0.4", "mousedown", 1, "sleep", "0.2", "mousemove", 700, 260, "sleep", "0.2", "mousemove", 800, 200)
    time.sleep(0.4)
    game.shot("2-held")
    for x, y in ((620, 180), (860, 260), (560, 200), (820, 180)):
        game.tool("mousemove", x, y, "sleep", "0.15")
    game.shot("2-shaken")
    game.tool("mousemove", 640, 260, "sleep", "0.1", "mousemove", 860, 220, "mouseup", 1)
    for number in range(3):
        game.shot(f"2-thrown-{number}")
    two.wait("thrown", lambda: game.count(f"Lobby: threw {game.name}"), 5)
    time.sleep(5)
    game.shot("2-back-home")
    game.click(*CHEST, 0)
    two.wait("a click makes a jump", lambda: game.count(f"Lobby: poked {game.name}"), 5)


def play(mc: str) -> None:
    two.serve_friends()
    time.sleep(2)
    ann, bob, cat = two.Launcher("Ann"), two.Launcher("Bob"), two.Launcher("Cat")
    two.wait("three players online", lambda: ann.state and bob.state and cat.state, 20)
    two.befriend(ann, bob)
    ann.client.do("add", name="Cat")
    two.wait("friend request", lambda: cat.state["requests"], 10)
    cat.client.do("accept", id=two.player_id("Ann"))
    two.wait("friends", lambda: len(ann.state["friends"]) == 2, 10)
    prepared = two.install(mc)
    first = open_game("Ann", 91, mc, prepared, ["modmenu"])
    started(first)
    first.shot("1-alone")
    assert first.count("Lobby mod button: Mods"), "the button of Mod Menu is not in the column"
    grab(first)
    first.press("Mods", 3)
    first.shot("3-mod-menu")
    first.key("Escape")

    second = open_game("Bob", 92, mc, prepared, [])
    started(second)
    for friend in (bob, cat):
        ann.client.do("invite", id=two.player_id(friend.name))
        two.wait("an invitation", lambda: friend.state["invites"], 10)
        friend.client.do("enter", id=two.player_id("Ann"))
    two.wait("a party of three", lambda: len(ann.state["party"]) == 3, 10)
    time.sleep(0.7)
    first.shot("4-walks-in")
    time.sleep(5)
    first.shot("4-party")
    first.key("2")
    dances = f"Emote of {two.offline_uuid('Ann')}: "
    two.wait("Bob sees Ann's emote in his lobby", lambda: second.count(dances + "pixel_bounce"), 10)
    second.key("5")
    two.wait("Ann sees Bob's", lambda: first.count(f"Emote of {two.offline_uuid('Bob')}: clap"), 10)
    first.shot("5-emotes")
    second.shot("5-emotes-of-both")
    first.key("b")
    first.shot("5-more-emotes")
    first.key("Escape")

    first.press("Party voice")
    two.wait("Ann waits in the party voice", lambda: first.count(r"Call: \[Ann//true\]"), 10)
    second.press("Party voice")
    two.wait("both are in it", lambda: first.count(r"Call: \[\S+, \S+\]") and second.count(r"Call: \[\S+, \S+\]"), 10)
    two.wait("Bob hears Ann", lambda: second.count(f"Sound of {two.player_id('Ann')}: [1-9]\\d\\d") > 0, 20)
    for number in range(4):
        second.shot(f"6-faces-{number}")
    first.shot("6-faces-of-ann")
    first.press("Friends", 3)
    first.click(716, 212)
    first.shot("6-party-tab")
    first.key("Escape")

    first.press("Face", 3)
    first.shot("7-editor")
    first.click(430, 376, 1)  # an eye on the chin
    first.shot("7-painted")
    first.key("Escape")
    two.wait("Bob's launcher knows Ann's face", lambda: any(p["id"] == two.player_id("Ann") and p.get("face") for p in bob.state["party"]), 10)
    first.press("Pi Client", 3)
    first.shot("8-menu")
    first.key("Escape")

    first.press("Singleplayer", 8)
    two.choose_creative(first)
    first.click(440, 692)
    two.wait("Ann's world created", lambda: "Ann joined the game" in first.text(), 180)
    time.sleep(12)
    first.key("F5")
    first.key("F5")
    for number in range(3):
        first.shot(f"9-talks-in-world-{number}")
    second.shot("9-still-together")
    second.press("Party voice")  # it says "Leave voice" now, in the same place
    two.wait("Bob left the voice chat", lambda: second.count("Call: over"), 10)
    two.wait("Ann stays in it", lambda: first.text().rstrip().count("Call: [Ann//true]") >= 2, 10)
    second.process.terminate()

    third = open_game("Cat", 93, mc, prepared, ["essential", "modmenu"])
    started(third)
    time.sleep(15)
    third.shot("a-with-essential")
    assert third.count("Lobby: hidden <essential_") >= 2, "there are two of Cat"
    third.press("<essential_settings>", 5)
    third.shot("b-essential-settings")
    for game in (first, third):
        assert not game.count("Lobby: can't draw"), f"{game.name}'s lobby is broken"
        print(game.name, "\n".join(re.findall(r".*(?:Mixin|mixin).*piclient.*", game.text())[:10]))


if __name__ == "__main__":
    raise SystemExit(two.run(play))
