#!/usr/bin/env python3
"""The launcher's list of loading animations and its own loading window with each of them, on a real screen. Not part of the unit tests.

Usage: xvfb-run loading_picker.py SCREENSHOT_FOLDER
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ["PI_MC_DIR"] = tempfile.mkdtemp(prefix="pimc-picker-")
DATA = Path(os.environ["PI_MC_DIR"])
SHOTS = Path(sys.argv[1]).resolve()
SHOTS.mkdir(parents=True, exist_ok=True)

from pi_mc_launcher.ui.gui_gtk import PiMcLauncherApplication  # noqa: E402
from pi_mc_launcher.game.loading_art import STYLES, choose, chosen  # noqa: E402
from pi_mc_launcher.ui.loading_view import Picker  # noqa: E402

from gi.repository import GLib, Gtk  # noqa: E402


def shot(name: str) -> None:
    subprocess.run(["import", "-window", "root", str(SHOTS / f"{name}.png")], check=True)


def find(widget: Gtk.Widget, wanted) -> Gtk.Widget:
    """The first one inside for which wanted() is true, or None."""
    if wanted(widget):
        return widget
    child = widget.get_first_child()
    while child:
        found = find(child, wanted)
        if found:
            return found
        child = child.get_next_sibling()
    return None


def picker() -> None:
    app = PiMcLauncherApplication(data_dir=DATA)
    failures = []

    def steps():
        yield 4000
        window = app._win
        window._open_settings_dialog()
        yield 1500
        row = find(window, lambda w: w.get_mapped() and hasattr(w, "get_title") and w.get_title() == "Loading Animation")
        button = find(row, lambda w: isinstance(w, Gtk.Button))
        button.grab_focus()  # scrolls to it
        yield 700
        shot("settings")
        button.emit("clicked")
        yield 2500
        found = find(window, lambda w: isinstance(w, Picker))
        shot("picker")
        for name in list(STYLES)[1:]:
            found.buttons[name].emit("clicked")
            yield 1700
            shot(f"picker-{name}")
            if chosen(DATA) != name:
                failures.append(f"{name} is not saved")
        if row.get_subtitle() != STYLES[name][0]:
            failures.append("the settings show another one")

    walk = steps()

    def go() -> bool:
        try:
            GLib.timeout_add(next(walk), go)
        except StopIteration:
            app.quit()
        except Exception as exc:  # it must not go on forever
            failures.append(repr(exc))
            app.quit()
        return False

    app.connect("activate", lambda _a: go())
    app.run(None)
    assert not failures, failures


def windows() -> None:
    for name in STYLES:
        choose(DATA, name)
        window = subprocess.Popen([sys.executable, str(ROOT / "launcher.py"), "--loading", str(os.getpid())], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(1.2)
        window.stdin.write(b"[12:00:00] [main/INFO]: Loading 186 mods:\n[12:00:00] [main/INFO]: Vanilla bootstrap took 1396 milliseconds\n")
        window.stdin.flush()
        time.sleep(2)
        shot(f"window-{name}")
        window.stdin.close()
        said = window.stderr.read().decode()
        assert window.wait(10) == 0, said
        print(name, said.strip().splitlines()[-1:], flush=True)


if __name__ == "__main__":
    picker()
    windows()
    print("Everything worked")
