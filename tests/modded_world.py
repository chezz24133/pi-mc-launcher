#!/usr/bin/env python3
"""Two real games: one hosts a world with mods, the other lacks them and gets them. Like two_players.py, and with real mods from Modrinth.

Usage: modded_world.py MINECRAFT_VERSION SCREENSHOT_FOLDER
"""

from __future__ import annotations

import os
import queue
import time

import two_players as two
from two_players import Game, Launcher, player_id, wait

from pi_mc_launcher import mods, priority, world_mods
from pi_mc_launcher.config import Profile
from pi_mc_launcher.mojang import download_file, fetch_json
from pi_mc_launcher.running import Doorbell

MOD = "waystones"  # adds blocks, and needs a library


def mods_folder(name: str):
    return two.PATHS.game_dir(Profile(id=name, name=name, mc_version="")) / "mods"


def play(mc: str) -> None:
    two.serve_friends()
    time.sleep(2)
    ann, bob = Launcher("Ann"), Launcher("Bob")
    wait("two players online", lambda: ann.state and bob.state, 20)
    two.befriend(ann, bob)
    prepared = two.install(mc)
    mods.install_modrinth_mod(MOD, mods_folder("ann"), mc, log=print)
    mods.install_modrinth_mod("fabric-api", mods_folder("bob"), mc)
    before = sorted(p.name for p in mods_folder("bob").glob("*.jar"))

    host = Game("Ann", 91, mc, prepared)
    booster = priority.Booster(host.process.pid, "high")
    two.open_world(host, lambda: bob.state["friends"][0]["status"] == "game")
    wait("Ann's game told what it needs", lambda: host.count(r"Friends need \d+ of your mods: .*" + MOD), 20)
    nice = {}
    for task in os.listdir(f"/proc/{host.process.pid}/task"):
        nice[open(f"/proc/{host.process.pid}/task/{task}/comm").read().strip()] = os.getpriority(os.PRIO_PROCESS, int(task))
    print("priority:", booster.about() or "nothing works on this computer", {n: nice.get(n) for n in priority.THREADS})

    orders: "queue.Queue[dict]" = queue.Queue()
    bell = Doorbell(two.ROOT, orders.put)  # the launcher that Bob's game calls
    guest = Game("Bob", 92, mc, prepared, join=player_id("Ann"))
    lacks = r"Friends: that world needs .*Waystones"
    wait("Bob's game says what is missing", lambda: guest.count(lacks) == 1, 240)
    time.sleep(2)
    guest.shot("5-missing")
    guest.click(640, 490)  # Try anyway
    time.sleep(12)
    guest.shot("6-sent-away")
    assert not host.count(r"Server thread/INFO\]: .*Bob joined the game"), "he should not get in without the mods"
    listener = world_mods.Listener()
    for line in guest.text().splitlines():
        listener.feed(line)
    print("the launcher reads from Bob's game:", listener.address, listener.ids)
    assert MOD in listener.ids and listener.is_friend, "the launcher didn't notice why"
    found, unknown = world_mods.find_for_server(listener.ids, mc, world_mods.installed(mods_folder("bob")))
    print("found for a server with these:", [f"{m.title} {m.version}" for m in found], unknown)
    assert any(m.id == MOD for m in found)

    bob.client.do("go", id=player_id("Ann"))
    wait("it says so again", lambda: guest.count(lacks) == 2, 30)
    time.sleep(2)
    guest.click(448, 490)  # Get mods
    assert orders.get(timeout=20) == {"do": "join", "profile": "", "player": player_id("Ann"), "token": ""}
    wait("Bob's game ends by itself", lambda: guest.process.poll() is not None, 30)
    bell.close()

    older = [v for v in fetch_json(f"{mods.MODRINTH_API}/project/{MOD}/version?loaders=%5B%22fabric%22%5D&game_versions=%5B%22{mc}%22%5D")][1:2]
    for version in older:  # with another version of it, his own has to stay out
        file = version["files"][0]
        download_file(file["url"], mods_folder("bob") / file["filename"], file["hashes"]["sha1"])
        before = sorted([*before, file["filename"]])
    bob.client.do("wants", id=player_id("Ann"))
    message = bob.said.get(timeout=10)
    while message.get("t") != "mods":
        message = bob.said.get(timeout=10)
    print("Ann's mods:", [(m["id"], m["version"], m["adds"], m["needs"]) for m in message["mods"]])
    plan = world_mods.plan(world_mods.installed(mods_folder("bob")), message["mods"], mc)
    print("to get:", [(m.title, m.version, m.exact) for m in plan.get], "instead of his:", plan.swap, "not found:", plan.unknown)
    assert plan.get and not plan.unknown and all(m.exact for m in plan.get)
    assert not older or MOD in plan.swap
    bob_profile = Profile(id="bob", name="Bob", mc_version=mc)
    guest = Game("Bob", 92, mc, prepared, join=player_id("Ann"), more=world_mods.prepare(two.PATHS, bob_profile, plan))
    wait("Bob is in the modded world", lambda: host.count(r"Server thread/INFO\]: .*Bob joined the game"), 240)
    time.sleep(20)
    guest.shot("7-inside")
    host.shot("7-host")
    assert not host.count("Bob left the game"), "Bob was thrown out"
    assert not guest.count(r"Friends: that world needs"), "still something missing"
    assert sorted(p.name for p in mods_folder("bob").glob("*.jar")) == before, "his mods folder changed"
    booster.stop()


if __name__ == "__main__":
    raise SystemExit(two.run(play))
