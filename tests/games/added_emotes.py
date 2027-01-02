#!/usr/bin/env python3
"""Adds an emote with a sound in a real game, through its menu and the system's file window. A second game has to see and hear it.

Usage: added_emotes.py MINECRAFT_VERSION SCREENSHOT_FOLDER [MOD...]
It bends elbows and knees. Ann has the mods from Modrinth too, for example sodium 3dskinlayers.
Needs the same things as lobby.py, and zenity. Not part of the unit tests.
"""

from __future__ import annotations

import array
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402
from lobby import open_game, started  # noqa: E402
from pi_mc_launcher.content import emotes  # noqa: E402
from play_here import say  # noqa: E402

two.OPTIONS = two.OPTIONS.replace("soundCategory_master:0.0", "soundCategory_music:0.0")  # this one listens
PITCH = 880
MINE = (416, 264)  # the first one under Added
CROSS = (518, 264)


BENT = {
    '"right_arm": [0, 165]': '"right_arm": [0, 90, -90], "right_elbow": 110, "right_fingers": [90, 0, 0, 90, 90, 18], "left_arm": [20, 5, 65], "left_elbow": 90',
    '"right_arm": [0, 120]': '"right_arm": [0, 90, -90], "right_elbow": 50',
    '"head": [0, 20]': '"head": [0, 20], "right_leg": 45, "right_knee": 90, "left_leg": 45, "left_knee": 90',
}
REPLACED = r"Replaced (a|1) slot"  # older and newer versions
GEAR = ("armor.chest with diamond_chestplate", "armor.legs with golden_leggings", "armor.feet with iron_boots", "weapon.mainhand with diamond_sword")


def dress(game: two.Game, what: str) -> None:
    for attempt in range(4):
        before = game.count(REPLACED)
        say(game, f"/item replace entity @s {what}")
        time.sleep(2)
        if game.count(REPLACED) > before:
            return
        print("The chat was not open for", what)
        game.shot(f"6-no-chat-{attempt}")
        game.key("Escape")  # closes what the letters opened instead
    raise AssertionError(f"no {what}")


def button(game: two.Game, label: str, pause: float = 1.5) -> None:
    x, y = re.findall(rf"Add emote button: {re.escape(label)} (\d+) (\d+)", game.text())[-1]
    game.click(int(x) * 2, int(y) * 2, pause)


def tone() -> float:
    """How much of what the speakers get now is our sound, from 0 to 1."""
    record = ["timeout", "2", "parec", "--device=speakers.monitor", "--format=s16le", "--rate=48000", "--channels=1"]
    samples = array.array("h", subprocess.run(record, capture_output=True, check=False).stdout[: 2 * 48000 * 2])
    energy = sum(s * s for s in samples)
    if len(samples) < 24000 or energy / len(samples) < 100:
        return 0
    best = 0.0
    for at in range(0, len(samples) - 4800, 4800):
        part = samples[at : at + 4800]
        a = sum(s * math.cos(2 * math.pi * PITCH * i / 48000) for i, s in enumerate(part))
        b = sum(s * math.sin(2 * math.pi * PITCH * i / 48000) for i, s in enumerate(part))
        best = max(best, 2 * (a * a + b * b) / len(part) / max(1, sum(s * s for s in part)))
    return best


def ask(game: two.Game, *words: str) -> str:
    answer = subprocess.run(["xdotool", *words], env={**os.environ, "DISPLAY": game.display}, capture_output=True, text=True, check=False)
    return answer.stdout.split("\n")[0]


def has_keyboard(game: two.Game) -> str:
    return ask(game, "getwindowfocus")


def choose_file(game: two.Game, path: Path, minecraft: str) -> None:
    def window() -> str:
        return ask(game, "search", "--onlyvisible", "--class", "zenity")

    found = two.wait("the system's file window opens", window, 20)
    time.sleep(2)
    game.tool("windowfocus", found, "sleep", "0.5", "type", "--delay", "60", str(path))
    time.sleep(1)
    game.tool("key", "--delay", "200", "shift+End", "Delete")  # what it filled in by itself
    time.sleep(1)
    game.shot("2-file-window")
    game.key("Return")
    # A desktop gives the keyboard back to the game. There is none here, and without it Minecraft ignores its own keys
    game.tool("windowfocus", minecraft)
    time.sleep(1)
    assert has_keyboard(game) == minecraft, "the game did not get the keyboard back"


