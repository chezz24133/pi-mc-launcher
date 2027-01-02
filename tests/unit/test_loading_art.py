"""The loading animations: the game draws the same as the launcher shows."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_codecs import ROOT, jdk, tool  # noqa: E402

from pi_mc_launcher.game.loading_art import PARTS, STYLES, Art, choice_file, choose, chosen  # noqa: E402


def drawn(style: str, t: float, p: float, done: float, words: bool = True) -> list:
    quads: list = []
    art = Art(lambda *q: quads.append(q), -50, -10, 690, 370)
    art.words = words
    if style != "classic":
        art.draw(style, t, p, done)
    return quads


class LoadingArtTest(unittest.TestCase):
    def test_all_draw_something(self) -> None:
        for style in STYLES:
            for i in range(60):
                quads = drawn(style, i * 0.13, min(1, i / 40), max(0, i / 40 - 1))
                self.assertLess(len(quads), 1400, style)
                self.assertTrue(style == "classic" or len(quads) > 10, style)
                self.assertTrue(all(0 <= q[10] <= 0xFFFFFFFF for q in quads), style)

    def test_choice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            self.assertEqual(chosen(root), "classic")
            for style in STYLES:
                choose(root, style)
                self.assertEqual(chosen(root), style)
            for wrong in ("from a newer version", "", "\udcff"):
                choice_file(root).write_bytes(wrong.encode("utf-8", "surrogateescape"))
                self.assertEqual(chosen(root), "classic")

    def test_without_words(self) -> None:
        u, v = PARTS["title"][:2]
        for style in list(STYLES)[1:]:
            self.assertTrue(any(q[:2] == (u, v) for q in drawn(style, 1, 0.5, 0)), style)
            self.assertFalse(any(q[:2] == (u, v) for q in drawn(style, 1, 0.5, 0, False)), style)

    @unittest.skipUnless(jdk() >= 21, "needs a JDK, at least Java 21")
    def test_the_game_draws_the_same(self) -> None:
        with tempfile.TemporaryDirectory() as out:
            sources = [ROOT / "client/src/dev/piclient/LoadingArt.java", ROOT / "tests/java/dev/piclient/LoadingArtCheck.java"]
            subprocess.run([tool("javac"), "-d", out, *map(str, sources)], check=True)
            said = subprocess.run([tool("java"), "-cp", out, "dev.piclient.LoadingArtCheck"], capture_output=True, text=True, check=True, timeout=60).stdout
        blocks = said.split("style ")[1:]
        self.assertEqual({b.split("\n")[0] for b in blocks}, {f"{name}|{title}|{about}" for name, (title, about) in STYLES.items()})
        for block in blocks:
            style = block.split("|")[0]
            for i, part in enumerate(block.split("at ")[-24:]):
                theirs = [tuple(map(float, line.split())) for line in part.split("\n")[1:] if line]
                t = i * 0.2137
                ours = drawn(style, t, min(1, t / 3.3), max(0, t - 3.3))
                self.assertEqual(len(ours), len(theirs), (style, i))
                for a, b in zip(ours, theirs):
                    self.assertTrue(all(abs(x - y) < 0.001 for x, y in zip(a, b)), (style, i, a, b))


if __name__ == "__main__":
    unittest.main()
