#!/usr/bin/env python3
"""A party that shares what it hears, and plays those songs on a screen one after the other.

Usage: songs.py MINECRAFT_VERSION SCREENSHOT_FOLDER
Needs the same things as two_players.py. Not part of the unit tests. YouTube is a stand-in, as it refuses GitHub's computers.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402
from pi_mc_launcher.multimedia import ytdlp  # noqa: E402
from pi_mc_launcher.core.accounts import Account  # noqa: E402

OWN, THEIRS = (636, 197), (800, 516)  # the buttons of the music window
SKIP, STOP = (796, 498), (894, 498)
RED = "First picture of the video: [ef][0-9a-f]0"


def fake_youtube() -> None:
    os.environ["PI_MC_DIR"] = str(two.ROOT / "launcher")
    tool = ytdlp._tool()
    tool.parent.mkdir(parents=True)
    tool.write_text(f"import sys\nif sys.argv[-1] == 'ytsearch1:One, Two On the phone': print({two.VIDEO!r})\n")


def songs(host: two.Game, guest: two.Game) -> None:
    ann_id = two.player_id("Ann")
    host.key("j")
    time.sleep(2)
    host.shot("2-music")
    host.click(*OWN)
    two.wait("Ann's song plays on a new screen", lambda: host.count(RED) == 1, 40)
    two.wait("Bob's game knows", lambda: guest.count(rf"Screens of {ann_id}: 1, camera false, video \d+"), 15)
    guest.key("j")
    time.sleep(2)
    guest.shot("3-bob-music")
    guest.click(*THEIRS)
    two.wait("Bob's wish waits in Ann's queue", lambda: host.count("Queue: 1 waiting") == 2, 10)
    host.key("j")
    host.key("n")
    host.shot("4-queue")
    host.click(*SKIP)
    two.wait("skipped to the next", lambda: host.count(RED) == 2, 40)
    assert host.count("Queue: next, 0 waiting") == 2
    host.click(*STOP)
    time.sleep(3)
    host.shot("5-stopped")
    assert host.count(RED) == 2, "it goes on after Stop"


def play(mc: str) -> None:
    two.KEYS.clear()
    two.FEATURES["SHARE_SONG"] = True
    fake_youtube()
    two.serve_friends()
    two.serve_video()
    two.play_music()
    time.sleep(2)
    ann, bob, cat = two.Launcher("Ann"), two.Launcher("Bob"), two.Launcher("Cat")
    two.wait("three players online", lambda: ann.state and bob.state and cat.state, 20)
    for other in (bob, cat):
        other.client.do("add", name="Ann")
        two.wait("friend request", lambda: ann.state["requests"], 10)
        ann.client.do("accept", id=two.player_id(other.name))
        ann.client.do("invite", id=two.player_id(other.name))
        two.wait("invited", lambda o=other: o.state["invites"], 10)
        other.client.do("enter", id=two.player_id("Ann"))
    two.wait("they are a party", lambda: len(ann.state["party"]) == 3, 10)
    cat_plays = two.CatsGame(two.URL, lambda: Account("Cat", two.player_id("Cat"), "msa", access_token="x"), lambda _m: None, print)
    time.sleep(3)
    cat_plays.do("song", title="A very long title of a song that nobody has ever heard", artist="Cat")

    def hears(name: str) -> str:
        return next(((p.get("song") or {}).get("title", "") for p in bob.state["party"] if p["name"] == name), "")

    two.wait("Bob's launcher knows what Cat hears", lambda: hears("Cat").startswith("A very long"), 10)
    prepared = two.install(mc)
    host = two.Game("Ann", 91, mc, prepared)
    two.open_world(host, lambda: bob.state["friends"][0]["status"] == "game")
    two.wait("and what Ann hears", lambda: hears("Ann") == "On the phone", 20)
    cat_plays.stop()
    two.wait("Cat is gone, and her song", lambda: not hears("Cat"), 10)
    guest = two.Game("Bob", 92, mc, prepared, join=two.player_id("Ann"))
    two.wait("Bob joins", lambda: host.count(r"Server thread/INFO\]: .*Bob joined the game"), 240)
    time.sleep(20)
    host.key("Escape")
    songs(host, guest)


if __name__ == "__main__":
    raise SystemExit(two.run(play))
