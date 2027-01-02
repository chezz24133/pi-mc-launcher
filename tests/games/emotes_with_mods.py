#!/usr/bin/env python3
"""One real game with other mods that move the player, going through emotes. Not part of the unit tests.

Usage: emotes_with_mods.py MINECRAFT_VERSION SCREENSHOT_FOLDER [MOD...]
A mod is a Modrinth slug, a jar file, or pack:ID for a version of a resource pack. Needs the same things as two_players.py.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import two_players as two  # noqa: E402

NAME = os.environ.get("PLAYER", "Ann")  # decides about the skin: Ann has slim arms, others wide ones
EMOTES = ["pixel_bounce", "windmill", "midnight_sway", "stretch", "star_jump", "clap", "wave", "victory", "disco_miner"]


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "pi-mc-launcher-tests"}), timeout=60) as answer:
        return answer.read()


def add_mods(names: list, mc: str, folder: Path, seen: set) -> None:
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        if name.startswith("pack:"):  # a version of a resource pack, also one for an older Minecraft
            file = json.loads(get(f"https://api.modrinth.com/v2/version/{name[5:]}"))["files"][0]
            packs = folder.parent / "resourcepacks"
            packs.mkdir(exist_ok=True)
            (packs / "pack.zip").write_bytes(get(file["url"]))
            if "resourcePacks:" in two.OPTIONS:
                two.OPTIONS = two.OPTIONS.replace('"file/skin.zip"', '"file/skin.zip","file/pack.zip"')
            else:
                two.OPTIONS += 'resourcePacks:["vanilla","file/pack.zip"]\nincompatibleResourcePacks:["file/pack.zip"]\n'
            print("pack", file["filename"], flush=True)
            continue
        if name.endswith(".jar"):
            shutil.copy(name, folder)
            print("mod ", Path(name).name, flush=True)
            continue
        query = urllib.parse.urlencode({"game_versions": json.dumps([mc]), "loaders": '["fabric"]'})
        version = json.loads(get(f"https://api.modrinth.com/v2/project/{name}/version?{query}"))[0]
        file = next(f for f in version["files"] if f["primary"])
        (folder / file["filename"]).write_bytes(get(file["url"]))
        print("mod ", file["filename"], flush=True)
        add_mods([d["project_id"] for d in version["dependencies"] if d["dependency_type"] == "required"], mc, folder, seen)


def play(mc: str, mods: list) -> None:
    game_dir = two.PATHS.game_dir(two.Profile(id=NAME.lower(), name=NAME, mc_version=mc))
    for part in ("mods", "config"):
        (game_dir / part).mkdir(parents=True, exist_ok=True)
    add_mods(mods, mc, game_dir / "mods", set())
    (game_dir / "config/pi-client.json").write_text(json.dumps({"emotes": EMOTES, "menuSeen": True}))
    prepared = two.install_and_prepare(two.PATHS, two.install_loader_version(two.PATHS, "fabric", mc, ""))
    game = two.Game(NAME, 91, mc, prepared)
    two.wait("game started", lambda: game.count(two.LOADED), 240)
    time.sleep(12)
    game.shot("1-title")
    game.press("Singleplayer", 8)
    game.shot("2-create")
    game.click(440, 692)
    two.wait("world created", lambda: f"{NAME} joined the game" in game.text(), 240)
    time.sleep(12)
    game.key("F5")
    game.shot("3-behind")
    game.key("F5")
    for number, emote in enumerate(EMOTES, 1):
        game.key("b")
        game.key(str(number))
        two.wait(emote, lambda: game.count(f"My emote: {emote}"), 10)
        for shot in range(2):
            game.shot(f"{number}-{emote}-{shot}")
            time.sleep(0.4)
    packs = re.findall(r"Reloading ResourceManager.*?(file/[^,\n]+)", game.text())
    print("active packs", packs)
    assert packs or not any(m.startswith("pack:") for m in mods), "the resource pack was not loaded"
    moved = sorted(set(re.findall(r"Emotes: (.*, undone)", game.text())))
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
