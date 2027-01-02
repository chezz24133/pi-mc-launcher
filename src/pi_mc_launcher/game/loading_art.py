"""The loading animations, drawn as boxes and parts of one picture. The same as in client/src/dev/piclient/LoadingArt.java:
tests/unit/test_loading_art.py compares both.

All places are those of a drawing that is 640 wide and 360 high. Everything follows from two numbers: the time, and how far
loading is. So a game that loads slowly shows the same as a fast one, only later.
"""

from __future__ import annotations

from math import ceil, cos, floor, hypot, pi, sin, sqrt
from pathlib import Path
from typing import Callable, Dict, List, Tuple

# (u, v, width, height) in the picture, then the corner and the two sides of where it goes, then the color
Quad = Callable[[int, int, int, int, float, float, float, float, float, float, int], None]

# By name: what it is called in the settings, and a word about it
STYLES: Dict[str, Tuple[str, str]] = {
    "classic": ("Spin and bounce", "The logo spins fast and swings back"),
    "bounce": ("Bounce", "The block jumps, and fills your hotbar"),
    "build": ("Build", "27 blocks fall into place"),
    "fill": ("Fill", "The logo fills up with color"),
    "orbit": ("Orbit", "Eight small blocks fly around it"),
    "twist": ("Twist", "Three layers that turn like a puzzle"),
    "roll": ("Roll", "The block rolls along and leaves grass behind"),
    "pixels": ("Pixels", "Flying pixels become the logo"),
    "spin": ("Spin", "The block turns in 3D"),
    "ring": ("Ring", "A ring of squares closes around it"),
    "wave": ("Wave", "Nine blocks jump in a wave"),
    "mine": ("Mine", "Cracks grow until the block breaks"),
    "day": ("Day and night", "Sun, moon and stars pass over it"),
}
WIDE, HIGH, PAD = 2048, 1024, 8  # of the picture, and what is empty around each part
PARTS: Dict[str, Tuple[int, int, int, int]] = {
    "logo": (0, 0, 528, 528),
    "grey": (528, 0, 528, 528),
    "dim": (1056, 0, 272, 272),
    "face": (1328, 0, 272, 272),
    "disc": (1600, 0, 272, 272),
    "white": (1880, 8, 16, 16),
    "side": (1056, 272, 272, 272),
    "slab": (1328, 272, 272, 272),
    "top": (1600, 272, 272, 272),
    "title": (0, 528, 624, 136),
    "mark": (624, 544, 272, 272),
    "pink": (896, 544, 272, 316),
    "green": (1168, 544, 272, 316),
    "front": (1440, 544, 272, 272),
}
DIGITS = (0b1110111, 0, 0b1011101, 0b1011011, 0b0111010, 0b1101011, 0b1101111, 0b1010010, 0b1111111, 0b1111011)
BARS = ((0, 0, 36, 11), (0, 0, 12, 30), (24, 0, 36, 30), (0, 19, 36, 30), (0, 19, 12, 49), (24, 19, 36, 49), (0, 38, 36, 49))
EDGE, GREEN, GRASS, PINK, WINE, ROSE = 0xFF1B1F2A, 0xFF4CC262, 0xFF37994A, 0xFFC2185B, 0xFF8E1246, 0xFFD93A78
EMPTY, BLACK, SHADE, WHITE = 0xFF373B48, 0xFF090909, 0xFF0C0C0C, 0xFFFFFFFF


def choice_file(root: Path) -> Path:
    """Which one is chosen. The game reads and writes it too, so the launcher and all profiles show the same."""
    return root / "pi-client" / "loading.txt"


def chosen(root: Path) -> str:
    try:
        name = choice_file(root).read_text(encoding="utf-8").strip().lower()
    except (OSError, ValueError):
        return "classic"
    return name if name in STYLES else "classic"


def choose(root: Path, name: str) -> None:
    file = choice_file(root)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(name, encoding="utf-8")


def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def smooth(x: float) -> float:
    x = clamp(x)
    return x * x * (3 - 2 * x)


