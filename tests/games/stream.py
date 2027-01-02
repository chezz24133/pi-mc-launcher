#!/usr/bin/env python3
"""The camera of a real game in other programs: over the address for OBS, and as a webcam. In windows of all shapes.

Usage: stream.py MINECRAFT_VERSION SCREENSHOT_FOLDER [MOD...]
Needs the same things as call_of_two.py, and ffmpeg, which is what OBS reads streams with. For the webcam, v4l2loopback has to be set up.
Not part of the unit tests.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import lobby  # noqa: E402
import two_players as two  # noqa: E402
from call_of_two import enter_world  # noqa: E402

from pi_mc_launcher.multimedia import webcam  # noqa: E402

two.OPTIONS = two.OPTIONS.replace("maxFps:20", "maxFps:60")
ADDRESS = "http://127.0.0.1:24580/"
STREAM, PUT_CAMERA = (892, 134), (436, 542)
MY_VIEW, CAMERA, OBS, WEBCAM = (794, 250), (490, 250), (520, 414), (520, 482)


def size_button(index: int) -> tuple:
    return (168 + index * 51 + 23) * 2, 322


def read(source: list, name: str, wide: int, high: int, least: float) -> None:
    """Four seconds, as OBS or a browser would, then a look at the last picture."""
    shot = two.SHOTS / f"{name}.png"
    begin = time.monotonic()
    done = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", *source, "-t", "4", "-fps_mode", "passthrough", "-update", "1", str(shot)], capture_output=True, text=True, timeout=60
    )
    found = re.findall(r"frame=\s*(\d+)", done.stderr)
    assert found and shot.is_file(), f"{name}: nothing came\n{done.stderr[-1500:]}"
    facts = subprocess.run(["identify", "-format", "%w %h %[fx:standard_deviation]", str(shot)], capture_output=True, text=True).stdout.split()
    rate = int(found[-1]) / (time.monotonic() - begin)
    print(f"ok   {name}: {facts[0]}x{facts[1]}, {rate:.1f} pictures a second, took {time.monotonic() - begin:.1f} s, contrast {float(facts[2]):.3f}", flush=True)
    assert (int(facts[0]), int(facts[1])) == (wide, high), f"{name}: wrong size"
    assert float(facts[2]) > 0.02, f"{name}: the picture is empty"
    assert rate >= least, f"{name}: too few pictures"


def the_window(game: two.Game) -> str:
    """The biggest one. Not every version gives it a name that xdotool finds."""
    env = {**os.environ, "DISPLAY": game.display}
    listed = subprocess.run(["xwininfo", "-root", "-children"], env=env, capture_output=True, text=True, check=True).stdout
    found = [(int(w) * int(h), number) for number, w, h in re.findall(r"^\s+(0x[0-9a-f]+) .*?\s(\d+)x(\d+)\+", listed, re.M)]
    assert found, listed
    return str(int(max(found)[1], 16))


def refused(what: str, path: str = "", **headers: str) -> None:
    try:
        urllib.request.urlopen(urllib.request.Request(ADDRESS + path, headers={k.replace("_", "-"): v for k, v in headers.items()}), timeout=5)
    except urllib.error.HTTPError as exc:
        assert exc.code == 403, f"{what}: {exc.code}"
        print("ok   refused:", what, flush=True)
        return
    raise AssertionError(f"{what} got in")


def play(mc: str) -> None:
    two.serve_friends()
    time.sleep(2)
    ann = two.Launcher("Ann")
    two.wait("Ann is online", lambda: ann.state, 20)
    game = lobby.open_game("Ann", 91, mc, two.install(mc), sys.argv[3:])
    enter_world(game)
    time.sleep(12)
    game.key("n")
    game.click(*PUT_CAMERA)
    game.tool("keydown", "s", "sleep", "0.7", "keyup", "s")
    game.key("n")
    game.click(*STREAM)
    game.shot("1-menu")
    game.click(*OBS)
    two.wait("the address is open", lambda: game.count("Stream: open at"), 10)
    game.shot("2-obs-on")
    page = urllib.request.urlopen(ADDRESS, timeout=5).read().decode()
    assert "/camera.mjpg" in page
    refused("a web page", "camera.mjpg", Sec_Fetch_Site="cross-site")
    refused("a web page with a name for this computer", "camera.mjpg", Host="evil.example:24580")
    refused("a script of a web page", "camera.mjpg", Origin="https://evil.example")
    obs = ["-use_wallclock_as_timestamps", "1", "-i", ADDRESS + "camera.mjpg"]
    read(obs, "3-obs-720p", 1280, 720, 4)
    for index, name, wide, high in ((1, "480p", 640, 480), (4, "upright", 720, 1280), (3, "1080p", 1920, 1080), (0, "360p", 640, 360)):
        game.click(*size_button(index), 1)
        read(obs, f"4-obs-{name}", wide, high, 2)
    game.click(*MY_VIEW, 1)
    read(obs, "5-my-view", 640, 360, 4)
    game.click(*CAMERA, 1)
    if webcam.loopback():
        game.click(*size_button(2), 1)
        game.click(*WEBCAM, 1)
        two.wait("the webcam is on", lambda: game.count("Stream: webcam: Apps see"), 15)
        time.sleep(1.5)
        game.shot("6-webcam-on")
        camera = ["-f", "v4l2", "-i", webcam.loopback()]
        read(camera, "6-webcam-720p", 1280, 720, 15)
        game.click(*size_button(1), 3)
        read(camera, "6-webcam-480p", 640, 480, 15)
    else:
        print("SKIPPED: there is no v4l2loopback here", flush=True)
    game.key("Escape")
    game.key("Escape")
    game.shot("7-light-waiting")
    watching = subprocess.Popen(["ffmpeg", "-nostdin", *obs, "-f", "null", "-"], stderr=subprocess.DEVNULL)
    time.sleep(2)
    game.shot("7-light-live")
    watching.kill()
    window = the_window(game)
    small = 480 if webcam.loopback() else 360
    # Not from the start, because it would move the buttons. Without one, newer versions can't become fullscreen
    two.processes.append(subprocess.Popen(["openbox"], env={**os.environ, "DISPLAY": game.display}, stderr=subprocess.DEVNULL))
    time.sleep(3)
    game.tool("windowactivate", window)
    for wide, high in ((800, 700), (500, 700), (1280, 400)):
        game.tool("windowsize", window, wide, high)
        time.sleep(3)
        read(obs, f"7-window-{wide}x{high}", 640, small, 3)
        game.shot(f"7-window-{wide}x{high}-screen")
    game.tool("windowsize", window, 1000, 600)
    time.sleep(2)
    game.tool("windowactivate", window)
    game.key("F11")
    time.sleep(3)
    game.shot("8-fullscreen-screen")
    read(obs, "8-fullscreen", 640, small, 3)
    game.key("F11")
    game.tool("windowminimize", window)
    time.sleep(4)
    game.shot("9-minimized-screen")
    read(obs, "9-minimized", 640, small, 3)
    if webcam.loopback():
        for _ in range(8):  # a slow app, which holds the pictures for long
            subprocess.run(["timeout", "2.5", "gst-launch-1.0", "-q", "v4l2src", f"device={webcam.loopback()}", "!", "identity", "sleep-time=400000",
                            "!", "fakesink", "sync=false"], check=False)  # fmt: skip
        read(camera, "9-minimized-webcam", 640, 480, 15)
        assert not game.count("Starting it again"), "the webcam stopped"
    assert not game.count("Stream: no pictures"), "the pictures for OBS stopped"


if __name__ == "__main__":
    raise SystemExit(two.run(play))
