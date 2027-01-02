#!/usr/bin/env python3
"""Two real games: one hosts a world, the other joins it through the friends server. Not part of the unit tests.

Usage: two_players.py MINECRAFT_VERSION SCREENSHOT_FOLDER
Needs Xvfb, xdotool, ImageMagick, Java 25 and about 6 GB of free memory. Mojang is played by fake_mojang.py.
"""

from __future__ import annotations

import functools
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "src"), str(HERE), str(HERE.parent / "helpers")]
ROOT = Path(tempfile.mkdtemp(prefix="pimc-two-"))
os.environ["PI_MC_DIR"] = str(ROOT)
import fake_mojang  # noqa: E402
from pi_mc_launcher.social import friends  # noqa: E402
from pi_mc_launcher.core.accounts import Account, OfflineAccount, offline_uuid  # noqa: E402
from pi_mc_launcher.core.config import LauncherConfig, LauncherPaths, Profile  # noqa: E402
from pi_mc_launcher.game.loaders import install_loader_version  # noqa: E402
from pi_mc_launcher.game.mojang import install_and_prepare  # noqa: E402
from pi_mc_launcher.game.runner import start_game  # noqa: E402

MOJANG, SERVER, WEB = 18791, 18790, 18792
VIDEO = f"http://127.0.0.1:{WEB}/red.webm"
URL = f"ws://127.0.0.1:{SERVER}"
OPTIONS = (
    "onboardAccessibility:false\nskipMultiplayerWarning:true\njoinedFirstServer:true\ntutorialStep:none\nrenderDistance:2\nsimulationDistance:5\n"
    "guiScale:2\npauseOnLostFocus:false\nsoundCategory_master:0.0\nmaxFps:20\nparticles:2\n"
)
friends.prove_login = functools.partial(friends.prove_login, url=f"http://127.0.0.1:{MOJANG}{fake_mojang.SESSION}join")
LOADED = r"Sound engine started|Created: .*blocks\.png-atlas"  # there may be no sound device
BROKEN = r"BackendCreationException: Failed.*|---- Minecraft Crash Report ----"
processes: List[subprocess.Popen] = []
FEATURES = {"MUSIC": True, "HOME": "HOME" in sys.argv}  # the home network is a shorter way to the same things
KEYS: Dict[str, str] = {}
CONFIG: Dict[str, Any] = {}  # of Pi Client
ONLINE = True  # with the friends server


def serve_video() -> None:
    """Red, with a tone, 100 seconds."""
    web = ROOT / "web"
    web.mkdir()
    subprocess.run(
        "gst-launch-1.0 -q webmmux name=mux ! filesink location=red.webm "
        "videotestsrc pattern=red num-buffers=3000 ! video/x-raw,width=640,height=360,framerate=30/1 ! vp8enc deadline=1 keyframe-max-dist=60 ! mux. "
        "audiotestsrc num-buffers=4690 ! audio/x-raw,rate=48000 ! audioconvert ! vorbisenc ! mux.".split(),
        cwd=web, check=True,
    )  # fmt: skip
    processes.append(subprocess.Popen([sys.executable, HERE.parent / "helpers/range_server.py", str(WEB), str(web)]))


def player_id(name: str) -> str:
    return str(offline_uuid(name)).replace("-", "")


def wait(what: str, check: Callable[[], Any], seconds: float) -> Any:
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        found = check()
        if found:
            print(f"ok   {what} ({time.monotonic() - start:.0f} s)", flush=True)
            return found
        time.sleep(0.5)
    raise AssertionError(f"{what}: not within {seconds:.0f} s")


