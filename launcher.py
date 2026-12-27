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
from pi_mc_launcher.bundle import setup  # noqa: E402
from pi_mc_launcher.gui import launch_gui  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(prog="launcher.py", description="PiMC Launcher")
    parser.add_argument("--launch", metavar="PROFILE", default="", help="start this profile (id or name) right away")
    parser.add_argument("--version", action="version", version=f"PiMC Launcher {__version__}")
    parser.add_argument("--self-test", action="store_true", help="check that the window opens, then exit")
    args = parser.parse_args()
    setup()
    if args.self_test:
        from pi_mc_launcher.selftest import run

        return run()
    return launch_gui(launch_profile=args.launch)


if __name__ == "__main__":
    raise SystemExit(main())