def chance(n: int) -> float:
    """From 0 to 1. Always the same for the same number."""
    h = n * 2654435761 & 0xFFFFFFFF
    h ^= h >> 15
    h = h * 2246822519 & 0xFFFFFFFF
    h ^= h >> 13
    return h / 4294967296.0


def turn(now: float) -> float:
    """How far the logo of the classic one has turned, in degrees. The same as in Loading.java."""
    since = now % 1.86
    part = min(1.0, since / 0.7)
    degrees = 720 * part * part
    since -= 0.7
    for long, back in ((0.42, 55), (0.3, 28), (0.2, 12), (0.12, 4)):
        at = max(0.0, min(1.0, since / long))
        degrees -= 4 * back * at * (1 - at)
        since -= long
    return degrees


def mix(a: int, b: int, part: float) -> int:
    color = 0
    for shift in (24, 16, 8, 0):
        x, y = a >> shift & 255, b >> shift & 255
        color |= floor(x + (y - x) * part + 0.5) << shift
    return color


def fade(color: int, seen: float) -> int:
    return floor((color >> 24 & 255) * clamp(seen) + 0.5) << 24 | color & 0xFFFFFF


def logo_color(x: float, y: float) -> int:
    """Of the logo, which is 128 wide and high, or 0 beside it."""
    d = abs(x - 64)
    if d > 48 or y < 8 + d * 26 / 48 or y > 120 - d * 26 / 48:
        return 0
    if d > 40 or y < 16 + d * 0.55 or y > 110 - d * 0.55:
        return EDGE
    deep = y - 60 + d * 0.55
    if deep <= 0:
        return WHITE if x >= 55 and abs(y - 38) <= (73 - x) / 2 else GREEN
    grass = deep < (12, 18, 12, 17, 17)[int(d / 10)]
    return (GRASS if x < 64 else 0xFF2A7A3A) if grass else PINK if x < 64 else WINE