def play(mc: str) -> None:
    sound = two.ROOT / "my sound.wav"
    subprocess.run(["sox", "-n", "-r", "44100", "-c", "2", str(sound), "synth", "182", "sine", str(PITCH), "gain", "-3"], check=True)
    os.environ["BROWSER"] = "true"  # or the folder of the example covers the game
    two.serve_friends()
    time.sleep(2)
    ann, bob = two.Launcher("Ann"), two.Launcher("Bob")
    two.wait("two players online", lambda: ann.state and bob.state, 20)
    two.befriend(ann, bob)
    prepared = two.install(mc)
    first = open_game("Ann", 91, mc, prepared, sys.argv[3:])
    started(first)
    second = open_game("Bob", 92, mc, prepared, [])
    started(second)
    ann.client.do("invite", id=two.player_id("Bob"))
    two.wait("an invitation", lambda: bob.state["invites"], 10)
    bob.client.do("enter", id=two.player_id("Ann"))
    two.wait("a party", lambda: len(ann.state["party"]) == 2, 10)

    # The launcher's emote window adds and deletes while the game runs
    game = two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version=mc))
    robot = emotes.add(game, (two.HERE.parents[1] / "docs/examples/robot.piemote").read_text(), None)
    first.key("b")
    two.wait("the one from the launcher is there", lambda: first.count("Emotes: the launcher added 1 and deleted 0"), 10)
    first.click(874, 546)
    first.key("Escape")
    first.shot("0-from-the-launcher")
    first.key("Escape")
    robot.unlink()
    first.key("b")
    two.wait("and gone again", lambda: first.count("Emotes: the launcher added 0 and deleted 1"), 10)
    first.shot("1-emotes")
    first.click(874, 546)
    two.wait("the menu to add one", lambda: first.count("Add emote button: Add "), 10)
    first.shot("1-add")
    button(first, "Example")
    two.wait("the example is there", lambda: first.count("Add emote: my-emote.piemote is My Emote"), 10)
    file = next(two.ROOT.glob("instances/ann/**/my-emotes/my-emote.piemote"))
    good = file.read_text()
    file.write_text(good.replace('"loop": true,', '"loop": true'))
    two.wait("it says where a comma is missing", lambda: first.count(r"Add emote: my-emote.piemote A comma, quote or bracket is wrong near line \d"), 10)
    time.sleep(1)
    first.shot("2-wrong")
    for straight, bent in BENT.items():
        assert straight in good, f"the example has no {straight} any more"
        good = good.replace(straight, bent)
    good = good.replace('"left_arm": [0, 20], ', "")
    file.write_text(good.replace('"format": 1,', '"format": 1, "sound_start": 2,').replace("My Emote", "Ann's Wave"))
    two.wait("it follows the file", lambda: first.count("Add emote: my-emote.piemote is Ann's Wave"), 10)
    minecraft = has_keyboard(first)
    button(first, "Choose a sound")
    choose_file(first, sound, minecraft)
    two.wait("the sound is read", lambda: first.count(r"Add emote: sound my sound.wav 3:00 min"), 60)
    time.sleep(1)
    for number in range(3):
        first.shot(f"3-preview-{number}")
    assert all(first.count(f"drew a bent {part}") for part in ("arm", "leg", "finger")), "elbows, knees or fingers stay straight"
    heard = tone()
    print("preview:", heard)
    assert heard > 0.5, "the preview can't be heard"
    button(first, "Add")
    added = two.wait("it is added", lambda: re.findall(r"Emotes: added (my_[a-p]{20}) with 180 s", first.text()), 10)[0]
    first.shot("4-added")
    time.sleep(6)
    silence = tone()
    print("before:", silence)
    assert silence < 0.1, "it plays although nobody does it"

    first.click(*MINE, 0)
    two.wait("Bob's game gets it", lambda: second.count(f"Emotes: got {added} with 9000 pieces"), 20)
    two.wait("Bob sees and hears it", lambda: second.count(f"Emote sound: {added}"), 10)
    assert first.count(f"Emote sound: {added}"), "Ann doesn't hear it"
    two.wait("all three minutes arrive", lambda: second.count(f"Emotes: all of {added} is here"), 60)
    time.sleep(1)
    for number in range(3):
        second.shot(f"5-bob-sees-{number}")
    first.shot("5-ann")
    heard = tone()
    print("lobby:", heard)
    assert heard > 0.5, "the sound can't be heard"

    second.process.terminate()
    first.press("Singleplayer", 8)
    two.choose_creative(first)
    first.click(440, 692)
    two.wait("Ann's world created", lambda: "Ann joined the game" in first.text(), 180)
    time.sleep(12)
    time.sleep(8)
    first.shot("6-before")
    for what in GEAR:
        dress(first, what)
    time.sleep(5)  # until the chat is gone
    silence = tone()
    print("in the world, before:", silence)
    first.key("b")
    first.click(*MINE, 3)
    for number in range(3):
        first.shot(f"6-in-world-{number}")
    assert first.count("drew a bent arm with something in its hand"), "the sword stays where a straight arm would hold it"
    heard = tone()
    print("in the world:", heard)
    assert silence < 0.1 < 0.5 < heard, "it is wrong in a world"
    first.key("b")
    first.click(*CROSS)
    first.shot("7-delete")
    first.click(*CROSS)
    first.shot("7-deleted")
    assert not list(two.ROOT.glob("instances/ann/**/pi-client-emotes/*.emote")), "it is still there"


if __name__ == "__main__":
    raise SystemExit(two.run(play))