class Launcher:
    """The launcher's own connection of a player."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.state: Dict[str, Any] = {}
        self.said: "queue.Queue[dict]" = queue.Queue()
        self.client = friends.FriendsClient(URL, lambda: Account(name, player_id(name), "msa", access_token="x"), self.got, print, ROOT / name)

    def got(self, message: Dict[str, Any]) -> None:
        if message.get("t") == "state":
            self.state = message
        else:
            self.said.put(message)

    def worlds(self) -> List[dict]:
        return self.state.get("worlds", [])


DRIVER = "SDL_VIDEODRIVER=x11 SDL_VIDEO_FORCE_EGL=1"
X_SERVER = ["Xvfb", "{}", "-screen", "0", "1280x720x24"]


class Game:
    def __init__(self, name: str, screen: int, mc: str, prepared: Any, join: str = "", more: List[str] = [], server: str = "", uuid: str = "") -> None:
        self.display = f":{screen}"
        processes.append(subprocess.Popen([word.format(self.display) for word in X_SERVER], stderr=subprocess.DEVNULL))
        profile = Profile(id=name.lower(), name=name, mc_version=mc, loader="fabric", ram_mb=1600, width=1280, height=720, pi_client=True)
        folder = PATHS.game_dir(profile)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "options.txt").write_text(OPTIONS)
        (folder / "config").mkdir(exist_ok=True)
        (folder / "config/pi-client.json").write_text(json.dumps({"features": FEATURES, "keys": KEYS, **CONFIG}))
        profile.env_vars = f"DISPLAY={self.display} {DRIVER} LP_NUM_THREADS=2 PIMC_TEST_LOCAL=1"
        cfg = LauncherConfig(friends=ONLINE, friends_server=URL)
        flags = friends.launch_flags(cfg, join, ROOT / name) + fake_mojang.java_flags(MOJANG) + ["-Dpiclient.test=true", *more]
        self.log = folder / "output.log"
        time.sleep(1)
        game = start_game(PATHS, profile, OfflineAccount(name, uuid or offline_uuid(name)), prepared, server, extra_jvm=flags)
        processes.append(game)
        subprocess.Popen(["tee", str(self.log)], stdin=game.stdout, stdout=subprocess.DEVNULL)
        self.name, self.process = name, game

    def text(self) -> str:
        if self.process.poll() is not None:
            raise AssertionError(f"{self.name}'s game ended with {self.process.returncode}")
        text = self.log.read_text(encoding="utf-8", errors="replace") if self.log.is_file() else ""
        broken = re.search(BROKEN, text)
        if broken:
            raise AssertionError(f"{self.name}'s game can't run here: {broken[0]}")
        return text

    def count(self, pattern: str) -> int:
        return len(re.findall(pattern, self.text()))

    def tool(self, *args: object) -> None:
        subprocess.run(["xdotool", *map(str, args)], env={**os.environ, "DISPLAY": self.display}, check=False)

    def click(self, x: int, y: int, pause: float = 1.5) -> None:
        self.tool("mousemove", x - 3, y, "sleep", "0.3", "mousemove", x, y, "sleep", "0.5", "mousedown", 1, "sleep", "0.15", "mouseup", 1)
        time.sleep(pause)

    def press(self, label: str, pause: float = 1.5) -> None:
        """A button of the lobby, which writes where it put them. It is drawn at twice the size."""
        x, y = re.findall(rf"Lobby (?:mod )?button: {re.escape(label)} (-?\d+) (-?\d+)", self.text())[-1]
        self.click(int(x) * 2, int(y) * 2, pause)

    def double_click(self, x: int, y: int) -> None:
        self.tool("mousemove", x, y, "sleep", "0.5", "click", "--repeat", 2, "--delay", 120, 1)

    def key(self, name: str) -> None:
        self.tool("key", "--delay", "150", name)
        time.sleep(2)

    def shot(self, name: str) -> None:
        subprocess.run(["import", "-window", "root", str(SHOTS / f"{name}.png")], env={**os.environ, "DISPLAY": self.display}, check=False)


def choose_creative(game: Game) -> None:
    """In the Create World screen. Witches and deep water ended some tests before."""
    for _ in range(2):  # Survival, Hardcore, Creative
        game.click(640, 210, 1)


def open_world(host: Game, online: Callable[[], bool]) -> None:
    """From the title screen to a world that friends can join."""
    wait("host's game started", lambda: host.count(LOADED), 150)
    wait("Ann is shown as playing", online, 30)
    time.sleep(6)
    host.shot("1-title")
    host.press("Singleplayer", 8)
    choose_creative(host)
    host.shot("2-create")
    host.click(440, 692)
    wait("world created", lambda: "Ann joined the game" in host.text(), 180)
    time.sleep(12)
    host.key("Escape")
    host.shot("3-pause")
    host.click(236, 692)
    host.click(870, 212)
    host.click(486, 264, 3)
    host.shot("4-hosting")


def share_screens(host: Game, guest: Game) -> None:
    ann_id = player_id("Ann")
    host.key("n")
    host.click(586, 498)
    host.tool("type", "--delay", "60", VIDEO)
    host.key("Return")
    host.key("Escape")
    wait("Ann's screen plays the video", lambda: host.count("First picture of the video: [ef][0-9a-f]0"), 30)
    wait("Bob's game knows her screen and video", lambda: guest.count(f"Screens of {ann_id}: 1, camera false, video \\d+"), 10)
    time.sleep(4)
    guest.shot("e-asks-first")
    assert not guest.count("First picture of the video"), "it loaded an address that nobody knows without a question"
    guest.key("n")
    guest.shot("e-watch")
    guest.click(894, 498)
    guest.key("Escape")
    wait("Bob's game plays it too", lambda: guest.count("First picture of the video: [ef][0-9a-f]0"), 30)
    host.shot("e-screen")
    guest.shot("e-screen-of-ann")
    behind = r"Video: (-?\d+) ms behind"
    wait("both compared their videos", lambda: guest.count(behind) >= 4, 60)
    off = [int(n) for n in re.findall(behind, guest.text())]
    print("Bob's video was behind by", off, "ms")
    assert abs(off[-1]) < 1500, "Bob's video is not in step"
    for game in (host, guest):
        print(game.name, re.findall(r"Video: .*sound.*", game.text())[-6:])
        assert game.count("Video: 5 seconds of sound") > 1, f"{game.name}'s video has no sound"
    host.key("n")
    host.click(434, 542, 3)  # Put camera
    wait("Bob's game knows her camera", lambda: guest.count(f"Screens of {ann_id}: 1, camera true"), 10)
    host.key("n")
    host.click(894, 498)  # Stop
    wait("it stops for Bob too", lambda: guest.count(f"Screens of {ann_id}: 1, camera true, video none"), 10)
    guest.shot("e-stopped")
    host.click(842, 542)  # Remove both
    wait("the screen is gone for Bob too", lambda: guest.count(f"Screens of {ann_id}: 0, camera false"), 10)
    host.key("Escape")


def play_music() -> None:
    """A stand-in for a phone, on a bus of its own for both games. Their owner's music must not be in this."""
    bus = subprocess.run(["dbus-daemon", "--session", "--fork", "--print-address"], capture_output=True, text=True, check=True)
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.strip()
    cover = ROOT / "cover.png"
    subprocess.run(["convert", "-size", "300x300", "xc:purple", "-fill", "orange", "-draw", "circle 150,150 150,40", str(cover)], check=True)
    with (ROOT / "music.log").open("w") as log:
        processes.append(subprocess.Popen([sys.executable, HERE.parent / "helpers/fake_music.py", cover.as_uri()], stdout=log))


