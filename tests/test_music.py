"""The music controls, with stand-ins for a phone and a program on this computer."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

try:
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
except (ImportError, ValueError):
    GLib = None


@unittest.skipIf(GLib is None or sys.platform == "win32", "needs GLib and D-Bus")
class MusicTest(unittest.TestCase):
    def setUp(self) -> None:
        from fake_desktop import settle
        from fake_music import Music
        from pi_mc_launcher.music import Players

        self.settle, self.music = settle, Music()
        self.news = 0
        self.players = Players(self.changed, bus=self.music.bus)
        self.settle(300)

    def changed(self) -> None:
        self.news += 1

    def now(self) -> dict:
        return self.players.current().state()

    def test_the_phone_with_everything(self) -> None:
        now = self.now()
        self.assertEqual((now["title"], now["artist"], now["app"], now["phone"]), ("On the phone", "One, Two", "YouTube Music", "Test Phone"))
        self.assertEqual((now["battery"], now["charging"], now["length"], now["volume"]), (38, True, 180_000, 0.8))
        self.assertTrue(60_000 <= now["at"] < 62_000, now["at"])
        self.assertEqual((now["shuffle"], now["repeat"]), (None, None))  # KDE Connect doesn't offer them
        self.assertEqual(len(self.players.all), 2)  # playerctld only repeats the others

    def test_what_plays_is_shown(self) -> None:
        from fake_music import LOCAL, PHONE

        self.music.change(LOCAL, PlaybackStatus=GLib.Variant("s", "Playing"))
        self.settle()
        self.assertEqual(self.now()["app"], "Local")  # it began last
        self.players.order("pick", PHONE)
        self.assertEqual(self.now()["app"], "YouTube Music")
        self.music.leave(PHONE)
        self.settle()
        self.assertEqual(self.now()["app"], "Local")
        self.music.leave(LOCAL)
        self.settle()
        self.assertIsNone(self.players.current())
        self.players.order("toggle")

    def test_the_buttons(self) -> None:
        from fake_music import LOCAL, PHONE

        self.players.order("toggle")
        self.assertFalse(self.now()["playing"])
        self.players.order("next")
        self.players.order("seek", 90_000)
        self.assertEqual(self.now()["at"], 90_000)
        self.settle()
        self.assertEqual(self.music.done, [(PHONE, "PlayPause"), (PHONE, "Next"), (PHONE, "SetPosition", "/song/1", 90_000_000)])
        self.players.order("shuffle")  # not on the phone
        self.players.order("pick", LOCAL)
        self.players.order("shuffle")
        self.players.order("repeat")
        self.settle()
        self.assertEqual([(name, *args[1:]) for name, _set, *args in self.music.done[3:]], [(LOCAL, "Shuffle", True), (LOCAL, "LoopStatus", "Playlist")])

    def test_a_slider_does_not_flood_the_phone(self) -> None:
        for i in range(101):
            self.players.order("volume", i / 100)
        self.settle(400)
        self.assertEqual([args[-1] for args in self.music.done], [0.0, 1.0])
        self.players.order("volume", 0.7)
        self.players.order("mute")
        self.assertEqual(self.now()["volume"], 0)
        self.players.order("mute")
        self.assertEqual(self.now()["volume"], 0.7)
        self.settle(400)
        self.assertEqual(self.music.done[-1][-1], 0.7)

    def test_the_helper_for_the_game(self) -> None:
        nobody = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": "unix:path=/no/such/bus"}
        done = subprocess.run([sys.executable, ROOT / "launcher.py", "--music"], input="nonsense\n{}\n", env=nobody, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)  # it ends together with the game
        self.assertNotIn("Traceback", done.stderr)

    def test_covers(self) -> None:
        from pi_mc_launcher.music import colors, cover

        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "a b.png"
            wide = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 300, 100)
            wide.fill(0xFF8000FF)
            wide.savev(str(file), "png", [], [])
            self.assertEqual(colors(cover(file.as_uri(), 96)), b"\xff\x80\x00" * 96 * 96)
            file.write_text("no picture")
            self.assertIsNone(cover(file.as_uri(), 96))
        for address in ("", "file:///no/such", "http://example.org/a.png", "https://127.0.0.1/a.png", "nonsense"):
            self.assertIsNone(cover(address, 96), address)


if __name__ == "__main__":
    unittest.main()
