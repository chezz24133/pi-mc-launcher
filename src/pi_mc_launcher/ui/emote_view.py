"""A player that does an emote, drawn with Cairo: bent elbows and knees, and every finger, as Joint.java and Hand.java have them."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from ..content.emotes import Matrix, Placed, Point, Pose, Values, move, mul, pose, turned  # noqa: E402
from .skin3d import build_player_faces  # noqa: E402

ELBOW, KNEE = 4.0, 6.0
WRIST, KNUCKLES = 7.1, 8.5
FINGERS = (2.7, 3.0, 2.8, 2.3)
TIP = KNUCKLES + 3
SHARPEST = 1.42  # the outside of a tight elbow
SAME: Matrix = (1, 0, 0, 0, 1, 0, 0, 0, 1)
# Where the parts of skin3d have their own 0, in the game's directions
PIVOTS: Dict[str, Point] = {"head": (0, 0, 0), "body": (0, 0, 0), "r_arm": (-5, 2, 0), "l_arm": (5, 2, 0), "r_leg": (-2, 12, 0), "l_leg": (2, 12, 0)}
LIGHT = (-0.25, 0.55, 0.8)  # the way it shines


class Skin(NamedTuple):
    surface: cairo.ImageSurface
    wide: float
    high: float


class Quad(NamedTuple):
    """Four corners, and the part of the skin between them: top left, top right, bottom left, bottom right."""

    at: Tuple[Point, Point, Point, Point]
    skin: Skin
    left: float
    top: float
    right: float
    bottom: float
    outer: bool


class Side(NamedTuple):
    """One side of a straight box of the player."""

    quad: Quad
    along: int  # the direction it faces: 0, 1 or 2
    far: bool


class Box(NamedTuple):
    """What a piece needs to be put in the right order: its middle, its directions, and half its size."""

    middle: Point
    turn: Matrix
    half: Point


class Piece(NamedTuple):
    box: Box
    quads: List[Quad]
    sort: bool  # made of several boxes


def _between(a: Point, b: Point, part: float) -> Point:
    return a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part, a[2] + (b[2] - a[2]) * part


def _bend(p: Point, sin: float, cos: float, turn: float, joint: float) -> Point:
    """Joint.move: where a point of the straight arm or leg goes."""
    x, y, z = p
    y -= joint
    if y < -1e-3:
        return p
    if y <= 1e-3:  # on the cut, which is halfway between both
        wide = min(SHARPEST, 1 / math.cos(turn / 2)) * z
        return x, joint - math.sin(turn / 2) * wide, math.cos(turn / 2) * wide
    return x, joint + cos * y - sin * z, sin * y + cos * z


class Player:
    """The boxes of one skin."""

    def __init__(self, skin: Optional[Path] = None, slim: bool = False) -> None:
        faces, _cape = build_player_faces(skin, None, slim)
        self.sides: Dict[str, List[Side]] = {part: [] for part in PIVOTS}
        for face in faces:
            pivot = PIVOTS[face.part]
            corners = tuple((x - pivot[0], 12 - y - pivot[1], -z - pivot[2]) for x, y, z in (face.p00, face.p10, face.p01, face.p11))
            normal = (face.normal[0], -face.normal[1], -face.normal[2])
            along = next(i for i in range(3) if abs(normal[i]) > 0.5)
            skinned = Skin(face.surface, face.tex_w, face.tex_h)
            self.sides[face.part].append(Side(Quad(corners, skinned, 0, 0, face.tex_w, face.tex_h, face.is_outer), along, normal[along] > 0))  # type: ignore[arg-type]
        self._bent: Dict[Tuple[str, float], List[List[Quad]]] = {}
        self._hands: Dict[Tuple[str, Tuple[float, ...], float], List[Quad]] = {}

    def pieces(self, stands: Pose) -> List[Piece]:
        """Everything there is to draw, in the directions of the game."""
        out = []
        for part, placed in stands.parts.items():
            if part in ("head", "body"):
                box = Box((0, -4, 0), SAME, (4, 4, 4)) if part == "head" else Box((0, 6, 0), SAME, (4, 6, 2))
                out.append(self._placed(placed, box, [side.quad for side in self.sides[part]]))
                continue
            arm = part.endswith("arm")
            joint = ELBOW if arm else KNEE
            upper, lower = self._limb(part, placed.bend, joint, WRIST if arm else None)
            xs = [p[0] for side in self.sides[part] if not side.quad.outer for p in side.quad.at]
            middle, half = (min(xs) + max(xs)) / 2, (max(xs) - min(xs)) / 2
            top, end = (-2, WRIST) if arm else (0, 12)
            turn = turned(placed.bend, 0, 0)

            def below(a: float, b: float, wide: float = half) -> Box:
                there = move(turn, (middle, (a + b) / 2 - joint, 0))  # noqa: B023
                return Box((there[0], there[1] + joint, there[2]), turn, (wide, (b - a) / 2, 2))  # noqa: B023

            out.append(self._placed(placed, Box((middle, (top + joint) / 2, 0), SAME, (half, (joint - top) / 2, 2)), upper))
            out.append(self._placed(placed, below(joint, end), lower))
            if arm:
                hand = self._hand(part, stands.hands[part == "l_arm"], placed.bend)
                out.append(self._placed(placed, below(WRIST, TIP, half + 0.5), hand, True))
        return out

    @staticmethod
    def _placed(placed: Placed, box: Box, quads: List[Quad], sort: bool = False) -> Piece:
        turn, at, _bend_ = placed

        def go(p: Point) -> Point:
            x, y, z = move(turn, p)
            return x + at[0], y + at[1], z + at[2]

        moved = [Quad((go(q.at[0]), go(q.at[1]), go(q.at[2]), go(q.at[3])), *q[1:]) for q in quads]
        return Piece(Box(go(box.middle), mul(turn, box.turn), box.half), moved, sort)

    def _limb(self, part: str, bend: float, joint: float, end: Optional[float]) -> List[List[Quad]]:
        """The upper and the lower half. end: where the hand begins."""
        key = part, round(bend, 3)
        if key in self._bent:
            return self._bent[key]
        sin, cos = math.sin(bend), math.cos(bend)
        halves: List[List[Quad]] = [[], []]
        for quad, along, far in self.sides[part]:
            if along == 1:
                at = quad.at if not far or end is None else tuple((x, end, z) for x, _y, z in quad.at)
                halves[far].append(quad._replace(at=tuple(_bend(p, sin, cos, bend, joint) for p in at)))  # type: ignore[arg-type]
                continue
            a, b, c, d = quad.at
            top, bottom = a[1], c[1]
            for lower, (start, stop) in enumerate(((top, joint), (joint, end if end is not None else bottom))):
                first, last = (start - top) / (bottom - top), (stop - top) / (bottom - top)
                four = _between(a, c, first), _between(b, d, first), _between(a, c, last), _between(b, d, last)
                moved = tuple(_bend(p, sin, cos, bend, joint) for p in four)
                halves[lower].append(quad._replace(at=moved, top=first * quad.skin.high, bottom=last * quad.skin.high))  # type: ignore[arg-type]
        if len(self._bent) > 400:
            self._bent.clear()
        self._bent[key] = halves
        return halves

    def _hand(self, part: str, bent: Tuple[float, ...], turn: float) -> List[Quad]:
        """Hand.fingers: a palm, four fingers of two pieces each, and a thumb."""
        key = part, tuple(round(v, 2) for v in bent), round(turn, 3)
        if key in self._hands:
            return self._hands[key]
        right = part == "r_arm"
        inner = 1 if right else -1
        quads: List[Quad] = []
        for outer in (False, True):
            sides = {(s.along, s.far): s.quad for s in self.sides[part] if s.quad.outer == outer}
            if not sides:
                continue
            every = [p for s in self.sides[part] if not s.quad.outer for p in s.quad.at]
            low = tuple(min(p[i] for p in every) for i in range(3))
            high = tuple(max(p[i] for p in every) for i in range(3))
            more = 0.1 if outer else 0.0
            outside = low[0] if right else high[0]
            wide = high[0] - low[0]
            thick = wide / 2

            def box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, m: Matrix, around: Point, m2: Matrix = SAME, around2: Point = (0, 0, 0)) -> None:
                lo = (min(x0, x1) - more, y0 - more, z0 - more)  # noqa: B023
                hi = (max(x0, x1) + more, y1 + more, z1 + more)  # noqa: B023
                for (along, far), side in sides.items():  # noqa: B023
                    corners, places = [], []
                    for corner in side.at:
                        p = tuple(hi[i] if corner[i] > (low[i] + high[i]) / 2 else lo[i] for i in range(3))  # noqa: B023
                        places.append(self._skin(side, along, p, low, high))  # type: ignore[arg-type]  # noqa: B023
                        for n, c in ((m2, around2), (m, around)):
                            if n is not SAME:
                                q = move(n, (p[0] - c[0], p[1] - c[1], p[2] - c[2]))
                                p = (q[0] + c[0], q[1] + c[1], q[2] + c[2])
                        x, y, z = move(lower, (p[0], p[1] - ELBOW, p[2]))
                        corners.append((x, y + ELBOW, z))
                    (left, top), (end, _), (_, bottom), _ = places
                    quads.append(Quad(tuple(corners), side.skin, left, top, end, bottom, side.outer))  # type: ignore[arg-type]

            lower = turned(turn, 0, 0)
            box(outside, outside + inner * thick, WRIST, KNUCKLES, -2, 2, SAME, (0, 0, 0))
            middle = outside + inner * (thick / 2 + 0.1)
            half = min(0.8, thick / 2 - 0.1)
            for i, long in enumerate(FINGERS):
                front, joint = -2 + i, KNUCKLES + long / 2
                aside = (i - 1.5) * bent[5] * max(0, 1 - abs(bent[i + 1]))
                curl = turned(0, 0, -inner * bent[i + 1])
                first = mul(turned(aside, 0, 0), curl)
                knuckle = (middle, KNUCKLES, front + 0.5)
                box(middle - half, middle + half, KNUCKLES - 0.3, joint + 0.3, front + 0.07, front + 0.93, first, knuckle)
                box(middle - half + 0.03, middle + half - 0.03, joint - 0.3, KNUCKLES + long, front + 0.1, front + 0.9, first, knuckle, curl, (middle, joint, 0))
            x = outside + inner * (thick - 0.1 + min(1, max(0, bent[0]) / 1.5) * wide * 0.32)
            away = 0.85 - (1.5 * bent[0] if bent[0] > 0 else bent[0])
            box(x - 0.6, x + 0.6, WRIST, WRIST + 3.2, -2.05, -0.95, turned(-away, 0, 0), (x, WRIST + 0.6, -1.5))
        if len(self._hands) > 200:
            self._hands.clear()
        self._hands[key] = quads
        return quads

    @staticmethod
    def _skin(side: Quad, along: int, p: Point, low: Point, high: Point) -> Tuple[float, float]:
        """Where on the skin a point of the hand is. The hand is a pixel longer than the arm was, so its skin is stretched a little."""
        want = [p[0], WRIST + (p[1] - WRIST) * (10 - WRIST) / (TIP - WRIST), p[2]]
        a, b, c, _d = side.at
        out = []
        for to, size in ((b, side.skin.wide), (c, side.skin.high)):
            other = max((i for i in range(3) if i != along), key=lambda i: abs(to[i] - a[i]))
            at = max(low[other], min(high[other], want[other]))
            out.append(max(0.0, min(1.0, (at - a[other]) / (to[other] - a[other]))) * size)
        return out[0], out[1]


def _ahead(a: Box, b: Box, eye: Point) -> float:
    """More than 0 if b is in front of a for this eye, less if it is behind. Two boxes that don't touch have a plane between them."""
    gap = b.middle[0] - a.middle[0], b.middle[1] - a.middle[1], b.middle[2] - a.middle[2]
    best, answer = -99.0, 0.0
    for turn in (a.turn, b.turn):
        for i in range(3):
            x, y, z = turn[i], turn[i + 3], turn[i + 6]
            far = gap[0] * x + gap[1] * y + gap[2] * z
            room = abs(far)
            for box in (a, b):
                t, h = box.turn, box.half
                room -= h[0] * abs(t[0] * x + t[3] * y + t[6] * z) + h[1] * abs(t[1] * x + t[4] * y + t[7] * z) + h[2] * abs(t[2] * x + t[5] * y + t[8] * z)
            seen = (eye[0] * x + eye[1] * y + eye[2] * z) * (1 if far > 0 else -1)
            if room > best + 0.01 and abs(seen) > 0.02:
                best, answer = room, seen
    if best < -1.5:  # one is inside the other
        answer = gap[0] * eye[0] + gap[1] * eye[1] + gap[2] * eye[2]
    return answer