def control_music(host: Game) -> None:
    def orders() -> str:
        return (ROOT / "music.log").read_text()

    host.key("j")
    wait("Ann's game knows what plays", lambda: host.count("Music: YouTube Music.* plays a song"), 20)
    time.sleep(2)
    host.shot("f-music")
    host.click(640, 422)
    wait("the pause button works", lambda: "kdeconnect PlayPause" in orders(), 5)
    host.click(630, 468)
    volume = float(wait("the volume slider works", lambda: re.findall(r"Player Volume (\S+)", orders()), 5)[-1])
    assert 0.45 < volume < 0.55, volume
    host.click(640, 388)
    place = int(wait("the seek bar works", lambda: re.findall(r"SetPosition /song/1 (\d+)", orders()), 5)[-1])
    assert 80_000_000 < place < 100_000_000, place
    host.key("Right")
    wait("the right arrow skips the song", lambda: "kdeconnect Next" in orders(), 5)
    host.shot("f-music-after")
    host.key("j")
    host.shot("f-music-hud")


class CatsGame(friends.FriendsClient):
    """Only what her game would tell the friends server."""

    KIND = "game"


def go_with_the_party(host: Game, guest: Game, ann: Launcher, bob: Launcher, cat: Launcher, mc: str) -> None:
    joined = r"Server thread/INFO\]: .*Bob joined the game"
    cat_plays = CatsGame(URL, lambda: Account("Cat", player_id("Cat"), "msa", access_token="x"), lambda _m: None, print)
    befriend(cat, bob)
    cat.client.do("invite", id=player_id("Bob"))
    wait("Cat invites Bob to her party", lambda: bob.state["invites"], 10)
    bob.client.do("enter", id=player_id("Cat"))
    wait("Bob is in it", lambda: len(bob.state["party"]) == 2, 10)
    port = re.findall(r"this world is open on port (\d+)", host.text())[-1]
    here = subprocess.run(["hostname", "-I"], capture_output=True, text=True, check=True).stdout.split()[0]
    wait("Cat's game is online", lambda: any(p["status"] == "game" for p in bob.state["party"]), 20)
    cat_plays.do("at", address=f"{here}:{port}", version=mc)
    time.sleep(3)
    guest.shot("g-follow-server")
    wait("Bob follows Cat to a server", lambda: host.count(joined) == 4, 60)
    wait("Bob's game writes where he is", lambda: guest.text().rfind("The player is in a server") > guest.text().rfind("The player is in the main menu"), 20)
    cat.client.do("leave")
    wait("the party is over", lambda: not bob.state["party"], 10)
    bob.client.do("party", public=False, most=4)
    bob.client.do("invite", id=player_id("Cat"))
    wait("now Bob leads", lambda: cat.state["invites"], 10)
    while not cat.said.empty():
        cat.said.get()
    cat.client.do("enter", id=player_id("Bob"))

    def told() -> Any:
        return next((m for m in list(cat.said.queue) if m["t"] == "follow"), None)

    way = wait("Cat is told where Bob's game is", told, 10)
    if FEATURES["HOME"]:  # that address is the way to Ann's world that Bob's game took before
        assert (way["host"], way["address"], way["name"]) == (player_id("Ann"), "", "Bob"), way
    else:
        assert (way["address"], way["version"], way["name"]) == (f"{here}:{port}", mc, "Bob"), way
    cat_plays.stop()
    ann.client.do("party", public=True, most=4)
    party = wait("everyone sees Ann's public party", lambda: cat.state["parties"], 10)[0]
    assert (party["name"], party["members"], party["most"]) == ("Ann", 1, 4), party
    bob.client.do("join", code=party["code"])
    time.sleep(3)
    guest.shot("g-follow-world")
    if FEATURES["HOME"]:
        time.sleep(15)
        assert host.count(joined) == 4, "Bob left Ann's world to join it again"
    else:
        wait("Bob leaves the server and follows Ann into her world", lambda: host.count(joined) == 5, 60)
    time.sleep(5)
    host.click(716, 212)  # the Party tab
    host.shot("g-party")


