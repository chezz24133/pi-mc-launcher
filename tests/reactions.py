#!/usr/bin/env python3
"""One player in a world: knocked over by a fall and by TNT, a postcard of a death, the cooldown, and a HUD for one world only.

Usage: reactions.py MINECRAFT_VERSION SCREENSHOT_FOLDER [mods]
Needs the same things as two_players.py. Not part of the unit tests.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.argv[2] = str(Path(sys.argv[2]).resolve())
import lobby  # noqa: E402
import two_players as two  # noqa: E402
from play_here import IN, leave, say, then  # noqa: E402

two.FEATURES.update(KNOCKED=True, POSTCARD=True, HEAT=True, COOL_DOWN=True, READY_WORLD=False)
two.OPTIONS = two.OPTIONS.replace("renderDistance:2", "renderDistance:6")
OVER, UP = "Knocked over by", "Body of Ann: gets up"


def knocks(game: two.Game) -> None:
    for command in ("time set noon", "fill ~-9 249 ~-9 ~9 249 ~9 obsidian", "tp @s ~ 250 ~ 0 10", "gamemode survival"):
        say(game, "/" + command)
    time.sleep(2)
    say(game, "/tp @s ~ ~5 ~")
    time.sleep(3)
    assert not game.count(OVER), "a small fall already knocks her over"
    then("a hard fall", game, OVER + " minecraft:fall", lambda: say(game, "/tp @s ~ ~12 ~"), 10)
    time.sleep(0.5)
    game.shot("1-after-a-fall")
    two.wait("she gets up by herself", lambda: game.count(UP) == 1, 12)
    say(game, "/effect give @s instant_health 1 9")
    say(game, "/effect give @s resistance 60 3")
    for command in ("/summon tnt ~3 ~ ~ {fuse:30}", "/summon tnt ~3 ~ ~"):
        say(game, command)
        time.sleep(5)
        if game.count(OVER + " minecraft:explosion"):
            break
    game.shot("2-after-tnt")
    two.wait("an explosion", lambda: game.count(OVER + " minecraft:explosion"), 5)
    two.wait("she gets up again", lambda: game.count(UP) >= 2, 12)
    game.shot("2-up-again")


def dies(game: two.Game) -> None:
    say(game, "/effect clear @s")
    then("a postcard", game, r"Saved a postcard: postcard-\S+\.png", lambda: say(game, "/kill @s"), 20)
    folder = two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version="")) / "screenshots"
    (card,) = folder.glob("postcard-*.png")
    shutil.copyfile(card, two.SHOTS / "3-postcard.png")
    size = subprocess.run(["identify", "-format", "%w %h", str(card)], capture_output=True, text=True, check=True).stdout
    w, h = map(int, size.split())
    print("the postcard is", w, h)
    assert w == 1280 + 40 and h > 720 + 60, "the picture has the wrong size"
    game.shot("3-dead")
    game.click(640, 344, 4)  # Respawn
    game.shot("3-alive")


def cools(game: two.Game, heat: Path) -> None:
    game.shot("4-before")
    heat.write_text("95000\n")
    two.wait("it draws less", lambda: game.count(r"Cooldown: step 2, draws 4 chunks"), 30)
    game.shot("4-hot")
    heat.write_text("50000\n")
    two.wait("and everything again", lambda: game.count(r"Cooldown: step 0, draws 6 chunks"), 40)


def own_hud(game: two.Game) -> None:
    settings = two.PATHS.game_dir(two.Profile(id="ann", name="Ann", mc_version="")) / "config/pi-client.json"
    game.key("Shift_R")
    game.click(870, 516)  # All worlds
    game.shot("5-this-world")
    game.click(480, 264)  # FPS
    game.shot("5-without-fps")
    game.key("Shift_R")
    saved = json.loads(settings.read_text())
    print("looks:", {name: look["features"]["FPS"] for name, look in saved["looks"].items()}, "usual:", saved["features"]["FPS"])
    assert saved["features"]["FPS"] and [look["features"]["FPS"] for look in saved["looks"].values()] == [False]
    then("the usual HUD elsewhere", game, "HUD: the usual one here, FPS on", lambda: leave(game), 30)
    time.sleep(6)
    game.press("Singleplayer", 5)
    game.shot("6-worlds")
    game.click(640, 130, 0.1)
    game.tool("mousedown", 1, "sleep", "0.1", "mouseup", 1)
    two.wait("its own HUD when she comes back", lambda: game.count("HUD: its own here, FPS off"), 90)
    time.sleep(8)
    game.shot("6-back")


def play(mc: str) -> None:
    two.serve_friends()
    heat = two.ROOT / "heat"
    heat.write_text("50000\n")
    prepared = two.install(mc)
    game = lobby.open_game("Ann", 91, mc, prepared, sys.argv[3:], [f"-Dpiclient.thermal={heat}"])
    lobby.started(game)
    game.press("Singleplayer", 8)
    two.choose_creative(game)
    then("a new world", game, IN.format("Ann"), lambda: game.click(440, 692), 180)
    time.sleep(15)
    failed = []
    for part in (lambda: knocks(game), lambda: dies(game), lambda: cools(game, heat), lambda: own_hud(game)):
        try:
            part()
        except AssertionError as exc:
            print("FAILED, and goes on:", exc)
            failed.append(str(exc))
            game.shot(f"failed-{len(failed)}")
    assert not failed, "; ".join(failed)
    assert not re.search(r"InvalidInjection|Mixin apply.*failed|InvalidMixin|Could not save the postcard", game.text()), "see the log"


if __name__ == "__main__":
    raise SystemExit(two.run(play))
