#!/usr/bin/env python3
"""Two real games: one hosts a world with mods, the other lacks them and gets them. Like two_players.py, and with real mods from Modrinth.

Usage: modded_world.py MINECRAFT_VERSION SCREENSHOT_FOLDER
"""

from __future__ import annotations

import os
import queue
import re
import subprocess
import time

import two_players as two
from two_players import Game, Launcher, player_id, wait

from pi_mc_launcher.content import mods, world_mods
from pi_mc_launcher.core import priority
from pi_mc_launcher.core.config import Profile
from pi_mc_launcher.game.mojang import download_file, fetch_json
from pi_mc_launcher.core.running import Doorbell

MOD = "waystones"  # adds blocks, and needs a library


def mods_folder(name: str):
    return two.PATHS.game_dir(Profile(id=name, name=name, mc_version="")) / "mods"


def threads(pid: int) -> "list[tuple[int, str, int]]":
    """Number, name and priority. Some end while this looks at them."""
    found = []
    for task in os.listdir(f"/proc/{pid}/task"):
        try:
            with open(f"/proc/{pid}/task/{task}/comm") as file:
                found.append((int(task), file.read().strip(), os.getpriority(os.PRIO_PROCESS, int(task))))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return found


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
    priority.ROOT = ("sudo", "-n")  # there it needs no password
    booster = priority.Booster(host.process.pid, "hyper")
    two.open_world(host, lambda: bob.state["friends"][0]["status"] == "game")
    wait("Ann's game told what it needs", lambda: host.count(r"Friends need \d+ of your mods: .*" + MOD), 20)
    nice = {name: value for _task, name, value in threads(host.process.pid)}
    oom = open(f"/proc/{host.process.pid}/oom_score_adj").read().strip()
    print("priority:", booster.about() or "nothing works on this computer", {n: nice.get(n) for n in priority.THREADS}, "memory", oom)
    assert nice["Render thread"] == nice["Server thread"] == -20 and oom == "-300", "Hyper Drive did nothing"
    print("governors:", subprocess.run("cat /sys/devices/system/cpu/cpufreq/policy*/scaling_governor | sort | uniq -c", shell=True, capture_output=True, text=True).stdout)
    booster.set("normal")
    render = next(task for task, name, _value in threads(host.process.pid) if "Render" in name)
    wait("everything is back to normal", lambda: os.getpriority(os.PRIO_PROCESS, render) == 0, 15)
    assert open(f"/proc/{host.process.pid}/oom_score_adj").read().strip() != "-300"

    orders: "queue.Queue[dict]" = queue.Queue()
    bell = Doorbell(two.ROOT, orders.put)  # the launcher that Bob's game calls
    bob_profile = Profile(id="bob", name="Bob", mc_version=mc)
    joined = r"Server thread/INFO\]: .*Bob joined the game"

    # As any other server, which only says what is missing after sending him away
    port = re.findall(r"this world is open on port (\d+)", host.text())[-1]
    address = f"127.0.0.1:{port}"
    guest = Game("Bob", 92, mc, prepared, server=address)
    wait("Bob's game says what the server needs", lambda: guest.count(r"This server needs .*" + MOD), 240)
    time.sleep(2)
    guest.shot("5-server")
    listener = world_mods.Listener()
    for line in guest.text().splitlines():
        listener.feed(line)
    print("the launcher reads from Bob's game:", listener.address, listener.ids)
    assert listener.address == address and MOD in listener.ids, "the launcher didn't notice why"
    guest.click(448, 490)  # Get mods
    order = orders.get(timeout=20)
    print("the game tells the launcher:", order)
    assert order["do"] == "server" and order["address"] == address and MOD in order["mods"].split(",")
    wait("Bob's game ends by itself", lambda: guest.process.poll() is not None, 30)
    plan = world_mods.plan_for_server(listener.ids, mc, world_mods.installed(mods_folder("bob")))
    print("found for it:", [(m.title, m.version, m.library) for m in plan.get], "not found:", plan.unknown)
    guest = Game("Bob", 92, mc, prepared, more=world_mods.prepare(two.PATHS, bob_profile, plan), server=address)
    wait("Bob is on the server", lambda: host.count(joined) == 1, 240)
    time.sleep(8)
    guest.shot("5-on-the-server")
    assert not host.count("Bob left the game"), "Bob was thrown out"
    guest.process.terminate()
    guest.process.wait(30)

    # As a friend, whose game tells its mods before
    guest = Game("Bob", 92, mc, prepared, join=player_id("Ann"))
    lacks = r"Friends: that world needs .*Waystones"
    wait("Bob's game says what is missing", lambda: guest.count(lacks) == 1, 240)
    time.sleep(2)
    guest.shot("6-missing")
    guest.click(640, 490)  # Try anyway
    time.sleep(12)
    guest.shot("6-sent-away")
    assert host.count(joined) == 1, "he should not get in without the mods"
    bob.client.do("go", id=player_id("Ann"))
    wait("it says so again", lambda: guest.count(lacks) == 2, 30)
    time.sleep(2)
    guest.click(448, 490)  # Get mods
    order = orders.get(timeout=20)
    assert (order["do"], order["player"]) == ("join", player_id("Ann")), order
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
    guest = Game("Bob", 92, mc, prepared, join=player_id("Ann"), more=world_mods.prepare(two.PATHS, bob_profile, plan))
    wait("Bob is in the modded world", lambda: host.count(joined) == 2, 240)
    time.sleep(20)
    guest.shot("7-inside")
    host.shot("7-host")
    assert host.count(r"Server thread/INFO\]: .*Bob left the game") == 1, "Bob was thrown out"
    assert not guest.count(r"Friends: that world needs"), "still something missing"
    assert sorted(p.name for p in mods_folder("bob").glob("*.jar")) == before, "his mods folder changed"
    booster.stop()


if __name__ == "__main__":
    raise SystemExit(two.run(play))