def serve_friends() -> None:
    processes.append(subprocess.Popen([sys.executable, HERE.parent / "helpers/fake_mojang.py", str(MOJANG)], stdout=subprocess.DEVNULL))
    session = f"http://127.0.0.1:{MOJANG}{fake_mojang.SESSION}hasJoined"
    server = [HERE.parents[1] / "server/friends_server.py", "--port", SERVER, "--data", ROOT / "friends", "--session-url", session]
    processes.append(subprocess.Popen([sys.executable, *map(str, server)]))


def befriend(ann: Launcher, bob: Launcher) -> None:
    ann.client.do("add", name="Bob")
    wait("friend request", lambda: bob.state["requests"], 10)
    bob.client.do("accept", id=player_id(ann.name))
    wait("friends", lambda: ann.state["friends"], 10)


def install(mc: str) -> Any:
    return install_and_prepare(PATHS, install_loader_version(PATHS, "fabric", mc, ""))


def play(mc: str) -> None:
    serve_friends()
    serve_video()
    play_music()
    time.sleep(2)
    ann, bob, cat = Launcher("Ann"), Launcher("Bob"), Launcher("Cat")
    wait("three players online", lambda: ann.state and bob.state and cat.state, 20)
    befriend(ann, bob)
    prepared = install(mc)
    host = Game("Ann", 91, mc, prepared)
    open_world(host, lambda: bob.state["friends"][0]["status"] == "game")
    world = wait("Bob sees the world", bob.worlds, 20)[0]
    assert world["version"] == mc and not world["public"], world
    assert not cat.worlds(), "a stranger sees a world that is not public"
    host.click(638, 264)
    wait("a stranger sees it once it is public", cat.worlds, 20)

    guest = Game("Bob", 92, mc, prepared, join=player_id("Ann"))
    joined = r"Server thread/INFO\]: .*Bob joined the game"  # the host's own chat repeats it
    left = joined.replace("joined", "left")
    wait("Bob joins by himself after starting", lambda: host.count(joined) == 1, 240)
    print(re.findall(r".*Bob\[.*logged in.*", host.text()))
    time.sleep(25)
    host.shot("5-host-with-guest")
    guest.shot("6-guest")
    assert host.count(left) == 0, "Bob was thrown out"
    wait("the list shows two players", lambda: cat.worlds()[0]["players"] == 2, 5)

    host.key("Escape")
    host.key("b")
    host.shot("a-emotes")
    host.key("2")
    ann_dances = f"Emote of {offline_uuid('Ann')}: "
    wait("Bob's game shows Ann's emote", lambda: guest.count(ann_dances + "pixel_bounce"), 10)
    for number in range(3):
        host.shot(f"b-dance-{number}")
        guest.shot(f"b-seen-{number}")
    guest.key("b")
    guest.key("5")
    wait("Ann's game shows Bob's emote", lambda: host.count(f"Emote of {offline_uuid('Bob')}: clap"), 10)
    host.shot("c-both")
    host.tool("keydown", "Tab")
    time.sleep(1.5)
    host.shot("d-tab")
    host.tool("keyup", "Tab")
    host.tool("keydown", "w", "sleep", "0.4", "keyup", "w")
    wait("walking stops the emote", lambda: guest.count(ann_dances + "stop"), 10)
    share_screens(host, guest)
    control_music(host)
    host.key("Escape")
    host.click(236, 692)

    bob.client.do("say", to=player_id("Ann"), text="hello from the launcher")
    host.click(826, 312, 3)  # Kick
    wait("kicked", lambda: host.count(left) == 1, 20)
    wait("the message came encrypted", lambda: host.count("encrypted message of \\w+: hello from the launcher"), 10)
    time.sleep(3)
    guest.shot("7-kicked")
    guest.click(640, 416, 4)  # Back
    guest.press("Multiplayer", 5)
    guest.shot("e-multiplayer")
    guest.double_click(640, 110)
    time.sleep(3)
    if "Connecting to" not in guest.text().split("Client disconnected")[-1]:  # with few frames a second, those were two single clicks
        guest.click(432, 636)  # Join Server
    wait("Bob comes back through the Multiplayer screen", lambda: host.count(joined) == 2, 60)
    time.sleep(5)
    host.click(826, 312, 3)
    wait("kicked again", lambda: host.count(left) == 2, 20)
    time.sleep(3)
    bob.client.do("go", id=player_id("Ann"))
    wait("Bob comes back with Join in the launcher", lambda: host.count(joined) == 3, 60)
    time.sleep(5)
    host.click(826, 312, 3)
    wait("kicked once more", lambda: host.count(left) == 3, 20)
    time.sleep(3)
    go_with_the_party(host, guest, ann, bob, cat, mc)
    host.click(562, 212)
    host.tool("type", "--delay", "120", "hi from the game")
    host.key("Return")
    found = wait("a message from the game", lambda: [m for m in list(ann.said.queue) if m["t"] == "say" and m["text"] == "hi from the game"], 10)[0]
    assert found["safe"], found
    host.click(890, 264)  # Encrypted: shows the code
    host.shot("8-chat")
    host.click(870, 212)
    host.click(486, 264, 3)
    wait("hosting stopped, Bob is out", lambda: host.count(left) == (4 if FEATURES["HOME"] else 5), 20)
    wait("the world is gone from the list", lambda: not cat.worlds() and not bob.worlds(), 10)
    host.shot("9-stopped")
    host.click(894, 172)  # Turn off
    wait("Ann's game is offline, only her launcher is left", lambda: bob.state["friends"][0]["status"] == "launcher", 5)


def run(play: Callable[[str], None]) -> int:
    global SHOTS, PATHS
    SHOTS = Path(sys.argv[2]).resolve()
    SHOTS.mkdir(parents=True, exist_ok=True)
    PATHS = LauncherPaths(ROOT)
    PATHS.ensure()
    code = 1
    try:
        play(sys.argv[1])
        code = 0
        print("Everything worked")
    except AssertionError as exc:
        print("FAILED:", exc)
        for log in ROOT.glob("instances/*/output.log"):
            print(f"==== {log.parent.name}\n{log.read_text(encoding='utf-8', errors='replace')[-6000:]}")
    finally:
        for number, display in ((1, ":91"), (2, ":92")):
            shot = ["import", "-display", display, "-window", "root", str(SHOTS / f"end-{number}.png")]
            subprocess.run(shot, check=False, stderr=subprocess.DEVNULL)
        for process in reversed(processes):
            process.terminate()
    return code


if __name__ == "__main__":
    raise SystemExit(run(play))