class Art:
    """left to right, top to bottom: what can be seen, which is more than the drawing if the window has another shape."""

    def __init__(self, quad: Quad, left: float = 0, top: float = 0, right: float = 640, bottom: float = 360) -> None:
        self.quad, self.left, self.top, self.right, self.bottom = quad, left, top, right, bottom
        self.words = True

    # What it is made of

    def part(self, name: str, x: float, y: float, ux: float, uy: float, vx: float, vy: float, color: int = WHITE) -> None:
        """A corner and the two sides from there. Its soft edge lies around that."""
        u, v, w, h = PARTS[name]
        a, b = PAD / (w - 2 * PAD), PAD / (h - 2 * PAD)
        self.quad(u, v, w, h, x - a * ux - b * vx, y - a * uy - b * vy, ux * (1 + 2 * a), uy * (1 + 2 * a), vx * (1 + 2 * b), vy * (1 + 2 * b), color)

    def picture(self, name: str, x: float, y: float, w: float, h: float, color: int = WHITE) -> None:
        self.part(name, x, y, w, 0, 0, h, color)

    def box(self, x: float, y: float, w: float, h: float, color: int) -> None:
        self.quad(1886, 14, 1, 1, x, y, w, 0, 0, h, color)

    def square(self, x: float, y: float, size: float, angle: float, color: int) -> None:
        """Around its middle."""
        a, b = cos(angle) * size, sin(angle) * size
        self.part("face", x - (a - b) / 2, y - (a + b) / 2, a, b, -b, a, color)

    def logo(self, name: str, x: float, y: float, scale: float, color: int = WHITE, wide: float = 1, high: float = 1) -> None:
        """Around the middle of the block. scale: 1 for the size of the drawing, in which it is 80 wide."""
        self.picture(name, x - 64 * scale * wide, y - 63 * scale * high, 128 * scale * wide, 128 * scale * high, color)

    def shadow(self, x: float, y: float, rx: float, ry: float, seen: float = 1) -> None:
        self.picture("disc", x - rx, y - ry, 2 * rx, 2 * ry, fade(SHADE, seen))

    def title(self, y: float, scale: float = 1) -> None:
        if self.words:
            self.picture("title", 320 - 67.5 * scale, y - 2.2 * scale, 135 * scale, 26.7 * scale)

    def percent(self, y: float, progress: float) -> None:
        if not self.words:
            return
        digits = str(floor(progress * 100 + 0.5))
        s = 0.45
        x = 320 - (38 + sum(16 if c == "1" else 40 for c in digits)) // 2 * s
        for c in digits:
            if c == "1":
                self.box(x, y, 12 * s, 49 * s, WHITE)
            for i, (x1, y1, x2, y2) in enumerate(BARS):
                if DIGITS[int(c)] >> 6 - i & 1:
                    self.box(x + x1 * s, y + y1 * s, (x2 - x1) * s, (y2 - y1) * s, WHITE)
            x += (16 if c == "1" else 40) * s
        for dx, dy in ((0, 0), (21, 33)):
            for x1, y1, w, h in ((0, 0, 16, 5), (0, 11, 16, 5), (0, 5, 5, 6), (11, 5, 5, 6)):
                self.box(x + (dx + x1) * s, y + (dy + y1) * s, w * s, h * s, WHITE)
        for i in range(6):
            self.box(x + (26 - i * 5) * s, y + i * 8 * s, 11 * s, (9 if i == 5 else 8) * s, WHITE)

    def solid(self, x: float, y: float, radius: float, high: float, angle: float, side: str, top: str, dim: bool = False, edge: float = 0) -> None:
        """A block that has turned. (x, y): the middle of its upper side. radius: from there to its corners."""
        tilt = 0.55
        quarter = floor(angle / (pi / 2) + 0.5)
        turned = angle - (quarter + 1) * pi / 2
        corners = [(x + radius * cos(turned + k * pi / 2), y + radius * tilt * sin(turned + k * pi / 2)) for k in range(4)]
        back, right, front, left = corners
        if edge:
            self._around([back, right, (right[0], right[1] + high), (front[0], front[1] + high), (left[0], left[1] + high), left], edge)
        for a, b in ((left, front), (front, right)):
            light = clamp((b[1] - a[1]) / (2 * radius * tilt) * 0.95 + 0.52)  # the left one is brighter
            shade = mix(0xFFBBBBBB, WHITE, light)
            if dim:
                shade = mix(0xFF353945, 0xFF383C4B, light)
            self.part("face" if dim else side, a[0], a[1], b[0] - a[0], b[1] - a[1], 0, high, shade if dim or side != "face" else mix(WINE, PINK, light))
        # The mark on it turns along
        first = corners[quarter % 4]
        after = corners[(quarter + 1) % 4]
        before = corners[(quarter + 3) % 4]
        shade = 0xFF3D4250 if dim else ROSE if top == "face" else GREEN if top == "grass" else WHITE
        self.part("face" if dim or top == "grass" else top, first[0], first[1], after[0] - first[0], after[1] - first[1], before[0] - first[0], before[1] - first[1], shade)

    def _around(self, hull: List[Tuple[float, float]], edge: float) -> None:
        """The outline of a block: its own shape, but larger. hull: its corners, to the right around it."""
        lines = []
        for i in range(6):
            (x1, y1), (x2, y2) = hull[i], hull[(i + 1) % 6]
            dx, dy = x2 - x1, y2 - y1
            long = hypot(dx, dy)
            nx, ny = dy / long, -dx / long
            lines.append((nx, ny, nx * x1 + ny * y1 + edge))
        out = []
        for i in range(6):
            (a, b, c), (d, e, f) = lines[i - 1], lines[i]
            by = a * e - b * d
            out.append((hull[i][0], hull[i][1]) if abs(by) < 1e-6 else ((c * e - b * f) / by, (a * f - c * d) / by))
        for i in (1, 3, 5):  # three of these fill it
            (x1, y1), (x2, y2), (x3, y3) = out[i - 1], out[i], out[(i + 1) % 6]
            self.part("face", x2, y2, x1 - x2, y1 - y2, x3 - x2, y3 - y2, EDGE)

    # The animations. t: seconds since it began. p: how far loading is. done: seconds since that is over

    def draw(self, style: str, t: float, p: float, done: float = 0) -> None:
        getattr(self, "_" + style)(t, p, done)

    def _bounce(self, t: float, p: float, _done: float) -> None:
        part = t % 1
        high = 4 * part * (1 - part)
        flat = clamp(1 - high / 0.2)
        flat *= flat
        self.shadow(320, 165.5, 67 - 26 * high, 20 - 7.5 * high)
        squeezed = 1 - 0.2 * flat
        self.logo("logo", 320, 163 - 67 * high - 43 * squeezed, 0.92, WHITE, 1 + 0.16 * flat, squeezed)
        self.title(193)
        if self.words:
            for i in range(10):
                x = 115.7 + i * 40.9
                full = clamp((p * 10 - i - 0.8) * 5)
                self.box(x, 275.5, 39, 39, BLACK)
                self.box(x + 2, 277.5, 35, 35, mix(EMPTY, 0xFF495160, 1 if full > 0 else 0))
                if full > 0:
                    size = full + 0.5 * sin(full * pi)
                    self.solid(x + 19.5, 295 - 7 * size, 11.3 * size, 14 * size, 0, "side", "top")

    def _build(self, _t: float, p: float, done: float) -> None:
        self.shadow(320, 178, 84, 25, 1 - clamp((done - 0.4) / 0.2))
        whole = clamp((done - 0.4) / 0.2)
        if whole < 1:
            for i in range(27):
                fall = clamp((p - i / 27 * 0.86) / 0.13)
                if fall <= 0:
                    break
                level, a, b = i // 9, i // 3 % 3, i % 3
                x, y = 320 + (a - b) * 21.67, 124.5 - level * 27 + (a + b) * 11.92 - 170 * (1 - fall * fall)
                self.picture("green" if level == 2 else "pink", x - 21.67, y - 17.8, 43.34, 50.84, fade(WHITE, clamp(fall * 5)))
        drop = clamp(done / 0.15)
        if done > 0 and whole < 1:
            self.picture("mark", 303.5, 73.5 - 110 * (1 - drop * drop), 31, 32)
        if whole > 0:
            self.logo("logo", 320, 129, 1.625 * (1 + 0.07 * sin(clamp((done - 0.4) / 0.4) * pi)), fade(WHITE, whole))
        since = (done - 0.15) / 0.5
        if 0 < since < 1:
            for i in range(40):
                way, far = i * 2 * pi / 40 + chance(i), 35 + 95 * sqrt(since) * (0.6 + 0.6 * chance(i + 50))
                size = 8 * (1 - since) * (0.5 + chance(i + 90))
                shade = (WHITE, 0xFFD8D8D8, GREEN)[i % 3]
                self.box(320 + far * cos(way) - size / 2, 88 + far * 0.55 * sin(way) + 40 * since * since - size / 2, size, size, shade)
        self.title(223)
        self.percent(271, p)

    def _fill(self, t: float, p: float, _done: float) -> None:
        scale, y0 = 1.5125, 109.75 - 63 * 1.5125
        self.logo("grey", 320, 109.75, scale)

        def level(x: float) -> float:
            return 193 - 176 * p + 4 * sin(x * 0.075 + t * 5) + 2 * sin(x * 0.13 - t * 3.3)

        step = 1.5125  # 4 dots of the picture
        for i in range(96):
            x = 247.4 + i * step
            d = abs(i + 0.5 - 48)
            top, bottom = y0 + (8 + d * 26 / 48) * scale, y0 + (120 - d * 26 / 48) * scale
            y = level(x + step / 2)
            row = max(0, min(512, ceil((y - y0) / scale * 4)))
            if row < 480:
                self.quad(PAD + 64 + i * 4, PAD + row, 8, 512 - row, x, y0 + row * scale / 4, 2 * step, 0, 0, (512 - row) * scale / 4, WHITE)
            if top < y < bottom:
                before, after = level(x), level(x + step)
                self.quad(1886, 14, 1, 1, x, before - 1.4, step, after - before, 0, 2.8, WHITE)
        self.title(219)
        self.percent(271, p)

    def _orbit(self, t: float, p: float, _done: float) -> None:
        lit = p * 8
        small = []
        for i in range(8):
            way = (t + i * 0.5) * pi / 2
            deep = sin(way)
            small.append((deep, 320 + 148 * cos(way), 98 + 40 * deep, i))
        small.sort(key=lambda s: (s[0], s[3]))
        middle = False
        for deep, x, y, i in [*small, (2.0, 0, 0, 0)]:
            if deep > 0 and not middle:
                middle = True
                self.logo("logo", 320, 96 + 2.5 * sin(t * pi), 0.92)
            if deep < 2:
                size = 11 + 3 * deep
                self.solid(x, y - size * 0.63, size, size * 1.25, t * pi, "side", "grass", lit < i + 1, size * 0.2)
        self.title(197)
        self.percent(245, p)
        if self.words:
            self.box(186.5, 293, 267, 6, EMPTY)
            self.box(186.5, 293, 267 * p, 6, PINK)

    def _twist(self, t: float, p: float, _done: float) -> None:
        self.shadow(320, 166.5, 76, 22.5)
        turn, part = floor(t), t % 1
        apart = 5.5 * (smooth(part / 0.35) - smooth((part - 0.8) / 0.2))
        for i, (begin, long) in enumerate(((0.12, 0.35), (0.18, 0.35), (0.46, 0.35))):
            angle = (turn + smooth((part - begin) / long)) * pi / 2
            top = 73.65 + 17.9 * (2 - i) + apart * 2 * (1 - i)
            self.solid(320, top, 43, 17.9, angle, "slab" if i == 2 else "face", "top" if i == 2 else "face", False, 9.5)
        self.title(197)
        self.percent(245, p)
        if self.words:
            for i, color in enumerate((WINE, PINK, GREEN)):
                self.box(98 + i * 148, 293, 142, 14, EDGE)
                self.box(98 + i * 148, 293, 142 * clamp(p * 3 - i), 14, color)

    def _roll(self, _t: float, p: float, _done: float) -> None:
        tile = min(10, floor(p * 11))
        over = smooth((p * 11 - tile - 0.35) / 0.65) if tile < 10 else 0.0
        for i in range(11):
            x = 37 + i * 51.5
            self.box(x, 285, 51.5, 32, EDGE)
            if i > tile:
                self.box(x + 0.6, 285.6, 50.3, 30.8, 0xFF242834)
                continue
            self.box(x + 0.6, 285.6, 50.3, 30.8, PINK)
            for k, deep in enumerate((10.4, 6.9, 11.2, 6.9)):
                self.box(x + 0.6 + k * 12.575, 285.6, 12.575, deep, GRASS)
            self.box(x + 0.6, 285.6, 50.3, 3.4, GREEN)
        # Around the corner on which it rolls
        angle = over * pi / 2
        x, y = 37 + (tile + 1) * 51.5, 285.0
        c, s = cos(angle) * 51.5, sin(angle) * 51.5
        corners = [(x - c + s, y - s - c), (x + s, y - c), (x, y), (x - c, y - s)]
        a, b, d = corners[tile % 4], corners[(tile + 1) % 4], corners[(tile + 3) % 4]
        self.part("front", a[0], a[1], b[0] - a[0], b[1] - a[1], d[0] - a[0], d[1] - a[1])
        self.title(70, 1.5)
        self.percent(133, p)

    def _pixels(self, t: float, p: float, _done: float) -> None:
        size = 5.08
        left, top = 320 - 20 * size, 108.5 - 63 / 128 * 40 * size
        for row in range(40):
            run, color = 0, 0  # those side by side that have the same color are one box
            for col in range(41):
                shade = logo_color((col + 0.5) * 3.2, (row + 0.5) * 3.2) if col < 40 else 0
                n = row * 40 + col
                there = 0.0
                if shade:
                    begin = 0.03 + 0.45 * (1 - row / 40) + 0.24 * chance(n)
                    there = clamp((p - begin) / 0.26)
                if run and (there < 1 or shade != color):
                    self.box(left + (col - run) * size, top + row * size, run * size, size, color)
                    run = 0
                if there >= 1:
                    run, color = run + 1, shade
                elif there > 0:
                    away = (1 - there) * (1 - there)
                    way, far = chance(n + 5000) * 2 * pi + away * 1.2, away * (100 + 300 * chance(n + 9000))
                    w = size * (0.55 + 0.45 * there)
                    x, y = left + (col + 0.5) * size + far * cos(way), top + (row + 0.5) * size + far * 0.8 * sin(way) + 2 * away * sin(t * 4 + n)
                    self.box(x - w / 2, y - w / 2, w, w, fade(shade, there * 2.5))
        self.title(220)
        self.percent(271, p)

    def _spin(self, t: float, p: float, _done: float) -> None:
        up = sin(t * pi)
        self.shadow(320, 171, 61 + up, 19)
        self.solid(320, 73.5 - 3 * up, 41, 51.5, t * pi, "side", "top", False, 8.5)
        self.title(197)
        self.percent(245, p)
        if self.words:
            for i in range(20):
                x, full = 120.3 + i * 19.9, clamp(p * 20 - i)
                self.box(x, 290.7, 17.6, 14, BLACK)
                self.box(x + 1.8, 292.5, 14, 10.4, EMPTY)
                self.box(x + 1.8, 292.5, 14 * full, 7, GREEN)
                self.box(x + 1.8, 299.5, 14 * full, 3.4, GRASS)

    def _ring(self, t: float, p: float, _done: float) -> None:
        self.logo("logo", 320, 126, 0.973 * (1 + 0.02 * sin(t * pi)))
        # In the launcher's window it runs around, as nobody knows how far it is
        head = p * 28
        for turn in (0, 1):  # those at the head are larger, and lie on top
            for i in range(28):
                near = clamp(1 - abs(i + 0.5 - head) / 1.8) * clamp((1 - p) * 20)
                if (near > 0) == (turn == 1):
                    way = i * 2 * pi / 28 - pi / 2
                    color = mix(PINK, GREEN, i / 28) if i < head else 0xFF343844
                    self.square(320 + 95.5 * cos(way), 126.5 + 95.5 * sin(way), 14.5 * (1 + 0.45 * near), way, mix(color, 0xFFD8D8D8, 0.75 * near))
        self.title(248)
        self.percent(293, p)

    def _wave(self, t: float, p: float, _done: float) -> None:
        for i in range(9):
            d = (i - (9 * (t % 1) - 2.5) + 4.5) % 9 - 4.5
            high = max(0.0, cos(pi * d / 5))
            x = 74.7 + i * 61.33
            self.shadow(x, 165.5, 26 - 7 * high, 7.5 - 1.5 * high)
            lit = clamp(p * 9 - i)
            if lit < 1:
                self.logo("dim", x, 140.8 - 50 * high, 0.43)
            if lit > 0:
                self.logo("logo", x, 140.8 - 50 * high, 0.43, fade(WHITE, lit))
        self.title(211)
        self.percent(262, p)

    def _mine(self, t: float, p: float, done: float) -> None:
        self.shadow(320, 179.5, 78, 22.5)
        if done <= 0:
            hit = clamp(1 - t % 0.333 / 0.12)
            x, y = 320 + 1.6 * hit * sin(t * 90), 110.5
            self.logo("logo", x, y, 1.163)
            self._cracks(x, y, 1.163, p)
            for i in range(5):  # what each hit breaks off
                n = floor(t / 0.333) * 5 + i
                since = t % 0.333
                fx = x + (chance(n) - 0.5) * 70 + (chance(n + 700) - 0.5) * 160 * since
                fy = y + (chance(n + 300) - 0.2) * 40 - 50 * since + 330 * since * since
                self.box(fx, fy, 5.5, 5.5, fade((GRASS, ROSE, PINK, GREEN, WINE)[i], (0.333 - since) * 8))
        else:
            for i in range(90):
                x, y = chance(i) - 0.5, chance(i + 100) - 0.5
                x, y = 320 + 80 * x + (x * 330 + 40 * (chance(i + 200) - 0.5)) * done, 105 + 85 * y + (y * 190 - 75) * done + 210 * done * done
                size = 9 + 11 * chance(i + 300)
                self.square(x, y, size * (1 - 0.4 * clamp(done)), chance(i + 400) * 6 + done * 6 * (chance(i + 500) - 0.5), (GREEN, PINK, GRASS, WINE, ROSE)[i % 5])
        self.title(215)
        self.percent(267, p)

    def _cracks(self, x: float, y: float, scale: float, p: float) -> None:
        """Dots in a grid on each side that wander away from its middle."""
        a, b, c = 40 * scale / 16, 22 * scale / 16, 50 * scale / 20
        for side in range(3):
            for arm in range(5):
                col, row = 8, 9
                way = arm * 2 * pi / 5 + chance(side * 10 + arm)
                for i in range(12):
                    n = side * 1000 + arm * 100 + i
                    if i + arm * 0.7 > p * 14 - 0.5:
                        break
                    if side == 0:  # the left one
                        self.quad(1886, 14, 1, 1, x + (col - 16) * a, y - 3 * scale + (col - 16) * b + row * c, a, b, 0, c, 0xE0120810)
                    elif side == 1:
                        self.quad(1886, 14, 1, 1, x + col * a, y - 3 * scale - col * b + row * c, a, -b, 0, c, 0xE0120810)
                    elif row < 16:
                        self.quad(1886, 14, 1, 1, x + (col - row) * a, y - 47 * scale + (col + row) * b, a, b, -a, b, 0xD010281C)
                    if chance(n) < 0.25 + 0.5 * cos(way) * cos(way):
                        col += 1 if cos(way) > 0 else -1
                    else:
                        row += 1 if sin(way) > 0 else -1
                    if not (0 <= col < 16 and 0 <= row < 20):
                        break
        self.part("mark", x - 9 * scale, y - 34 * scale, 18 * scale, 0, 0, 18 * scale)

    def _day(self, t: float, p: float, _done: float) -> None:
        now = t % 4
        night = smooth((now - 1.7) / 0.6) if now < 3 else 1 - smooth((now - 3.7) / 0.6)
        if now < 0.3:
            night = 1 - smooth((now + 0.3) / 0.6)
        wide = self.right - self.left
        self.box(self.left, self.top, wide, 240 - self.top, mix(0xFF68AAE4, 0xFF101128, night))
        dusk = 1 - abs(2 * night - 1)
        if dusk > 0:
            for i in range(5):
                self.box(self.left, 134 + i * 22, wide, 22 if i < 4 else 18, fade(0xFFFF7078, dusk * (i + 1) * 0.118))
        for i in range(70):
            size = 1.2 + floor(chance(i + 2000) * 2.6)
            color = fade(0xFFF0F0F0, night * night * (0.75 + 0.25 * sin(t * 3 + i)))
            if color >> 24:
                self.box(self.left + chance(i) * wide, self.top + chance(i + 1000) * (236 - self.top), size, size, color)
        for begin, color, inner in ((0, 0xFFFFDD57, 0xFFFFEC90), (2, 0xFFD9E6E5, 0xFFB5BDCA)):
            way = (t - begin) % 4 / 2 * pi
            if way < pi + 0.2 or way > 2 * pi - 0.2:
                x, y = 320 - 250 * cos(way), 251 - 207 * sin(way)
                self.box(x - 20, y - 20, 40, 40, color)
                self.box(x - 12, y - 12, 24, 24, inner)
        self.box(self.left, 240, wide, self.bottom - 240, mix(PINK, 0xFF5D1038, night))
        grass = mix(GRASS, 0xFF1F4A32, night)
        for i in range(floor(self.left / 26.67), ceil(self.right / 26.67)):
            begin, end = max(self.left, i * 26.67), min(self.right, (i + 1) * 26.67)
            self.box(begin, 247, end - begin, (11, 7, 15.5, 8)[i % 4], grass)
        self.box(self.left, 240, wide, 7, mix(GREEN, 0xFF285C3C, night))
        self.logo("logo", 320, 196, 1.125)
        self.title(277)
        if self.words:
            self.box(186.5, 315, 267, 10.7, EDGE)
            self.box(186.5, 315, 267 * p, 10.7, WHITE)
