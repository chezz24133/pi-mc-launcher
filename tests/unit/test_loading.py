"""The window that shows what the game does while it starts."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from pi_mc_launcher.game.loading_art import turn  # noqa: E402
from pi_mc_launcher.ui.loading_window import READY, LoadingWindow, shown, step  # noqa: E402

# Copies what it is told into a file, or never reads it
COPY = "import sys; open(sys.argv[1], 'w').write(sys.stdin.read())"
DEAF = "import time; time.sleep(3)"


class LoadingTest(unittest.TestCase):
    def test_steps(self) -> None:
        self.assertEqual(step("[20:45:33] [main/INFO]: Loading 186 mods:"), "Loading 186 mods")
        self.assertEqual(step("[20:45:33] [main/INFO]: Loading Minecraft 26.3 with Fabric Loader 0.20.1"), "Looking for mods")
        self.assertEqual(step("[20:46:01] [main/INFO]: Vanilla bootstrap took 13960 milliseconds"), "Getting blocks and items ready")
        self.assertEqual(step("[20:46:17] [Render thread/INFO]: Created window using SDL video driver: wayland"), "Opening the window")
        self.assertEqual(step("anything else"), "")

    def test_lines(self) -> None:
        self.assertEqual(shown("[20:46:44] [Render thread/INFO]: Hello there"), "Hello there")
        self.assertEqual(shown("[14:02:11] [main/INFO] [mixin/]: Hello there"), "Hello there")
        self.assertEqual(shown("\t- sodium 0.9"), "- sodium 0.9")
        self.assertEqual(shown("--accessToken eyJhbGciOi"), "")

    def test_ready(self) -> None:
        for line in ("[Render thread/INFO]: Loading screen: it has its own thread", "Reloading ResourceManager: vanilla"):
            self.assertTrue(READY.search(line))
        self.assertFalse(READY.search("Created window using SDL video driver: wayland"))

    def test_logo(self) -> None:
        self.assertEqual(turn(0), 0)
        self.assertAlmostEqual(turn(0.7), 720)
        self.assertTrue(all(turn(0.7 + i / 100) <= 720 for i in range(115)))

    def test_feed(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "lines"
            window = LoadingWindow([sys.executable, "-c", COPY, str(out)], 1, {})
            for line in ("one", "two", "Reloading ResourceManager: vanilla", "too late"):
                window.feed(line)
            self.assertEqual(window._window.wait(20), 0)
            self.assertEqual(out.read_text().split("\n")[:3], ["one", "two", "Reloading ResourceManager: vanilla"])
            self.assertNotIn("too late", out.read_text())

    def test_never_waits(self) -> None:
        window = LoadingWindow([sys.executable, "-c", DEAF], 1, {})
        began = time.monotonic()
        for _ in range(20000):
            window.feed("x" * 200)
        self.assertLess(time.monotonic() - began, 2)
        window._window.kill()


if __name__ == "__main__":
    unittest.main()