def in_order(pieces: List[Piece], eye: Point) -> List[Piece]:
    """Those at the back first."""
    count = len(pieces)
    behind: List[set[int]] = [set() for _ in pieces]  # what has to be drawn before each
    for i in range(count):
        for j in range(i + 1, count):
            ahead = _ahead(pieces[i].box, pieces[j].box, eye)
            behind[j if ahead > 0 else i].add(i if ahead > 0 else j)
    depth = [sum(p * e for p, e in zip(piece.box.middle, eye)) for piece in pieces]
    left, out = set(range(count)), []
    while left:
        # Three can be in front of each other in a circle. Then the one that is furthest away starts
        following = min(left, key=lambda i: (len(behind[i] & left), depth[i]))
        left.remove(following)
        out.append(pieces[following])
    return out


def draw(ctx: cairo.Context, player: Player, stands: Pose, width: float, height: float, yaw: float, pitch: float, zoom: float = 1.0) -> None:
    """yaw and pitch in degrees: 0 and 0 look at the face."""
    around, over = math.radians(yaw), math.radians(pitch)
    # From the game's directions to those of the screen: x to the right, y down, and z away from you
    view = mul(turned(over, 0, 0), turned(0, around, 0))
    eye = (-view[6], -view[7], -view[8])
    scale = min(width / 36, height / 46) * zoom
    left, top = width / 2, height * 0.55

    def screen(p: Point) -> Tuple[float, float]:
        x, y, _z = move(view, (p[0], p[1] - 8, p[2]))
        return left + x * scale, top + y * scale

    _floor(ctx, screen, stands, scale, over)
    for piece in in_order(player.pieces(stands), eye):
        layers: Tuple[List, List, List] = ([], [], [])
        for quad in piece.quads:
            a, b, c, d = (screen(p) for p in quad.at)
            front = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) > 0
            if quad.outer or front:
                layers[0 if not front else 2 if quad.outer else 1].append((quad, a, b, c, d))
        if piece.sort:
            for layer in layers:
                layer.sort(key=lambda it: sum(p[0] * eye[0] + p[1] * eye[1] + p[2] * eye[2] for p in it[0].at))
        for layer in layers:
            for one in layer:
                _paint(ctx, *one)


