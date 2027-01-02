"""Emotes for Pi Client: reads, checks and writes .piemote files, and works out how a player stands at any moment.

The rules and the numbers are those of PiEmote.java, Pose.java and Joint.java, so the launcher shows what the game will show.
"""

from __future__ import annotations

import array
import hashlib
import json
import math
import os
import re
import struct
import sys
import tempfile
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple

from ..social import calls

END = ".piemote"
ADDED_END = ".emote"  # how the game keeps them, together with the sound
FOLDER = "config/pi-client-emotes"  # in the game folder
OWN_FOLDER = "my-emotes"
MAGIC = 0x50494531  # PIE1
RATE = 32_000
PACKET = 640  # samples
PIECE = 3 + PACKET // 2  # bytes of sound for that many
MOST_TEXT = 2 << 20
MOST_ADDED = 100
MOST_FRAMES = 20_000
LONGEST = 1_000_000  # seconds
LONGEST_NAME = 20
LOUD = 4500  # louder sounds are turned down to this, on average
EASES = ("smooth", "linear", "jump")
_KEYS = {"format", "name", "author", "comment", "loop", "length", "sound_start", "sound_length", "frames"}
_HIDDEN = re.compile("[\u00a7\u2028\u2029]")
_NOTES = re.compile(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|#[^\n]*|/\*.*?\*/', re.S)


class Problem(Exception):
    """What is wrong with the file, for its author."""


class Number(NamedTuple):
    """One of the numbers of a part: what it does, and how far a slider goes."""

    label: str
    low: float
    high: float


@dataclass(frozen=True)
class Part:
    key: str
    title: str
    most: float
    numbers: Tuple[Number, ...]
    rest: Tuple[float, ...]  # without this part in any frame


def _arm(side: str) -> Part:
    return Part(f"{side}_arm", f"{side.capitalize()} arm", 3600, (Number("Raise to the front", -180, 180), Number("Out to the side", -180, 180), Number("Turn in", -180, 180)), (0, 0, 0))


def _leg(side: str) -> Part:
    return Part(f"{side}_leg", f"{side.capitalize()} leg", 3600, (Number("Kick to the front", -120, 120), Number("Out to the side", -90, 90)), (0, 0))


def _joint(side: str, what: str) -> Part:
    return Part(f"{side}_{what}", f"{side.capitalize()} {what}", 150, (Number("Bend", 0, 150),), (0,))


def _fingers(side: str) -> Part:
    numbers = tuple(Number(name, -40, 100) for name in ("Thumb", "Index", "Middle", "Ring", "Little")) + (Number("Spread", 0, 30),)
    return Part(f"{side}_fingers", f"{side.capitalize()} fingers", 100, numbers, (15, 12, 17, 22, 27, 2))


_ALL = (
    Part("head", "Head", 3600, (Number("Look down", -90, 90), Number("Look left", -90, 90), Number("Tip left", -60, 60)), (0, 0, 0)),
    Part("body", "Body", 3600, (Number("Bend forward", -90, 90), Number("Turn left", -90, 90), Number("Bend left", -60, 60)), (0, 0, 0)),
    _arm("right"),
    _joint("right", "elbow"),
    _fingers("right"),
    _arm("left"),
    _joint("left", "elbow"),
    _fingers("left"),
    _leg("right"),
    _joint("right", "knee"),
    _leg("left"),
    _joint("left", "knee"),
    Part("hips", "Hips", 10, (Number("Move left", -10, 10), Number("Move forward", -10, 10)), (0, 0)),
    Part("up", "Jump", 48, (Number("Height", -12, 48),), (0,)),
    Part("spin", "Spin", 36_000, (Number("Turn left", -720, 720),), (0,)),
    Part("flip", "Flip", 36_000, (Number("Tumble forward", -720, 720), Number("Tumble left", -720, 720), Number("Around this height", -32, 32)), (0, 0, 12)),
)
PARTS: Dict[str, Part] = {part.key: part for part in _ALL}
# What a hand can do, for a click
HANDS = {
    "Relaxed": (15, 12, 17, 22, 27, 2),
    "Flat": (35, 0, 0, 0, 0, 0),
    "Open": (-20, 0, 0, 0, 0, 13),
    "Fist": (88, 88, 88, 88, 88, 0),
    "Pointing": (75, 0, 88, 88, 88, 0),
    "Peace": (90, 0, 0, 90, 90, 18),
    "Thumbs up": (-40, 90, 90, 90, 90, 0),
    "Rock on": (85, 0, 90, 90, 0, 8),
}
Values = Dict[str, Tuple[float, ...]]


@dataclass
class Frame:
    time: float
    ease: str = "smooth"
    parts: Values = field(default_factory=dict)

    def copy(self) -> "Frame":
        return Frame(self.time, self.ease, dict(self.parts))


# Reading


def _number(value: Any, where: str, most: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise Problem(f"{where} has to be a number")
    if abs(value) > most:
        raise Problem(f"{where} can't be more than {int(most)}")
    return float(value)


def _words(values: Dict[str, Any], key: str, most: int) -> str:
    value = values.get(key, "")
    if not isinstance(value, str):
        raise Problem(f'"{key}" has to be text in quotes')
    text = "".join(c for c in _HIDDEN.sub("", value) if unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs")).strip()
    if len(text.encode("utf-16-le")) // 2 > most:  # Java counts that way
        raise Problem(f"The {key} is too long, {most} letters at most")
    return text


def _values(part: Part, value: Any, where: str) -> Tuple[float, ...]:
    """One number, or a list of them. Those left out are 0."""
    given = value if isinstance(value, list) else [value]
    count = len(part.numbers)
    if len(given) > count:
        raise Problem(f"{where} has {count} {'number' if count == 1 else 'numbers'} at most")
    out = [0.0] * count
    if part.key == "flip":
        out[2] = 12.0
    for i, one in enumerate(given):
        out[i] = _number(one, where, 32 if part.key == "flip" and i == 2 else part.most)
    if part.key.endswith("fingers"):
        if not isinstance(value, list):
            out[:5] = [out[0]] * 5
        if len(given) < count:
            out[5] = 2.0
    return tuple(out)


def has_notes(text: str) -> bool:
    return any(not found.group().startswith('"') for found in _NOTES.finditer(text))


def _json(text: str) -> Dict[str, Any]:
    # Notes become spaces, so that the line of a mistake stays right
    plain = _NOTES.sub(lambda m: m.group() if m.group()[0] == '"' else re.sub(r"[^\n]", " ", m.group()), text.removeprefix("\ufeff"))
    try:
        found = json.loads(plain)
    except json.JSONDecodeError as exc:
        raise Problem(f"A comma, quote or bracket is wrong near line {exc.lineno}") from None
    except (RecursionError, ValueError):
        raise Problem("A comma, quote or bracket is wrong") from None
    if not isinstance(found, dict):
        raise Problem("The file has to start with { and end with }")
    return found


@dataclass
class Emote:
    name: str = "My Emote"
    author: str = ""
    loop: bool = True
    length: float = 2.0
    sound_start: float = 0.0
    sound_length: float = 0.0  # 0: all of it
    frames: List[Frame] = field(default_factory=lambda: [Frame(0.0)])

    @classmethod
    def read(cls, text: str) -> "Emote":
        if len(text.encode("utf-8", "replace")) > MOST_TEXT:
            raise Problem("The file is too big, 2 MB at most")
        found = _json(text)
        for key in found:
            if key not in _KEYS:
                raise Problem(f'Unknown word "{key[:20]}"')
        if "format" in found and _number(found["format"], "format", 1000) != 1:
            raise Problem("This needs a newer Pi Client")
        name = _words(found, "name", LONGEST_NAME)
        if not name:
            raise Problem('It needs a "name"')
        loop = found.get("loop", False)
        if not isinstance(loop, bool):
            raise Problem('"loop" has to be true or false')
        start = _number(found.get("sound_start", 0), "sound_start", LONGEST)
        heard = _number(found.get("sound_length", 0), "sound_length", LONGEST)
        if start < 0:
            raise Problem("sound_start can't be below 0")
        if "sound_length" in found and heard < 0.1:
            raise Problem("sound_length has to be 0.1 at least")
        frames = cls._frames(found.get("frames"))
        last = frames[-1].time
        length = _number(found["length"], "length", LONGEST) if "length" in found else last
        if length < last:
            raise Problem('The last frame is after the "length"')
        if length < 0.1:
            raise Problem('It has to take 0.1 seconds at least. Set a "length"')
        return cls(name, _words(found, "author", 32), loop, length, start, heard, frames)

    @staticmethod
    def _frames(found: Any) -> List[Frame]:
        if not isinstance(found, list) or not found:
            raise Problem('It needs "frames": a list of poses in [ ]')
        if len(found) > MOST_FRAMES:
            raise Problem(f"Those are too many frames, {MOST_FRAMES} at most")
        frames: List[Frame] = []
        for i, one in enumerate(found):
            where = f"Frame {i + 1}: "
            if not isinstance(one, dict):
                raise Problem(f"Frame {i + 1} has to be in {{ }}")
            if "time" not in one:
                raise Problem(f'{where}it needs a "time"')
            time = _number(one["time"], f"{where}time", LONGEST)
            if time < 0:
                raise Problem(f"{where}the time can't be below 0")
            if frames and time <= frames[-1].time:
                raise Problem(f"{where}its time has to be later than that of the one before")
            ease = one.get("ease", "smooth")
            if not isinstance(ease, str) or ease.lower() not in EASES:
                raise Problem(f'{where}ease can be "smooth", "linear" or "jump"')
            frame = Frame(time, ease.lower())
            for key, value in one.items():
                if key in ("time", "ease", "comment"):
                    continue
                if key not in PARTS:
                    raise Problem(f'{where}there is no "{key[:20]}"')
                frame.parts[key] = _values(PARTS[key], value, where + key)
            frames.append(frame)
        return frames

    # Writing

    def write(self) -> str:
        """A file that is nice to read, with one frame in each line."""
        head: List[Tuple[str, Any]] = [("format", 1), ("name", self.name)]
        if self.author:
            head.append(("author", self.author))
        head += [("loop", self.loop), ("length", _short(self.length))]
        if self.sound_start:
            head.append(("sound_start", _short(self.sound_start)))
        if self.sound_length:
            head.append(("sound_length", _short(self.sound_length)))
        lines = [f'  "{key}": {json.dumps(value, ensure_ascii=False)},' for key, value in head]
        frames = ",\n".join("    " + self._line(frame) for frame in self.frames)
        return "{\n" + "\n".join(lines) + '\n  "frames": [\n' + frames + "\n  ]\n}\n"

    @staticmethod
    def _line(frame: Frame) -> str:
        words = [f'"time": {json.dumps(_short(frame.time))}']
        if frame.ease != "smooth":
            words.append(f'"ease": "{frame.ease}"')
        for key in PARTS:
            if key in frame.parts:
                words.append(f'"{key}": {_brief(PARTS[key], frame.parts[key])}')
        return "{ " + ", ".join(words) + " }"

    def copy(self) -> "Emote":
        return Emote(self.name, self.author, self.loop, self.length, self.sound_start, self.sound_length, [f.copy() for f in self.frames])

    # Moving

    def moves(self) -> "Moves":
        return Moves(self)

    def sound_wanted(self) -> float:
        """How many seconds of its sound can be heard, or 0 for all of it. One that plays once stops with the moves."""
        if self.loop:
            return self.sound_length
        return min(self.length, self.sound_length) if self.sound_length else self.length

    # Changing

    def frame_at(self, time: float, near: float = 0.011) -> Optional[int]:
        """The number of the frame at this time, or None."""
        after = bisect_right(self.frames, time, key=lambda f: f.time)
        close = min(range(max(0, after - 1), min(len(self.frames), after + 1)), key=lambda i: abs(self.frames[i].time - time), default=None)
        return close if close is not None and abs(self.frames[close].time - time) <= near else None

    def add_frame(self, time: float) -> int:
        """Makes a frame there, or finds the one that is there already. It names no part yet, so nothing moves differently."""
        time = round(max(0.0, min(self.length, time)), 2)
        found = self.frame_at(time)
        if found is not None:
            return found
        if len(self.frames) >= MOST_FRAMES:
            raise Problem(f"Those are too many frames, {MOST_FRAMES} at most")
        at = bisect_right([f.time for f in self.frames], time)
        self.frames.insert(at, Frame(time))
        return at

    def move_frame(self, number: int, time: float) -> int:
        """Gives a frame another time, and returns its new number. It can't land on another one."""
        time = round(max(0.0, min(self.length, time)), 2)
        frame = self.frames.pop(number)
        if self.frame_at(time, 0.005) is None:
            frame.time = time
        at = bisect_right([f.time for f in self.frames], frame.time)
        self.frames.insert(at, frame)
        return at

    def set_length(self, seconds: float) -> None:
        """It can't end before its last frame."""
        self.length = round(max(0.1, self.frames[-1].time, min(LONGEST, seconds)), 2)


class Moves:
    """An emote as it is now, ready to be asked for any moment, also if it has thousands of frames."""

    def __init__(self, emote: Emote) -> None:
        self.loop, self.length = emote.loop, emote.length
        self._tracks: Dict[str, Tuple[List[float], List[Frame]]] = {}
        for frame in emote.frames:
            for key in frame.parts:
                times, frames = self._tracks.setdefault(key, ([], []))
                times.append(frame.time)
                frames.append(frame)

    def at(self, seconds: float) -> Values:
        """Where every part that is named anywhere is then, in the numbers of the file."""
        t = seconds % self.length if self.loop else min(seconds, self.length)
        return {key: self._between(key, times, frames, t) for key, (times, frames) in self._tracks.items()}

    def _between(self, key: str, times: List[float], frames: List[Frame], t: float) -> Tuple[float, ...]:
        """In a loop, the last frame leads back to the first."""
        following = bisect_right(times, t)
        first, last = frames[0], frames[-1]
        around = self.loop and first.time + self.length - last.time > 1e-6
        if following in (0, len(frames)):
            if not around:
                return (first if following == 0 else last).parts[key]
            start, a, end, b = last.time, last, first.time + self.length, first
            if following == 0:
                start, end = start - self.length, end - self.length
        else:
            a, b = frames[following - 1], frames[following]
            start, end = a.time, b.time
        x = max(0.0, min(1.0, (t - start) / (end - start)))
        part = x * x * (3 - 2 * x) if b.ease == "smooth" else x if b.ease == "linear" else float(x >= 1)
        return tuple(p + (q - p) * part for p, q in zip(a.parts[key], b.parts[key]))


def _short(value: float) -> Any:
    value = round(value, 3)
    return int(value) if value == int(value) else value


def _brief(part: Part, values: Tuple[float, ...]) -> str:
    """Without what the game fills in by itself."""
    fingers = part.key.endswith("fingers")
    if fingers and len(set(values[:5])) == 1 and values[5] == 2:
        return json.dumps(_short(values[0]))
    left_out = (0, 0, 12) if part.key == "flip" else (0,) * 5 + (2,) if fingers else (0,) * len(values)
    kept = list(values)
    if not fingers or values[5] == 2:
        while len(kept) > 1 and kept[-1] == left_out[len(kept) - 1]:
            kept.pop()
    return json.dumps([_short(v) for v in kept] if len(kept) > 1 or fingers else _short(kept[0]))


# How a player stands. Like the game's models: x to the left of the player, y down, z to the back. 16 to a block

Matrix = Tuple[float, float, float, float, float, float, float, float, float]
Point = Tuple[float, float, float]
HIPS = 12


def turned(x: float, y: float, z: float) -> Matrix:
    """Around x, then y, then z."""
    a, b, c, d, e, f = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    return (e * c, e * d * b - f * a, e * d * a + f * b, f * c, f * d * b + e * a, f * d * a - e * b, -d, c * b, c * a)


def mul(m: Matrix, n: Matrix) -> Matrix:
    return (
        m[0] * n[0] + m[1] * n[3] + m[2] * n[6], m[0] * n[1] + m[1] * n[4] + m[2] * n[7], m[0] * n[2] + m[1] * n[5] + m[2] * n[8],
        m[3] * n[0] + m[4] * n[3] + m[5] * n[6], m[3] * n[1] + m[4] * n[4] + m[5] * n[7], m[3] * n[2] + m[4] * n[5] + m[5] * n[8],
        m[6] * n[0] + m[7] * n[3] + m[8] * n[6], m[6] * n[1] + m[7] * n[4] + m[8] * n[7], m[6] * n[2] + m[7] * n[5] + m[8] * n[8],
    )  # fmt: skip


def move(m: Matrix, p: Point) -> Point:
    x, y, z = p
    return m[0] * x + m[1] * y + m[2] * z, m[3] * x + m[4] * y + m[5] * z, m[6] * x + m[7] * y + m[8] * z


def mirrored(values: Values) -> Values:
    """The same pose in a mirror: what the right side does, the left side does."""
    out: Values = {}
    for key, v in values.items():
        side, _, what = key.partition("_")
        if what:
            out[("left_" if side == "right" else "right_") + what] = v
        elif key in ("head", "body"):
            out[key] = (v[0], -v[1], -v[2])
        elif key == "hips":
            out[key] = (-v[0], v[1])
        elif key == "spin":
            out[key] = (-v[0],)
        elif key == "flip":
            out[key] = (v[0], -v[1], v[2])
        else:
            out[key] = v
    return out


class Placed(NamedTuple):
    """A part of the body: how it is turned, where its own 0 is, and how far its lower half turns at the joint (radians)."""

    turn: Matrix
    at: Point
    bend: float = 0.0


class Pose(NamedTuple):
    parts: Dict[str, Placed]  # head body r_arm l_arm r_leg l_leg
    hands: Tuple[Tuple[float, ...], Tuple[float, ...]]  # right and left, in radians


def pose(values: Values) -> Pose:
    """The same as Pose.finish."""

    def numbers(key: str) -> Tuple[float, ...]:
        return values.get(key) or PARTS[key].rest

    def angles(key: str) -> List[float]:
        return [math.radians(v) for v in numbers(key)]

    lean, twist, sway = angles("body")
    nod, look, tip = angles("head")
    right, left = angles("right_arm"), angles("left_arm")
    right_kick, right_out = angles("right_leg")
    left_kick, left_out = angles("left_leg")
    (right_knee,), (left_knee,) = angles("right_knee"), angles("left_knee")
    hip_x, hip_z = numbers("hips")
    (up,), (spin,) = numbers("up"), angles("spin")
    flip, roll, _ = angles("flip")
    middle = 24 - numbers("flip")[2]

    foot_x = math.asin(max(-0.9, min(0.9, hip_x / 12)))
    foot_z = math.asin(max(-0.9, min(0.9, hip_z / 12)))
    rx, rz, lx, lz = foot_z - right_kick, right_out + foot_x, foot_z - left_kick, foot_x - left_out
    reach = max(2.0, _reach(rx, rz, right_knee), _reach(lx, lz, left_knee))

    around = turned(0, -spin, 0)
    everything = mul(around, turned(flip, 0, roll))
    goes = move(everything, (0, middle, 0))
    side = move(around, (hip_x, 0, -hip_z))
    root = (side[0] - goes[0], middle - goes[1] + 12 - reach - up, side[2] - goes[2])

    upper = turned(lean, -twist, sway)

    def put(x: float, y: float, turn: Matrix, bend: float = 0.0) -> Placed:
        at = move(upper, (x, y - HIPS, 0))
        return placed((at[0], at[1] + HIPS, at[2]), turn, bend)

    def placed(at: Point, turn: Matrix, bend: float) -> Placed:
        there = move(everything, at)
        return Placed(mul(everything, turn), (there[0] + root[0], there[1] + root[1], there[2] + root[2]), bend)

    (right_elbow,), (left_elbow,) = angles("right_elbow"), angles("left_elbow")
    return Pose(
        {
            "head": put(0, 0, mul(upper, turned(nod, -look, tip))),
            "body": put(0, 0, upper),
            "r_arm": put(-5, 2, mul(upper, turned(-right[0], -right[2], right[1])), -right_elbow),
            "l_arm": put(5, 2, mul(upper, turned(-left[0], left[2], -left[1])), -left_elbow),
            "r_leg": placed((-1.9, HIPS, 0), turned(rx, 0, rz), right_knee),
            "l_leg": placed((1.9, HIPS, 0), turned(lx, 0, lz), left_knee),
        },
        (tuple(angles("right_fingers")), tuple(angles("left_fingers"))),
    )


def _reach(kick: float, out: float, bend: float) -> float:
    """How far below the hips a leg ends: at the foot, or at the knee of someone who kneels."""
    knee = 6 * math.cos(kick)
    foot = knee + 6 * math.cos(kick + bend)
    thick = 2 * min(1.0, abs(bend))
    return math.cos(out) * max(foot + thick * abs(math.sin(kick + bend)), 0.0 if bend == 0 else knee + thick)


# Sound: pieces of 640 samples, as the game has them


class Sound:
    """Packed pieces in a file, or samples in a file that still have to be packed. Short or long, nothing is kept in memory."""

    def __init__(self, path: Path, start: int = 0, packed: bool = True, own: bool = False) -> None:
        """own: the file is ours, and is deleted with this."""
        self.path, self.start, self.packed, self.own = path, start, packed, own
        size = max(0, path.stat().st_size - start)
        self.pieces = size // PIECE if packed else -(-size // (PACKET * 2))

    @property
    def seconds(self) -> float:
        return self.pieces * PACKET / RATE

    def raw(self, first: int, count: int) -> bytes:
        size = PIECE if self.packed else PACKET * 2
        with self.path.open("rb") as file:
            file.seek(self.start + first * size)
            return file.read(count * size)

    def samples(self, first: int, count: int) -> bytes:
        """16 bits each, lowest byte first."""
        data = self.raw(first, count)
        if not self.packed:
            return data
        return b"".join(calls.decode(data[at : at + PIECE]) for at in range(0, len(data) - PIECE + 1, PIECE))

    def gain(self) -> float:
        """So that nobody can shout at the others. As the game does it, from up to 100 pieces."""
        tries = min(self.pieces, 100)
        power = 0.0
        for i in range(tries):
            samples = _samples(self.samples(i * self.pieces // tries, 1))
            power += sum(s * s for s in samples) / max(1, len(samples))
        return min(1.0, LOUD / math.sqrt(power / max(1, tries) + 1))

    def close(self) -> None:
        if self.own:
            self.own = False
            self.path.unlink(missing_ok=True)


def _samples(data: bytes) -> "array.array[int]":
    out = array.array("h")
    out.frombytes(data[: len(data) // 2 * 2])
    if sys.byteorder == "big":
        out.byteswap()
    return out


def _packed(sound: Sound, told: Callable[[float], None]) -> Iterator[bytes]:
    if sound.packed:
        for at in range(0, sound.pieces, 200):
            yield sound.raw(at, min(200, sound.pieces - at))
        return
    encoder = calls.Encoder()
    for at in range(0, sound.pieces, 25):
        data = sound.raw(at, 25)
        for i in range(0, len(data), PACKET * 2):
            yield encoder.encode(_samples(data[i : i + PACKET * 2].ljust(PACKET * 2, b"\0")))
        told(at / sound.pieces)


# The emotes of a game


class Added(NamedTuple):
    path: Path
    name: str
    seconds: float  # of sound


def open_added(path: Path) -> Tuple[str, Optional[Sound]]:
    """The text and the sound of one that is in the game."""
    with path.open("rb") as file:
        start = file.read(8)
        if len(start) < 8 or int.from_bytes(start[:4], "big") != MAGIC:
            raise Problem("That is not an emote")
        size = int.from_bytes(start[4:], "big")
        rest = path.stat().st_size - 8 - size
        if size > MOST_TEXT or rest < 0 or rest % PIECE:
            raise Problem("That emote is damaged")
        text = file.read(size).decode("utf-8", "replace")
    return text, Sound(path, 8 + size) if rest else None


def added(game: Path) -> List[Added]:
    """Those in this game folder, oldest first."""
    out = []
    for path in sorted((game / FOLDER).glob("*" + ADDED_END), key=lambda p: p.stat().st_mtime):
        try:
            text, sound = open_added(path)
            out.append(Added(path, Emote.read(text).name, sound.seconds if sound else 0))
        except (OSError, Problem):
            continue
    return out


def add(game: Path, text: str, sound: Optional[Sound], told: Callable[[float], None] = lambda part: None, instead: Optional[Path] = None) -> Path:
    """Puts an emote where the game looks for them. Its name comes from what is in it, so the same one is never there twice.
    instead: the one that goes away for it."""
    Emote.read(text)
    folder = game / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    if len([p for p in folder.glob("*" + ADDED_END) if p != instead]) >= MOST_ADDED:
        raise Problem(f"The game has {MOST_ADDED} of them. Delete one first")
    data = text.encode("utf-8")
    digest = hashlib.sha256()
    handle, name = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            for part in _parts(data, sound, told):
                digest.update(part)
                file.write(part)
        letters = "".join(chr(97 + (b >> 4)) + chr(97 + (b & 15)) for b in digest.digest()[:10])
        path = folder / f"my_{letters}{ADDED_END}"
        os.chmod(name, 0o644)
        os.replace(name, path)
        if instead is not None and instead != path and instead.parent == folder:
            instead.unlink(missing_ok=True)
        return path
    finally:
        Path(name).unlink(missing_ok=True)


def _parts(text: bytes, sound: Optional[Sound], told: Callable[[float], None]) -> Iterator[bytes]:
    yield struct.pack(">II", MAGIC, len(text)) + text
    if sound is not None:
        yield from _packed(sound, told)
