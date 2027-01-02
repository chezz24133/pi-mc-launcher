#!/usr/bin/env python3
"""Two real games in a call: voice, webcam, shared game, camera and screens in the world. Not part of the unit tests.

Usage: call_of_two.py MINECRAFT_VERSION SCREENSHOT_FOLDER [MOD...]
Needs the same things as two_players.py, and a microphone that is not silent.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402
from emotes_with_mods import add_mods  # noqa: E402

CALL_BUTTON, ANSWER, HANG_UP, MICROPHONE = (912, 174), (844, 174), (884, 134), (640, 454)
WEBCAM, GAME, WORLD, VIDEO = (514, 410), (636, 410), (758, 410), (880, 410)
ADDRESS, PLAY, PUT_SCREEN = (586, 498), (894, 498), (638, 542)
two.OPTIONS = two.OPTIONS.replace("maxFps:20", "maxFps:60")  # or the pictures could not be smooth


def pactl(*args: str) -> str:
    return subprocess.run(["pactl", *args], capture_output=True, text=True, check=True).stdout


def streams_on(speakers: str) -> int:
    """How many programs play there."""
    number = next(line.split()[0] for line in pactl("list", "short", "sinks").splitlines() if line.split()[1] == speakers)
    return sum(line.split()[1] == number for line in pactl("list", "short", "sink-inputs").splitlines())


def move_the_sound(game: two.Game) -> None:
    """Headphones connect, and are gone again. The voices in both games and the video have to follow each time."""
    five_seconds = "Video: 5 seconds of sound"
    headphones = pactl("load-module", "module-null-sink", "sink_name=headphones").strip()
    pactl("set-default-sink", "headphones")
    two.wait("all sound is on the headphones", lambda: streams_on("headphones") >= 3 and streams_on("speakers") == 0, 15)
    before = game.count(five_seconds)
    two.wait("the video plays on there", lambda: game.count(five_seconds) > before + 1, 20)
    pactl("unload-module", headphones)
    two.wait("all sound is on the speakers again", lambda: streams_on("speakers") >= 3, 15)
    before = game.count(five_seconds)
    two.wait("the video plays on there too", lambda: game.count(five_seconds) > before + 1, 20)


def enter_world(game: two.Game) -> None:
    two.wait(f"{game.name}'s game started", lambda: game.count(two.LOADED), 180)
    time.sleep(8)
    game.press("Singleplayer", 8)
    two.choose_creative(game)
    game.click(440, 692)
    two.wait(f"{game.name}'s world created", lambda: f"{game.name} joined the game" in game.text(), 180)


def play(mc: str, mods: list) -> None:
    processes = two.processes
    processes.append(subprocess.Popen([sys.executable, two.HERE.parent / "helpers/fake_mojang.py", str(two.MOJANG)], stdout=subprocess.DEVNULL))
    session = f"http://127.0.0.1:{two.MOJANG}{two.fake_mojang.SESSION}hasJoined"
    server = [two.HERE.parents[1] / "server/friends_server.py", "--port", two.SERVER, "--data", two.ROOT / "friends", "--session-url", session]
    processes.append(subprocess.Popen([sys.executable, *map(str, server)]))
    two.serve_video()
    time.sleep(2)
    launchers = [two.Launcher("Ann"), two.Launcher("Bob")]
    two.wait("two players online", lambda: all(x.state for x in launchers), 20)
    launchers[0].client.do("add", name="Bob")
    two.wait("friend request", lambda: launchers[1].state["requests"], 10)
    launchers[1].client.do("accept", id=two.player_id("Ann"))
    two.wait("friends", lambda: launchers[0].state["friends"], 10)

    prepared = two.install_and_prepare(two.PATHS, two.install_loader_version(two.PATHS, "fabric", mc, ""))
    games = []
    for name, screen in (("Ann", 91), ("Bob", 92)):
        config = two.PATHS.game_dir(two.Profile(id=name.lower(), name=name, mc_version=mc)) / "config"
        config.mkdir(parents=True, exist_ok=True)
        (config.parent / "mods").mkdir(exist_ok=True)
        add_mods(mods, mc, config.parent / "mods", set())
        (config / "pi-client.json").write_text(json.dumps({"menuSeen": True}))
        games.append(two.Game(name, screen, mc, prepared))
        enter_world(games[-1])
    ann, bob = games
    ann_id, bob_id = two.player_id("Ann"), two.player_id("Bob")
    time.sleep(10)

    ann.key("n")
    ann.shot("1-before")
    ann.click(*CALL_BUTTON)
    ann.shot("2-ringing")
    bob.shot("3-is-calling")
    bob.key("n")
    bob.shot("4-answer")
    bob.click(*ANSWER)
    two.wait("both are in the call", lambda: ann.count(r"Call: \[\S+, \S+\]") and bob.count(r"Call: \[\S+, \S+\]"), 10)
    two.wait("the call is encrypted", lambda: ann.count("Call is: Encrypted\n") and bob.count("Call is: Encrypted\n"), 10)
    two.wait("Bob hears Ann", lambda: bob.count(f"Sound of {ann_id}: [1-9]\\d\\d") > 1, 20)
    two.wait("Ann hears Bob", lambda: ann.count(f"Sound of {bob_id}: [1-9]\\d\\d") > 1, 20)
    assert not ann.count("First picture") and not bob.count("First picture"), "someone was shown without choosing it"

    if mc.startswith("26"):
        bob.click(*WEBCAM)
        two.wait("Ann sees Bob's webcam", lambda: ann.count(f"First picture of {bob_id}: f[0-9a-f][78]"), 20)
        ann.shot("5-sees-webcam")
    ann.click(*GAME)
    two.wait("Bob sees Ann's game", lambda: bob.count(f"First picture of {ann_id}"), 20)
    bob.shot("6-sees-game")
    ann.key("Escape")
    ann.shot("7-shares-game")
    bob.click(*PUT_SCREEN, 3)
    bob.shot("8-screen")

    ann.key("n")
    ann.click(*ADDRESS)
    ann.tool("type", "--delay", "60", two.VIDEO)
    ann.shot("8-video-address")
    ann.key("Return")
    two.wait("Ann's screen plays the video", lambda: ann.count("First picture of the video: [ef][0-9a-f]0"), 30)
    assert not bob.count("Video sound"), "Bob hears a video that Ann doesn't share"
    ann.click(*VIDEO)
    two.wait("Bob sees Ann's video", lambda: bob.count(f"First picture of {ann_id}: [ef][0-9a-f]0") == 1, 30)
    two.wait("Bob hears Ann's video", lambda: bob.count(f"Video sound of {ann_id}") > 1, 30)
    bob.shot("8-sees-video")
    move_the_sound(ann)
    ann.key("Escape")
    ann.shot("8-video-screen")
    ann.key("n")
    ann.click(*PLAY)
    two.wait("the video stopped", lambda: bob.count(r"Call: \[.*Ann//"), 10)
    ann.shot("8-video-stopped")

    ann.click(*WORLD)
    two.wait("Bob sees through Ann's camera", lambda: bob.count(f"First picture of {ann_id}") == 3, 30)
    ann.key("Escape")
    ann.tool("keydown", "s", "sleep", "0.8", "keyup", "s")
    time.sleep(1)
    ann.shot("9-behind-camera")
    ann.tool("keydown", "w", "sleep", "0.8", "keyup", "w")
    ann.tool("keydown", "w", "sleep", "0.6", "keyup", "w")
    time.sleep(3)
    bob.shot("9-sees-camera")
    ann.key("F5")
    ann.shot("a-camera")
    ann.key("F5")
    ann.shot("b-front")
    ann.key("F5")
    ann.shot("c-usual-view")

    said = bob.count(f"Sound of {ann_id}"), ann.count(f"Sound of {bob_id}")
    two.wait("both still hear each other", lambda: bob.count(f"Sound of {ann_id}") > said[0] + 1 and ann.count(f"Sound of {bob_id}") > said[1] + 1, 20)
    ann.key("n")
    ann.click(*MICROPHONE)
    two.wait("Bob is told that Ann is muted", lambda: bob.count(r"Call: \[.*Ann/world/false"), 10)
    ann.shot("d-muted")
    ann.click(*HANG_UP)
    two.wait("the call is over for both", lambda: ann.count("Call: over") and bob.count("Call: over"), 10)
    time.sleep(3)
    bob.shot("e-over")
    problems = [line for game in games for line in game.text().splitlines() if "Tunnel" in line and "WARN" in line or "Rendering overlay" in line]
    assert not problems, problems


if __name__ == "__main__":
    two.SHOTS = Path(sys.argv[2])
    two.SHOTS.mkdir(parents=True, exist_ok=True)
    two.PATHS = two.LauncherPaths(two.ROOT)
    two.PATHS.ensure()
    code = 1
    try:
        play(sys.argv[1], sys.argv[3:])
        code = 0
        print("Everything worked")
        for log in two.ROOT.glob("instances/*/output.log"):
            print(log.parent.name, "gets", re.findall(r"Pictures of .*", log.read_text(encoding="utf-8", errors="replace")))
    except AssertionError as exc:
        print("FAILED:", exc)
        for log in two.ROOT.glob("instances/*/output.log"):
            print(f"==== {log.parent.name}\n{log.read_text(encoding='utf-8', errors='replace')[-6000:]}")
    finally:
        for number, display in ((1, ":91"), (2, ":92")):
            shot = ["import", "-display", display, "-window", "root", str(two.SHOTS / f"end-{number}.png")]
            subprocess.run(shot, check=False, stderr=subprocess.DEVNULL)
        for process in reversed(two.processes):
            process.terminate()
    raise SystemExit(code)