def _floor(ctx: cairo.Context, screen, stands: Pose, scale: float, over: float) -> None:
    """A round shadow, smaller the higher the player is."""
    parts = [stands.parts[key].at for key in ("body", "r_leg", "l_leg")]
    x, z = sum(p[0] for p in parts) / 3, sum(p[2] for p in parts) / 3
    flat = abs(math.sin(over))
    if flat < 0.02:
        return
    at = screen((x, 24, z))
    ctx.save()
    ctx.translate(*at)
    ctx.scale(scale * 9, scale * 9 * flat)
    soft = cairo.RadialGradient(0, 0, 0.3, 0, 0, 1)
    soft.add_color_stop_rgba(0, 0, 0, 0, 0.35)
    soft.add_color_stop_rgba(1, 0, 0, 0, 0)
    ctx.set_source(soft)
    ctx.arc(0, 0, 1, 0, math.tau)
    ctx.fill()
    ctx.restore()


def _paint(ctx: cairo.Context, quad: Quad, a, b, c, d) -> None:
    wide, high = quad.right - quad.left, quad.bottom - quad.top
    if abs(wide) < 1e-6 or abs(high) < 1e-6:
        return
    xx, yx, xy, yy = (b[0] - a[0]) / wide, (b[1] - a[1]) / wide, (c[0] - a[0]) / high, (c[1] - a[1]) / high
    if abs(xx * yy - xy * yx) < 1e-6:
        return
    pattern = cairo.SurfacePattern(quad.skin.surface)
    pattern.set_filter(cairo.FILTER_NEAREST)
    pattern.set_extend(cairo.EXTEND_PAD)
    onto = cairo.Matrix(xx, yx, xy, yy, a[0] - quad.left * xx - quad.top * xy, a[1] - quad.left * yx - quad.top * yy)
    onto.invert()
    pattern.set_matrix(onto)
    # A little bigger, or the background shines through between two sides
    mx, my = (a[0] + b[0] + c[0] + d[0]) / 4, (a[1] + b[1] + c[1] + d[1]) / 4
    for i, (x, y) in enumerate((a, b, d, c)):
        far = math.hypot(x - mx, y - my) or 1
        more = 1 + 0.4 / far
        (ctx.line_to if i else ctx.move_to)(mx + (x - mx) * more, my + (y - my) * more)
    ctx.set_source(pattern)
    p, q, r = quad.at[0], quad.at[1], quad.at[2]
    e, f = (q[0] - p[0], q[1] - p[1], q[2] - p[2]), (r[0] - p[0], r[1] - p[1], r[2] - p[2])
    n = (e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0])
    size = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) or 1
    lit = (n[0] * LIGHT[0] + n[1] * LIGHT[1] + n[2] * LIGHT[2]) / size
    shade = 0.28 * (1 - max(0.0, abs(lit) if quad.outer else lit))
    if quad.outer:
        ctx.save()
        ctx.clip()
        ctx.paint()
        ctx.set_source_rgba(0, 0, 0, shade)
        ctx.mask(pattern)
        ctx.restore()
    else:
        ctx.fill_preserve()
        ctx.set_source_rgba(0, 0, 0, shade)
        ctx.fill()


