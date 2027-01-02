"""The launcher's emotes have to be those of the game: the same poses, the same files, the same complaints."""

from __future__ import annotations

import array
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from pi_mc_launcher.content import emotes  # noqa: E402

DATA = ROOT / "tests/data"
EXAMPLES = sorted((ROOT / "docs/examples").glob("*.piemote"))
PARTS = ("head", "body", "r_arm", "l_arm", "r_leg", "l_leg")


def bent(p: emotes.Point, turn: float, joint: float) -> emotes.Point:
    """Joint.move, for points below the joint or straight ones."""
    x, y, z = p
    if y - joint < -1e-3:
        return p
    return x, joint + math.cos(turn) * (y - joint) - math.sin(turn) * z, math.sin(turn) * (y - joint) + math.cos(turn) * z


class Emotes(unittest.TestCase):
    def test_the_poses_of_the_game(self) -> None:
        """poses.txt is from the game's own code: tests/java/dev/piclient/PiEmotePoses.java."""
        moves = {p.name: emotes.Emote.read(p.read_text()).moves() for p in [DATA / "everything.piemote", *EXAMPLES]}
        lines = (DATA / "poses.txt").read_text().splitlines()
        self.assertGreater(len(lines), 100)
        for line in lines:
            name, time, *numbers = line.split()
            pose = emotes.pose(moves[name].at(float(time)))
            got = []
            for part in PARTS:
                turn, at, bend = pose.parts[part]
                for point in ((0.0, 0.0, 0.0), (3.0, 0.0, 0.0), (0.0, 10.0, 1.0)):
                    there = emotes.move(turn, bent(point, bend, 4 if "arm" in part else 6))
                    got += [there[i] + at[i] for i in range(3)]
            got += [v for hand in pose.hands for v in hand]
            self.assertEqual(len(got), len(numbers))
            for i, (mine, theirs) in enumerate(zip(got, numbers)):
                self.assertAlmostEqual(mine, float(theirs), delta=0.03, msg=f"{name} at {time}, number {i}")

    def test_writing_changes_nothing(self) -> None:
        for path in [DATA / "everything.piemote", *EXAMPLES]:
            emote = emotes.Emote.read(path.read_text())
            self.assertEqual(emotes.Emote.read(emote.write()), emote)
            self.assertFalse(emotes.has_notes(emote.write()))
        self.assertTrue(emotes.has_notes((ROOT / "docs/examples/my-emote.piemote").read_text()))
        self.assertFalse(emotes.has_notes('{"name": "http://x #1"}'))

    def test_mistakes(self) -> None:
        def frames(text: str) -> str:
            return '{"name":"X","length":2,"frames":[' + text + "]}"

        for text, says in {
            "[]": "start with {",
            '{"name":"X",\n"length":2\n"frames":[]}': "near line 3",
            '{"name":"X","frames":[]}': '"frames"',
            '{"frames":[{"time":0}],"length":1}': '"name"',
            '{"name":"X","frames":[{"time":0}]}': "0.1 seconds",
            '{"name":"X","speed":1,"frames":[{"time":0}]}': 'Unknown word "speed"',
            '{"name":"' + "x" * 21 + '","length":1,"frames":[{"time":0}]}': "too long",
            frames('{"head":1}'): 'Frame 1: it needs a "time"',
            frames('{"time":0},{"time":0}'): "Frame 2: its time has to be later",
            frames('{"time":3}'): "after the",
            frames('{"time":0,"tail":1}'): 'there is no "tail"',
            frames('{"time":0,"head":[1,2,3,4]}'): "3 numbers at most",
            frames('{"time":0,"up":99}'): "can't be more than 48",
            frames('{"time":0,"up":true}'): "has to be a number",
            frames('{"time":0,"ease":"fast"}'): "ease can be",
            frames('{"time":NaN}'): "has to be a number",
            frames("5"): "Frame 1 has to be in",
        }.items():
            with self.subTest(text), self.assertRaises(emotes.Problem) as caught:
                emotes.Emote.read(text)
            self.assertIn(says, str(caught.exception))

    def test_changing_frames(self) -> None:
        emote = emotes.Emote.read((ROOT / "docs/examples/my-emote.piemote").read_text())
        before = [emote.moves().at(i / 10) for i in range(20)]
        number = emote.add_frame(0.75)
        self.assertEqual([f.time for f in emote.frames], [0, 0.5, 0.75, 1, 1.5])
        self.assertEqual([emote.moves().at(i / 10) for i in range(20)], before, "an empty frame changes nothing")
        self.assertEqual(emote.add_frame(0.752), number)
        self.assertEqual(emote.move_frame(number, 1.2), 3)
        self.assertEqual(emote.move_frame(3, 1.5), 3, "it stays where it was")
        self.assertEqual([f.time for f in emote.frames], [0, 0.5, 1, 1.2, 1.5])
        emote.set_length(0.3)
        self.assertEqual(emote.length, 1.5)
        emotes.Emote.read(emote.write())

    def test_a_mirror(self) -> None:
        moves = emotes.Emote.read((DATA / "everything.piemote").read_text()).moves()
        for time in (0.2, 0.7, 1, 2, 2.5):
            values = moves.at(time)
            self.assertEqual(emotes.mirrored(emotes.mirrored(values)), values)
            usual, other = emotes.pose(values), emotes.pose(emotes.mirrored(values))
            for mine, theirs in (("head", "head"), ("body", "body"), ("r_arm", "l_arm"), ("l_leg", "r_leg")):
                a, b = usual.parts[mine], other.parts[theirs]
                x, y, z = (p + q for p, q in zip(emotes.move(a.turn, (1, 5, 1)), a.at))
                x2, y2, z2 = (p + q for p, q in zip(emotes.move(b.turn, (-1, 5, 1)), b.at))
                self.assertLess(abs(x + x2) + abs(y - y2) + abs(z - z2), 1e-6, f"{mine} at {time}")

    def test_adding_to_the_game(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            game, text = Path(folder), (ROOT / "docs/examples/robot.piemote").read_text()
            samples = game / "samples"
            tone = array.array("h", (int(9000 * math.sin(i / 9)) for i in range(emotes.RATE)))
            if sys.byteorder == "big":
                tone.byteswap()
            samples.write_bytes(tone.tobytes()[:-100])
            sound = emotes.Sound(samples, packed=False, own=True)
            self.assertEqual(sound.pieces, 50)
            path = emotes.add(game, text, sound)
            self.assertRegex(path.name, r"^my_[a-p]{20}\.emote$")
            self.assertEqual(path.stat().st_size, 8 + len(text.encode()) + 50 * emotes.PIECE)
            self.assertEqual([(a.name, a.seconds) for a in emotes.added(game)], [("Robot", 1.0)])
            kept, packed = emotes.open_added(path)
            self.assertEqual(kept, text)
            assert packed is not None
            near = [abs(a - b) for a, b in zip(emotes._samples(packed.samples(0, 50)), emotes._samples(sound.samples(0, 50)))]
            self.assertLess(sum(near[2000:]) / len(near), 300, "it sounds different")
            self.assertAlmostEqual(packed.gain(), 4500 / (9000 / math.sqrt(2)), delta=0.03)
            self.assertEqual(emotes.add(game, text, packed), path, "the same contents have the same name")
            sound.close()
            self.assertFalse(samples.exists())
            self.assertEqual(len(emotes.added(game)), 1)
            path.write_bytes(path.read_bytes()[:-1])
            self.assertEqual(emotes.added(game), [])
            self.assertEqual([p.name for p in (game / emotes.FOLDER).iterdir()], [path.name], "something is left over")


if __name__ == "__main__":
    unittest.main()
