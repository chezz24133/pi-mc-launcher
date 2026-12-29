#!/usr/bin/env python3
"""One real game with other mods that move the player, going through emotes. Not part of the unit tests.

Usage: emotes_with_mods.py MINECRAFT_VERSION SCREENSHOT_FOLDER [MOD...]
A mod is a Modrinth slug or owner/repository of GitHub releases. Needs the same things as two_players.py.
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402

EMOTES = ["pixel_bounce", "windmill", "midnight_sway", "stretch", "star_jumps", "clap", "wave", "victory", "disco_miner"]


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "pi-mc-launcher-tests"}), timeout=60) as answer:
        return answer.read()


def add_mods(names: list, mc: str, folder: Path, seen: set) -> None:
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        if "/" in name:
            files = json.loads(get(f"https://api.github.com/repos/{name}/releases/latest"))["assets"]
            found = [(f["name"], f["browser_download_url"]) for f in files if mc in f["name"] and "fabric" in f["name"] and "sources" not in f["name"]]
            needs: list = []
        else:
            query = urllib.parse.urlencode({"game_versions": json.dumps([mc]), "loaders": '["fabric"]'})
            version = json.loads(get(f"https://api.modrinth.com/v2/project/{name}/version?{query}"))[0]
            found = [(f["filename"], f["url"]) for f in version["files"] if f["primary"]]
            needs = [d["project_id"] for d in version["dependencies"] if d["dependency_type"] == "required"]
        assert found, f"no file of {name} for {mc}"
        (folder / found[0][0]).write_bytes(get(found[0][1]))
        print("mod ", found[0][0], flush=True)
        add_mods(needs, mc, folder, seen)


def play(mc: str, mods: list) -> None:
    game_dir = two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version=mc))
    for part in ("mods", "config"):
        (game_dir / part).mkdir(parents=True, exist_ok=True)
    add_mods(mods, mc, game_dir / "mods", {"P7dR8mSH"} if not mods else set())
    (game_dir / "config/pi-client.json").write_text(json.dumps({"emotes": EMOTES, "menuSeen": True}))
    prepared = two.install_and_prepare(two.PATHS, two.install_loader_version(two.PATHS, "fabric", mc, ""))
    game = two.Game("Ann", 91, mc, prepared)
    two.wait("game started", lambda: game.count(two.LOADED), 240)
    time.sleep(12)
    game.shot("1-title")
    game.click(640, 296, 8)
    game.shot("2-create")
    game.click(440, 692)
    two.wait("world created", lambda: "Ann joined the game" in game.text(), 240)
    time.sleep(12)
    game.key("F5")
    game.shot("3-behind")
    for number, emote in enumerate(EMOTES, 1):
        game.key("b")
        game.key(str(number))
        two.wait(emote, lambda: game.count(f"Emote of [0-9a-f-]+: {emote}"), 10)
        for shot in range(2):
            game.shot(f"{number}-{emote}-{shot}")
            time.sleep(0.4)
    moved = sorted(set(re.findall(r"Another mod turned part \d", game.text())))
    print("\n".join(moved) or "No other mod turned a part")


if __name__ == "__main__":
    two.SHOTS = Path(sys.argv[2])
    two.SHOTS.mkdir(parents=True, exist_ok=True)
    two.PATHS = two.LauncherPaths(two.ROOT)
    two.PATHS.ensure()
    code = 1
    try:
        play(sys.argv[1], sys.argv[3:])
        code = 0
    except AssertionError as exc:
        print("FAILED:", exc)
        for log in two.ROOT.glob("instances/*/output.log"):
            print(log.read_text(encoding="utf-8", errors="replace")[-8000:])
    finally:
        for process in reversed(two.processes):
            process.terminate()
    raise SystemExit(code)