class EmotePreview(Gtk.DrawingArea):
    """Drag to turn the player, scroll to get closer."""

    YAW, PITCH = 20.0, 12.0

    def __init__(self) -> None:
        super().__init__(hexpand=True, vexpand=True)
        self.player = Player()
        self.stands = pose({})
        self.yaw, self.pitch, self.zoom = self.YAW, self.PITCH, 1.0
        self._from = (0.0, 0.0)
        self.set_size_request(300, 300)
        self.set_cursor(Gdk.Cursor.new_from_name("grab"))
        self.set_tooltip_text("Drag to turn, scroll to get closer, double-click to look from the front")
        self.set_draw_func(lambda _a, ctx, w, h: draw(ctx, self.player, self.stands, w, h, self.yaw, self.pitch, self.zoom))
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda *_a: setattr(self, "_from", (self.yaw, self.pitch)))
        drag.connect("drag-update", self._drag)
        self.add_controller(drag)
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._scroll)
        self.add_controller(scroll)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda _g, count, _x, _y: self.reset() if count == 2 else None)
        self.add_controller(click)

    def wear(self, skin: Optional[Path], slim: bool) -> None:
        self.player = Player(skin, slim)
        self.queue_draw()

    def show_values(self, values: Values) -> None:
        self.stands = pose(values)
        self.queue_draw()

    def reset(self) -> None:
        self.yaw, self.pitch, self.zoom = self.YAW, self.PITCH, 1.0
        self.queue_draw()

    def _drag(self, _gesture: Gtk.GestureDrag, dx: float, dy: float) -> None:
        self.yaw = (self._from[0] + dx * 0.7) % 360
        self.pitch = max(-80.0, min(80.0, self._from[1] + dy * 0.5))
        self.queue_draw()

    def _scroll(self, _controller: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
        self.zoom = max(0.5, min(4.0, self.zoom * 0.88**dy))
        self.queue_draw()
        return True
