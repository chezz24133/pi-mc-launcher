#!/usr/bin/env python3
"""Two players in a party: marks in the world, what guests may do, a shared picture and place, a group photo, and the end of hosting.

Usage: sharing.py MINECRAFT_VERSION SCREENSHOT_FOLDER
Needs the same things as two_players.py. Not part of the unit tests.
"""

from __future__ import annotations

import re
import shutil
import socket
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402

ROLE, VISITOR, OPERATOR = (742, 312), (678, 312), (886, 312)
LAST_LINE = (600, 482)  # of the chat


def say(game: two.Game, text: str) -> None:
    game.tool("key", "t")
    time.sleep(1)
    game.tool("type", "--delay", "40", text)
    game.key("Return")


def then(what: str, game: two.Game, pattern: str, do, seconds: float = 15) -> None:
    """Something that is not there before, and is after it."""
    before = game.count(pattern)
    do()
    two.wait(what, lambda: game.count(pattern) > before, seconds)


def block(host: two.Game, state: str) -> bool:
    """Whether the block below Bob is still this one."""
    before = host.count(r"\[Ann\] it (?:is|is not) there")
    say(host, f"/execute at @e[tag=spot] if block ~ ~ ~ {state} run say it is there")
    say(host, f"/execute at @e[tag=spot] unless block ~ ~ ~ {state} run say it is not there")
    two.wait("the server looks at the block", lambda: host.count(r"\[Ann\] it (?:is|is not) there") > before, 10)
    return re.findall(r"\[Ann\] it (is|is not) there", host.text())[-1] == "is"


def worlds(host: two.Game) -> None:
    host.key("Escape")
    host.click(236, 692)
    host.click(870, 212)


def role(host: two.Game, which: tuple) -> None:
    worlds(host)
    host.click(*ROLE)
    host.shot("role")
    host.click(*which)
    host.key("Escape")
    time.sleep(1)


def marks(host: two.Game, guest: two.Game) -> None:
    say(host, "/tp @s ~ ~ ~ 0 50")  # not into the sky
    then("Bob sees Ann's mark", guest, r"Ping of Ann: look", lambda: host.tool("key", "z"))
    time.sleep(0.5)
    guest.shot("1-mark")
    then("twice is danger", guest, r"Ping of Ann: danger", lambda: host.tool("key", "--delay", "30", "z", "z"))
    guest.shot("1-danger")
    host.shot("1-own")


def roles(host: two.Game, guest: two.Game) -> None:
    note = "note_block[note=0]"
    say(host, "/fill ~-4 200 ~-4 ~4 200 ~4 stone")
    say(host, '/summon marker ~ 200 ~ {Tags:["spot"]}')  # animals push Ann around
    say(host, f"/execute at @e[tag=spot] run setblock ~ ~ ~ {note}")
    say(host, "/execute at @e[tag=spot] run tp Bob ~ ~1 ~ 0 90")
    time.sleep(4)
    role(host, VISITOR)
    guest.shot("2-visitor")
    guest.tool("click", 3)
    time.sleep(2)
    assert block(host, note), "a visitor can use blocks"
    guest.tool("click", 1)
    time.sleep(2)
    assert block(host, note), "a visitor can break blocks"
    guest.shot("2-still-there")
    say(guest, "/say visitors can talk loud")
    role(host, OPERATOR)
    then("an operator can use commands", host, r"\[Bob\] operators can", lambda: say(guest, "/say operators can"))
    assert not host.count(r"\[Bob\] visitors can"), "a visitor can use commands"
    guest.tool("click", 1)
    time.sleep(2)
    assert not block(host, note), "others can't break blocks any more"


def picture(host: two.Game, guest: two.Game) -> None:
    then("Ann hears of Bob's picture", host, "Friends: Bob shared a picture", lambda: guest.key("u"), 20)
    host.shot("3-told")
    host.key("Escape")
    host.click(236, 692)
    host.click(562, 212)
    host.shot("3-chat")
    then("she opens it", host, r"Friends: a picture of 1280x720 by Bob", lambda: host.click(*LAST_LINE), 15)
    time.sleep(2)
    host.shot("3-picture")
    host.click(558, 690)  # Save
    folder = two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version="")) / "screenshots"
    two.wait("and saves it", lambda: list(folder.glob("from-Bob-*.png")), 10)
    host.key("Escape")
    host.click(866, 516, 1)  # Show a picture
    two.wait("hers arrives too", lambda: guest.count("Friends: Ann shared a picture"), 20)
    time.sleep(1)
    host.shot("3-shown")


