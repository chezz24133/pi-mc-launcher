"""`launcher.py --self-test`: open the real window with an empty data folder and check the basics."""

from __future__ import annotations

import os
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def run() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GdkPixbuf, GLib, Gtk

    print(
        f"Python {sys.version.split()[0]}, GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}, "
        f"Adwaita {Adw.VERSION_S}, {ssl.OPENSSL_VERSION}"
    )
    print("Image formats:", " ".join(sorted(f.get_name() for f in GdkPixbuf.Pixbuf.get_formats())))

    url = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
    with urllib.request.urlopen(url, timeout=30) as resp:
        print("Download over HTTPS:", resp.status)

    from .gui_gtk import LAUNCHER_PY, PiMcLauncherApplication
    from ..game.pi_client import unavailable_reason
    from ..core.updates import install_kind

    failures: list[str] = []
    if install_kind(LAUNCHER_PY) != "source" and any(
        unavailable_reason("fabric", mc) for mc in ("1.21.11", "26.4")
    ):
        failures.append("the Pi Client mod is missing from this package")
    from ..multimedia import media, ytdlp
    from ..social import secret

    if secret.POSSIBLE:
        device = secret.Device.new()
        print("Encryption:", device.unlock(device.lock(b"works", "test", [device.key]), "test").decode())
    else:
        print("Encryption: the Python package cryptography is missing")
        if install_kind(LAUNCHER_PY) != "source":
            failures.append("messages can't be encrypted")

    try:
        silent = media.check()
    except media.MediaError as exc:
        silent = [str(exc)]
    print("Sound and video:", "; ".join(silent) or "fine")
    if os.environ.get("PIMC_BUNDLE"):
        try:
            finder = ytdlp.command(print)
            version = subprocess.run([*finder, "--version"], capture_output=True, text=True, timeout=120)
            print("yt-dlp:", (version.stdout or version.stderr).strip()[-300:])
            if version.returncode:
                failures.append("yt-dlp doesn't run")
        except (ytdlp.NoVideo, OSError, subprocess.TimeoutExpired) as exc:
            failures.append(f"yt-dlp: {exc}")
    if os.environ.get("PIMC_BUNDLE") and sys.platform == "win32":  # what the game starts to show the music
        from ..core.bundle import child_env, launch_command
        from .gui_gtk import LAUNCHER_PY as launcher

        helper = subprocess.Popen([*launch_command(launcher), "--music"], env=child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        first = helper.stdout.readline().decode(errors="replace").strip()
        helper.stdin.close()
        try:
            print("Music:", first[:200], "exit", helper.wait(20))
        except subprocess.TimeoutExpired:
            helper.kill()
            failures.append("the music helper doesn't end")
        if '"now"' not in first:
            failures.append("the music helper says nothing")
    if os.environ.get("PIMC_BUNDLE"):  # elsewhere these are packages of the system, which the player may leave out
        failures += silent
    pages: list[str] = []
    opened = False
    sys.excepthook = lambda _t, exc, _tb: failures.append(repr(exc))
    with tempfile.TemporaryDirectory(prefix="pimc-selftest-", ignore_cleanup_errors=True) as tmp:
        app = PiMcLauncherApplication(data_dir=Path(tmp))
        start = time.monotonic()

        def tick() -> bool:
            nonlocal opened
            win = app._win
            if win is None or not win.get_mapped():
                if time.monotonic() - start < 40:
                    return True
                failures.append("the window did not open")
            elif not opened:
                opened = True
                pages.extend(p.get_name() for p in win.stack.get_pages())
                print(f"Window opened after {time.monotonic() - start:.1f} s; tabs:", " ".join(pages))
                return True
            elif pages:
                win.stack.set_visible_child_name(pages.pop(0))
                return True
            else:
                win._open_settings_dialog()
                if win.get_visible_dialog() is None:
                    failures.append("the settings dialog did not open")
            app.quit()
            return False

        GLib.timeout_add(300, tick)
        app.run(None)
    if not opened:
        failures.append("the app stopped before its window opened")
    for failure in failures:
        print("FAILED:", failure)
    print("Self-test", "failed" if failures else "passed")
    return 1 if failures else 0
