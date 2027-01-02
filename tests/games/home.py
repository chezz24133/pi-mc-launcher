#!/usr/bin/env python3
"""Two real games in one home network, without the friends server and with Minecraft's login servers down. Not part of the unit tests.

Usage: home.py MINECRAFT_VERSION SCREENSHOT_FOLDER
Needs the same things as two_players.py.
"""

from __future__ import annotations

import re
import time
import uuid

import two_players as two
from lobby import started
from pi_mc_launcher.content import emotes
from play_here import say
from pi_mc_launcher.core.accounts import offline_uuid

two.ONLINE = False
two.FEATURES["HOME"] = True
OTHER_ID = str(uuid.uuid4())  # a real account's id. Without the login servers, the host makes another one from the name
SECONDS = 120


def joined(host: two.Game, number: int) -> bool:
    return host.count(r"Server thread/INFO\]: .*Bob joined the game") == number


def play(mc: str) -> None:
    prepared = two.install(mc)
    samples = two.ROOT / "samples"
    samples.write_bytes(bytes(emotes.RATE * 2 * SECONDS))
    text = (two.HERE.parents[1] / "docs/examples/robot.piemote").read_text()
    folder = two.PATHS.game_dir(two.Profile(id="bob", name="Bob", mc_version=mc))
    added = emotes.add(folder, text, emotes.Sound(samples, packed=False)).stem
    two.CONFIG["emotes"] = [added, "clap"]

    host = two.Game("Ann", 91, mc, prepared)
    two.open_world(host, lambda: True)
    assert host.count("this world is open on port"), "she could not host"
    guest = two.Game("Bob", 92, mc, prepared, uuid=OTHER_ID)
    started(guest)
    two.wait("the games found each other", lambda: guest.count("Home network: found the game of Ann") and host.count("found the game of Bob"), 10)
    guest.press("Multiplayer", 5)
    guest.shot("5-multiplayer")
    guest.double_click(640, 110)
    time.sleep(3)
    if "Connecting to" not in guest.text():  # with few frames a second, those were two single clicks
        guest.click(432, 636)  # Join Server
    two.wait("Bob joins without any server of ours or Mojang's", lambda: joined(host, 1), 90)
    print(re.findall(r".*(?:Authentication servers|UUID of player Bob).*", host.text()))
    assert host.count("Authentication servers are down"), "the login servers were there after all"
    time.sleep(20)
    host.shot("6-hosting")

    bob, ann = f"Emote of {offline_uuid('Bob')}: ", f"Emote of {offline_uuid('Ann')}: "
    host.key("Escape")
    host.key("b")
    host.key("1")  # she doesn't have the added one, so this is the clap
    two.wait("Bob sees Ann clap", lambda: guest.count(ann + "clap"), 10)
    host.tool("keydown", "s", "sleep", "0.5", "keyup", "s")
    two.wait("and stop", lambda: guest.count(ann + "stop"), 10)
    say(host, "/tp Bob ~ ~1 ~4 180 0")
    say(host, "/tp @s ~ ~ ~ 0 15")
    time.sleep(3)
    guest.key("b")
    guest.shot("7-emotes")
    guest.key("1")
    two.wait("Ann's game gets the emote that Bob added", lambda: host.count(f"Emotes: got {added} with {SECONDS * 50} pieces"), 20)
    two.wait("and all of its sound", lambda: host.count(f"Emotes: all of {added} is here"), 60)
    two.wait("Ann sees it", lambda: host.count(bob + added), 10)
    for number in range(2):
        host.shot(f"8-ann-sees-{number}")
    host.tool("keydown", "Tab")
    time.sleep(1.5)
    host.shot("9-tab")
    host.tool("keyup", "Tab")
    guest.key("x")
    two.wait("Ann sees Bob as a ragdoll", lambda: host.count(bob + "ragdoll"), 10)
    time.sleep(3)
    host.shot("a-ragdoll")
    guest.key("space")
    two.wait("and how he gets up", lambda: host.text().rfind(bob + "stop") > host.text().rfind(bob + "ragdoll"), 10)

    host.key("Escape")
    host.click(236, 692)
    host.shot("b-hosting-with-guest")
    host.click(486, 264, 3)
    two.wait("hosting stopped, Bob is out", lambda: host.count(r"Server thread/INFO\]: .*Bob left the game"), 20)
    time.sleep(3)
    guest.click(640, 416, 4)  # Back
    guest.shot("c-gone")
    guest.process.terminate()
    time.sleep(2)
    host.shot("d-alone")


if __name__ == "__main__":
    raise SystemExit(two.run(play))