def port_open(port: int) -> bool:
    with socket.socket() as line:
        line.settimeout(2)
        return line.connect_ex(("127.0.0.1", port)) == 0


def stops(host: two.Game, guest: two.Game) -> None:
    port = int(re.findall(r"this world is open on port (\d+)", host.text())[-1])
    assert port_open(port)
    worlds(host)
    then("the world is closed again", host, "closed again, published: false", lambda: host.click(486, 264, 3))
    two.wait("its port too", lambda: not port_open(port), 5)
    two.wait("Bob is out", lambda: host.count(r"Server thread/INFO\]: .*Bob left the game"), 20)
    then("it can be opened once more", host, "this world is open on port", lambda: host.click(486, 264, 3))
    port = int(re.findall(r"this world is open on port (\d+)", host.text())[-1])
    two.wait("with a new port", lambda: port_open(port), 5)
    host.click(486, 264, 3)
    two.wait("and closed", lambda: not port_open(port), 5)
    host.key("Escape")
    time.sleep(1)
    guest.shot("4-out")


def place_and_photo(host: two.Game, guest: two.Game) -> None:
    host.key("Escape")
    host.click(108, 644, 1)  # Capture for title
    host.shot("5-captured")
    places = two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version="")) / "config/pi-client-places"
    two.wait("Ann captured a place", lambda: list(places.glob("*.place")), 60)
    then("she leaves the world", host, "The player is in the main menu", lambda: host.click(640, 408, 3), 60)
    time.sleep(8)
    host.press("Place", 3)
    host.shot("5-places")
    then("Bob hears of her place", guest, "Friends: Ann shared a place", lambda: host.click(394, 122), 20)
    guest.click(640, 416, 4)  # Back
    x, y = re.findall(r"Lobby button: Friends (?:\d+ )?(\d+) (\d+)\n", guest.text())[-1]  # "Friends 1" if something is unread
    guest.click(int(x) * 2, int(y) * 2, 3)
    guest.click(562, 212)
    guest.shot("5-chat")
    then("he gets it", guest, r"Friends: saved a place of \d+ blocks", lambda: guest.click(*LAST_LINE), 30)
    theirs = two.PATHS.game_dir(two.Profile(id="bob", name="Bob", mc_version="")) / "config/pi-client-places"
    (file,) = theirs.glob("*.place")
    assert file.name.endswith(" by Ann.place"), file.name
    guest.key("Escape")
    time.sleep(8)
    guest.shot("5-his-title")
    host.key("Escape")
    time.sleep(3)
    host.press("Photo", 3)
    host.shot("6-photo")
    host.key("1")
    host.tool("mousemove", 640, 200, "mousedown", 1, "sleep", "0.2", "mousemove", 700, 200, "sleep", "0.2", "mousemove", 740, 200, "sleep", "0.2", "mouseup", 1)
    host.tool("click", 4, "click", 4)
    time.sleep(1)
    host.click(464, 686)  # In 3 s
    folder = two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version="")) / "screenshots"
    (photo,) = two.wait("the group photo", lambda: list(folder.glob("party-*.png")), 20)
    time.sleep(1)
    shutil.copyfile(photo, two.SHOTS / "6-the-photo.png")
    host.shot("6-after")
    host.key("Escape")
    time.sleep(2)
    host.press("Face", 3)
    host.shot("7-face")


def play(mc: str) -> None:
    two.KEYS.clear()
    two.serve_friends()
    time.sleep(2)
    ann, bob = two.Launcher("Ann"), two.Launcher("Bob")
    two.wait("two players online", lambda: ann.state and bob.state, 20)
    two.befriend(ann, bob)
    ann.client.do("invite", id=two.player_id("Bob"))
    two.wait("Ann invites Bob", lambda: bob.state["invites"], 10)
    bob.client.do("enter", id=two.player_id("Ann"))
    two.wait("they are a party", lambda: len(ann.state["party"]) == 2, 10)
    prepared = two.install(mc)
    host = two.Game("Ann", 91, mc, prepared)
    two.open_world(host, lambda: bob.state["friends"][0]["status"] == "game")
    two.wait("Bob sees the world", bob.worlds, 20)
    guest = two.Game("Bob", 92, mc, prepared, join=two.player_id("Ann"))
    two.wait("Bob joins", lambda: host.count(r"Server thread/INFO\]: .*Bob joined the game"), 240)
    time.sleep(20)
    host.key("Escape")
    marks(host, guest)
    roles(host, guest)
    picture(host, guest)
    stops(host, guest)
    place_and_photo(host, guest)


if __name__ == "__main__":
    raise SystemExit(two.run(play))
