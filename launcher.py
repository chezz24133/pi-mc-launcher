#!/usr/bin/env python3
"""Entrypoint for PiMC Launcher (native GTK4 GUI)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from pi_mc_launcher import __version__  # noqa: E402
from pi_mc_launcher.core.bundle import setup  # noqa: E402
from pi_mc_launcher.ui.gui import launch_gui  # noqa: E402


def main() -> int:
    if sys.argv[1:2] == ["--yt-dlp"]:  # all that follows is for yt-dlp
        from pi_mc_launcher.multimedia.ytdlp import run

        return run(sys.argv[2:])
    parser = argparse.ArgumentParser(prog="launcher.py", description="PiMC Launcher")
    parser.add_argument("--launch", metavar="PROFILE", default="", help="start this profile (id or name) right away")
    parser.add_argument("--background", action="store_true", help="start without a window, for friends and notifications")
    parser.add_argument("--quit", action="store_true", help="end the launcher that is running")
    parser.add_argument("--version", action="version", version=f"PiMC Launcher {__version__}")
    parser.add_argument("--self-test", action="store_true", help="check that the window opens, then exit")
    parser.add_argument("--play", action="store_true", help=argparse.SUPPRESS)  # for the screens in Pi Client
    parser.add_argument("--emote-sound", action="store_true", help=argparse.SUPPRESS)  # for emotes added to Pi Client
    parser.add_argument("--clip", action="store_true", help=argparse.SUPPRESS)  # makes a video of what Pi Client kept
    parser.add_argument("--music", action="store_true", help=argparse.SUPPRESS)  # for the music display in Pi Client
    parser.add_argument("--webcam", action="store_true", help=argparse.SUPPRESS)  # the camera in Pi Client as a webcam
    parser.add_argument("--join", metavar="PLAYER", default="", help=argparse.SUPPRESS)  # from Pi Client, to come back with mods
    parser.add_argument("--join-server", metavar="ADDRESS", default="", help=argparse.SUPPRESS)  # the same for a server
    parser.add_argument("--mods", default="", help=argparse.SUPPRESS)  # which ones it needs
    parser.add_argument("--priority", default="", help=argparse.SUPPRESS)  # for a game that outlives the launcher
    parser.add_argument("--discord", default="", help=argparse.SUPPRESS)  # the same, for its Discord status
    parser.add_argument("--loading", default="", help=argparse.SUPPRESS)  # the window until Minecraft has its own
    parser.add_argument("--after-game", default="", help=argparse.SUPPRESS)  # scripts and backups, for a game that outlives the launcher
    parser.add_argument("--log", default="", help=argparse.SUPPRESS)
    parser.add_argument("link", nargs="?", default="", help=argparse.SUPPRESS)  # pimc://…, from a browser
    args = parser.parse_args()
    setup()
    if args.play:
        from pi_mc_launcher.multimedia.media import play_for_game

        return play_for_game()
    if args.emote_sound:
        from pi_mc_launcher.multimedia.media import emote_sound_for_game

        return emote_sound_for_game()
    if args.clip:
        from pi_mc_launcher.multimedia.media import clip_for_game

        return clip_for_game()
    if args.music:
        from pi_mc_launcher.multimedia.music import for_game

        return for_game()
    if args.webcam:
        from pi_mc_launcher.multimedia.webcam import for_game as film

        return film()
    if args.priority:
        from pi_mc_launcher.core.priority import look_after

        pid, level, gamemode = args.priority.split(":")
        return look_after(int(pid), level, gamemode == "1")
    if args.discord:
        from pi_mc_launcher.social.discord_status import look_after as show_on_discord

        return show_on_discord(args.discord, args.log)
    if args.after_game:
        from pi_mc_launcher.game.after_game import look_after as finish

        return finish(args.after_game)
    if args.loading:
        from pi_mc_launcher.ui.loading_window import show

        return show(int(args.loading), args.log)
    if args.self_test:
        from pi_mc_launcher.ui.selftest import run

        return run()
    order = {"do": "join", "player": args.join} if args.join else {}
    if args.join_server:
        order = {"do": "server", "address": args.join_server, "mods": args.mods}
    if args.link:
        from pi_mc_launcher.social.discord_status import link_order

        order = link_order(args.link)
    return launch_gui(launch_profile=args.launch, background=args.background, quit_running=args.quit, order=order)


def show_error(text: str) -> None:
    """A Windows app has no terminal, so without this it would just not open."""
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, text[-1500:], "PiMC Launcher", 0x10)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        if sys.platform != "win32" or sys.stderr is not None:
            raise
        import traceback

        show_error(traceback.format_exc())
        raise SystemExit(1)
