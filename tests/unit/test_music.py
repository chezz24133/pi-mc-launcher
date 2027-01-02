"""The music controls, with stand-ins for a phone and a program on this computer."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests/helpers")]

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
        from pi_mc_launcher.multimedia.music import Players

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
        from pi_mc_launcher.multimedia.music import colors, cover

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


@unittest.skipIf(GLib is None, "needs GLib")
class WindowsNewsTest(unittest.TestCase):
    def test_what_windows_tells(self) -> None:
        import base64

        from pi_mc_launcher.multimedia import music, music_windows

        news = []
        players = music_windows.WindowsPlayers(lambda: news.append(1))
        facts = {"id": "Spotify.exe", "title": "Song", "artist": "A", "album": "", "playing": True, "at": 5000, "length": 60000, "rate": None,
                 "next": True, "previous": False, "seek": True, "shuffle": False, "repeat": "List"}  # fmt: skip
        players._news(None, {"cover": "Spotify.exe", "song": "Song|A|", "data": base64.b64encode(b"picture").decode()})
        players._news(None, {"players": facts})
        now = players.current().state()
        self.assertEqual((now["app"], now["title"], now["repeat"], now["volume"], now["previous"]), ("Spotify", "Song", "Playlist", -1, False))
        self.assertEqual(music.PICTURES[now["cover"]], b"picture")
        players._news(None, {"players": [facts]})
        self.assertEqual(len(news), 1)  # nothing new
        players._news(None, {"players": [{**facts, "title": "Next", "at": 0}]})
        self.assertEqual((len(news), players.current().state()["cover"]), (2, ""))
        players._news(None, {"players": []})
        self.assertIsNone(players.current())
        self.assertEqual([music_windows.app_name(i) for i in ("MSEdge", "SpotifyAB.SpotifyMusic_zpd!Spotify", "Some.Radio_x!App", "foobar2000.exe")],
                         ["Edge", "Spotify", "Radio", "Foobar2000"])  # fmt: skip


PAGE = """<!doctype html><title>x</title><audio id=a src=tone.wav loop></audio><script>
const m = navigator.mediaSession, name = t => m.metadata = new MediaMetadata({title: t, artist: "Tester", album: "Tests", artwork: [{src: "cover.png", sizes: "256x256", type: "image/png"}]});
name("First"); m.setActionHandler("nexttrack", () => name("Second")); m.setActionHandler("seekto", e => a.currentTime = e.seekTime);
m.setActionHandler("play", () => a.play()); m.setActionHandler("pause", () => a.pause()); a.play();
</script>"""


@unittest.skipUnless(sys.platform == "win32" and GLib and os.environ.get("CI"), "opens a browser on Windows")
class WindowsMusicTest(unittest.TestCase):
    """The real controls of Windows with a real browser."""

    def test_a_browser(self) -> None:
        import math
        import threading
        import wave

        import range_server
        from fake_desktop import settle
        from pi_mc_launcher.multimedia.music import cover, open_players

        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "index.html").write_text(PAGE)
        picture = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 256, 256)
        picture.fill(0xFF0000FF)
        picture.savev(str(root / "cover.png"), "png", [], [])
        with wave.open(str(root / "tone.wav"), "wb") as tone:
            tone.setparams((1, 1, 8000, 0, "NONE", ""))
            tone.writeframes(bytes(int(128 + 60 * math.sin(i / 3)) for i in range(8000 * 90)))

        web = range_server.Server(0, folder.name)  # without ranges, a browser can't jump
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
        browser = subprocess.Popen([edge, f"--user-data-dir={root / 'edge'}", "--no-first-run", "--autoplay-policy=no-user-gesture-required",
                                    # or it doesn't even load the sound while another window covers it
                                    "--disable-features=CalculateNativeWinOcclusion", "--disable-backgrounding-occluded-windows",
                                    "--disable-renderer-backgrounding",
                                    f"http://127.0.0.1:{web.server_port}/index.html"])  # fmt: skip
        self.addCleanup(lambda: subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True))
        players = open_players(lambda: None)
        players.look(True)
        self.addCleanup(players._stop)

        def _until(what: str, check: object, seconds: int = 40) -> dict:
            for _ in range(seconds * 5):
                settle(200)
                now = players.current()
                state = now.state() if now else {}
                if state and check(state):
                    return state
            self.fail(f"{what}: {state} {players.problem}")

        now = _until("it plays", lambda s: s["title"] == "First" and s["playing"] and s["cover"])
        print("\nWindows says:", now)
        self.assertEqual((now["app"], now["artist"], now["next"]), ("Edge", "Tester", True))
        square = cover(now["cover"], 10)
        self.assertGreater(square.get_pixels()[0], 200)  # red
        players.order("toggle")
        settle(3000)
        _until("it pauses", lambda s: not s["playing"], 8)
        players.order("toggle")
        settle(3000)
        _until("it goes on", lambda s: s["playing"], 8)
        players.order("next")
        _until("the next song", lambda s: s["title"] == "Second", 10)
        if now["seek"]:
            players.order("seek", 60_000)
            settle(3000)
            _until("it jumps", lambda s: s["at"] >= 60_000, 10)


if __name__ == "__main__":
    unittest.main()
