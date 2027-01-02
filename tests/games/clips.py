#!/usr/bin/env python3
"""The last half minute as a clip, its link, the same for the party, and the link of a world.

Usage: clips.py MINECRAFT_VERSION SCREENSHOT_FOLDER
Needs the same things as two_players.py. Not part of the unit tests.
"""

from __future__ import annotations

import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402

LINK, PARTY = (768, 184), (674, 184)  # of the newest file


def page(path: str) -> bytes:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{two.SERVER}{path}", timeout=10) as answer:
            return answer.read()
    except urllib.error.HTTPError:
        return b""


def clip(host: two.Game, guest: two.Game) -> None:
    for _ in range(8):  # something has to move
        host.tool("keydown", "a", "sleep", "0.4", "keyup", "a", "mousemove_relative", "--", 90, 0)
        time.sleep(0.6)
    host.key("i")
    two.wait("the clip is saved", lambda: host.count(r"Replay: saved \d+ seconds"), 40)
    print(re.findall(r"Replay: saved.*", host.text())[-1])
    folder = two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version="")) / "clips"
    (file,) = folder.iterdir()
    assert file.suffix == ".webm" and 30_000 < file.stat().st_size < 10 << 20, (file.name, file.stat().st_size)
    print("bytes:", file.stat().st_size)
    (two.SHOTS / "clip.webm").write_bytes(file.read_bytes())
    host.key("i")
    host.shot("2-clips")
    host.click(*LINK)
    (ident,) = two.wait("it has a link", lambda: re.findall(r"Replay: link (\S+)", host.text()), 20)
    assert page(f"/clip/{ident}.webm") == file.read_bytes() and b"A clip by Ann" in page(f"/clip/{ident}")
    host.shot("3-linked")
    host.click(*LINK)
    two.wait("the link ends", lambda: not page(f"/clip/{ident}"), 10)
    host.click(*PARTY)
    two.wait("Bob hears of it", lambda: guest.count("Friends: Ann shared a clip"), 20)
    host.key("i")  # closes it too
    guest.shot("4-bob-hears")
    host.shot("4-closed")
    host.key("Shift_R")
    host.click(534, 211)  # the Client tab
    host.shot("5-menu")


def play(mc: str) -> None:
    two.KEYS.clear()
    two.FEATURES["REPLAY"] = True
    two.serve_friends()
    time.sleep(2)
    ann, bob, cat = two.Launcher("Ann"), two.Launcher("Bob"), two.Launcher("Cat")
    two.wait("three players online", lambda: ann.state and bob.state and cat.state, 20)
    two.befriend(ann, bob)
    ann.client.do("invite", id=two.player_id("Bob"))
    two.wait("Ann invites Bob", lambda: bob.state["invites"], 10)
    bob.client.do("enter", id=two.player_id("Ann"))
    two.wait("they are a party", lambda: len(ann.state["party"]) == 2, 10)
    prepared = two.install(mc)
    host = two.Game("Ann", 91, mc, prepared)
    two.open_world(host, lambda: bob.state["friends"][0]["status"] == "game")
    (code,) = two.wait("the world has a link", lambda: re.findall(r"Friends: world link \S+/world/(\S+)", host.text()), 10)
    assert not cat.worlds(), "a stranger sees the world before"
    cat.client.do("knock", code=code)
    two.wait("a stranger with the link sees the world", cat.worlds, 10)
    time.sleep(2)
    host.shot("1-world-link")
    guest = two.Game("Bob", 92, mc, prepared, join=two.player_id("Ann"))
    two.wait("Bob joins", lambda: host.count(r"Server thread/INFO\]: .*Bob joined the game"), 240)
    time.sleep(20)
    host.key("Escape")
    clip(host, guest)


if __name__ == "__main__":
    raise SystemExit(two.run(play))
