#!/usr/bin/env python3
"""The Friends page of the real launcher window, with a friends server on this computer: an encrypted chat and call, and a friend with
an old version. Needs a screen, for example xvfb-run.

Usage: friends_window.py SCREENSHOT_FOLDER
Not part of the unit tests.
"""
# ruff: noqa: E402

import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

SHOTS = Path(sys.argv[1]).resolve()
SHOTS.mkdir(parents=True, exist_ok=True)
DATA = Path(tempfile.mkdtemp())
os.environ["PI_MC_DIR"] = str(DATA)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
import test_friends as base
from pi_mc_launcher.social import friends
from pi_mc_launcher.ui import friends_page
from pi_mc_launcher.core.accounts import Account
from pi_mc_launcher.core.config import LauncherConfig, LauncherPaths, save_config
from pi_mc_launcher.ui.gui_gtk import PiMcLauncherApplication

from gi.repository import GLib, Graphene, Gsk, Gtk


def until(what: str, check) -> None:
    end = time.monotonic() + 15
    while not check():
        assert time.monotonic() < end, what
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)
    print("ok  ", what, flush=True)


def shot(win: Gtk.Window, name: str) -> None:
    end = time.monotonic() + 1.5
    while time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)
    paintable, snapshot = Gtk.WidgetPaintable.new(win), Gtk.Snapshot()
    wide, high = paintable.get_intrinsic_width(), paintable.get_intrinsic_height()
    paintable.snapshot(snapshot, wide, high)
    renderer = Gsk.CairoRenderer()
    renderer.realize(None)
    renderer.render_texture(snapshot.to_node(), Graphene.Rect().init(0, 0, wide, high)).save_to_png(str(SHOTS / f"{name}.png"))
    renderer.unrealize()


def use(win, test: base.FriendsServerTest) -> None:
    page = win.friends_page
    win.stack.set_visible_child(page)
    bob = test.device("Bob")
    until("Bob can be written to encrypted", lambda: page.chat_ids and page.client.safe(bob.id))
    page._open_chat(bob.id)
    page.text.set_text("The treasure is at 12 64 -8")
    page._say()
    got = bob.wait("say")
    assert got["safe"] and "treasure" in got["text"], got
    bob.client.do("say", to=page.me, text="On my way!")
    until("his answer", lambda: "On my way!" in "".join(page.chats.get(bob.id, [])))
    assert page.safety.get_label() == "Encrypted"
    shot(win, "1-encrypted")
    page._about_safety()
    shot(win, "2-code")
    win.get_visible_dialog().force_close()
    other = test.device("Bob", "his laptop")
    until("Bob's new device is mentioned", lambda: "new device" in "".join(page.chats[bob.id]))
    shot(win, "3-new-device")
    other.stop()
    page._open_chat(base.uuid("Cat"))
    until("Cat has an old version", lambda: page.safety.get_label() == "Not encrypted")
    page._about_safety()
    shot(win, "4-not-encrypted")
    win.get_visible_dialog().force_close()
    page.call.call(bob.id)
    bob.wait("ring")
    bob.client.do("answer", id=page.me)
    until("the call is encrypted", lambda: page.call.title.get_text().endswith("encrypted") and "not" not in page.call.title.get_text())
    shot(win, "5-call")


def main() -> int:
    test = base.FriendsServerTest()
    test.setUp()
    ann = test.join("Ann")
    for name in ("Bob", "Cat"):
        test.befriend(ann, test.join(name))
    for player in test.players:
        player.ws.close()
    account = Account("Ann", base.uuid("Ann"), "msa", access_token="x")
    paths = LauncherPaths(DATA)
    paths.ensure()
    save_config(paths, LauncherConfig(active_account="Ann", accounts=["Ann"], friends=True, friends_server=f"ws://127.0.0.1:{test.port}"))
    code = []

    def prove(who: Account, proof: str) -> None:
        base.Mojang.joined.add((who.username, proof))

    with mock.patch.object(friends, "prove_login", prove), mock.patch.object(friends_page, "ensure_fresh_account", lambda *_a, **_k: account):
        app = PiMcLauncherApplication(data_dir=DATA)

        def begin() -> bool:
            try:
                use(app._win, test)
                print("Everything worked")
                code.append(0)
            except BaseException as exc:
                print("FAILED:", repr(exc))
                code.append(1)
            app.quit()
            return False

        app.connect("activate", lambda _a: GLib.timeout_add(1500, begin))
        app.run(None)
    test.doCleanups()
    test.tearDown()
    return code[0] if code else 1


if __name__ == "__main__":
    sys.exit(main())
