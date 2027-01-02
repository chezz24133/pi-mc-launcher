"""Shows the loading animations with GTK: in the window until Minecraft has its own, and in the settings to choose one."""

from __future__ import annotations

import time
import zipfile
from math import cos, radians, sin
from typing import Callable, Dict, Optional, Tuple

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Graphene, Gsk, Gtk  # noqa: E402

from ..game.loading_art import HIGH, PARTS, STYLES, WHITE, WIDE, Art, clamp, turn  # noqa: E402
from ..game.pi_client import JAR_FOLDER, JARS  # noqa: E402

FOLDER = "shaderpack/assets/piclient/textures/loading/"
BACK = 0xFF181818
ROUND = 5.0  # seconds, for a loading that is only shown
STILL = 1.75  # the moment that says most about an animation


def pretend(now: float) -> Tuple[float, float]:
    """How far loading is and how long that is over, as if it took 3 seconds, again and again."""
    at = now % ROUND
    return clamp((at - 0.15) / 3.16), max(0.0, at - 3.31)


def rgba(value: int) -> Gdk.RGBA:
    color = Gdk.RGBA()
    color.red, color.green, color.blue = (value >> 16 & 255) / 255, (value >> 8 & 255) / 255, (value & 255) / 255
    color.alpha = (value >> 24 & 255) / 255
    return color


def rect(x: float, y: float, w: float, h: float) -> Graphene.Rect:
    return Graphene.Rect().init(x, y, w, h)


def point(x: float, y: float) -> Graphene.Point:
    return Graphene.Point().init(x, y)


class Painter:
    """Draws them. Without a Pi Client in this copy of the launcher there is nothing to draw with: then `ready` is False."""

    def __init__(self) -> None:
        self._parts: Dict[Tuple[int, int], Gdk.Texture] = {}
        self._all: Optional[Gdk.Texture] = None
        self._to: Optional[Gtk.Snapshot] = None
        for name in JARS.values():
            try:
                with zipfile.ZipFile(JAR_FOLDER / name) as jar:
                    data = jar.read(FOLDER + "parts.png")
            except (OSError, KeyError, zipfile.BadZipFile):
                continue
            loader = GdkPixbuf.PixbufLoader()
            loader.write(data)
            loader.close()
            picture = loader.get_pixbuf()
            self._all = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            self._parts = {place[:2]: Gdk.Texture.new_for_pixbuf(picture.new_subpixbuf(*place).copy()) for place in PARTS.values()}
            break
        self.ready = self._all is not None

    def draw(self, to: Gtk.Snapshot, style: str, now: float, width: float, height: float) -> None:
        """All of a loading screen, as if the game loaded."""
        scale = min(width / 640, height / 360)
        x, y = (width - 640 * scale) / 2, (height - 360 * scale) / 2
        to.push_clip(rect(0, 0, width, height))
        to.append_color(rgba(BACK), rect(0, 0, width, height))
        to.save()
        to.translate(point(x, y))
        to.scale(scale, scale)
        progress, done = pretend(now)
        self.art(to, style, now, progress, done, (-x / scale, -y / scale, 640 + x / scale, 360 + y / scale))
        to.restore()
        to.pop()

    def art(self, to: Gtk.Snapshot, style: str, now: float, progress: float, done: float, seen: Tuple[float, float, float, float], words: bool = True) -> None:
        """At 640 x 360."""
        if not self.ready:
            return
        self._to = to
        art = Art(self._quad, *seen)
        art.words = words
        if style == "classic":
            self._classic(art, now, progress)
        else:
            art.draw(style, now, progress, done)

    def title(self, to: Gtk.Snapshot) -> None:
        if self.ready:
            self._to = to
            Art(self._quad).title(180)

    @staticmethod
    def _classic(art: Art, now: float, progress: float) -> None:
        angle = radians(turn(now))
        a, b = cos(angle) * 113.8, sin(angle) * 113.8
        art.part("logo", 320 - (a - b) / 2, 97.8 - (a + b) / 2, a, b, -b, a)
        if not art.words:
            return
        art.title(180)
        art.percent(263.1, progress)
        s = 1 / 2.25  # as in Loading.java, where the drawing is 1440 wide
        for x, y in ((98, 658), (90, 666), (82, 674)):
            art.box(x * s, y * s, (1440 - 2 * x) * s, (1388 - 2 * y) * s, 0xFF000000)
        for x, y in ((106, 674), (98, 682)):
            art.box(x * s, y * s, (1440 - 2 * x) * s, (1388 - 2 * y) * s, 0xFF1B1F2A)
        end = round(1228 * progress / 10) * 10
        for y, h, color in ((674, 40, 0xFFC2185B), (674, 8, 0xFFD93A78), (706, 8, 0xFF8E1246)):
            art.box(106 * s, y * s, min(1228, end) * s, h * s, color)
        for x in range(40, min(1228, end), 40):
            art.box((104 + x) * s, 674 * s, 4 * s, 40 * s, 0xFF8E1246)

    def _quad(self, u: int, v: int, w: int, h: int, x: float, y: float, ux: float, uy: float, vx: float, vy: float, color: int) -> None:
        to, straight = self._to, uy == 0 and vx == 0 and ux >= 0 and vy >= 0
        if not color >> 24 or not (ux or uy) or not (vx or vy):
            return
        if straight:
            where = rect(x, y, ux, vy)
        else:
            to.save()
            to.transform(Gsk.Transform().matrix(Graphene.Matrix().init_from_2d(ux / w, uy / w, vx / h, vy / h, x, y)))
            where = rect(0, 0, w, h)
        if w == 1:
            to.append_color(rgba(color), where)
        else:
            self._picture(u, v, w, h, where, color)
        if not straight:
            to.restore()

    def _picture(self, u: int, v: int, w: int, h: int, where: Graphene.Rect, color: int) -> None:
        to = self._to
        tinted = color != WHITE
        if tinted:
            tint = rgba(color)
            matrix = Graphene.Matrix().init_from_float([tint.red, 0, 0, 0, 0, tint.green, 0, 0, 0, 0, tint.blue, 0, 0, 0, 0, tint.alpha])
            to.push_color_matrix(matrix, Graphene.Vec4().init(0, 0, 0, 0))
        part = self._parts.get((u, v))
        if part is not None and (part.get_width(), part.get_height()) == (w, h):
            self._texture(part, where)
        else:  # a piece of one
            a, b = where.get_width() / w, where.get_height() / h
            to.push_clip(where)
            self._texture(self._all, rect(where.get_x() - u * a, where.get_y() - v * b, WIDE * a, HIGH * b))
            to.pop()
        if tinted:
            to.pop()

    def _texture(self, texture: Gdk.Texture, where: Graphene.Rect) -> None:
        if hasattr(self._to, "append_scaled_texture"):
            self._to.append_scaled_texture(texture, Gsk.ScalingFilter.TRILINEAR, where)
        else:
            self._to.append_texture(texture, where)


class Preview(Gtk.Widget):
    """One animation. It only moves while it is told to, and only where it can be seen."""

    def __init__(self, painter: Painter, style: str, width: int, playing: bool = False) -> None:
        super().__init__(overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER)
        self.set_size_request(width, width * 9 // 16)
        self.painter, self.style, self.playing = painter, style, playing
        self.begun = time.monotonic()
        self.add_tick_callback(self._tick)

    def _tick(self, *_args) -> bool:
        if self.playing:
            self.queue_draw()
        return True

    def play(self, style: str) -> None:
        if style != self.style:
            self.style, self.begun = style, time.monotonic()
            self.queue_draw()

    def do_snapshot(self, to: Gtk.Snapshot) -> None:
        now = time.monotonic() - self.begun if self.playing else STILL
        self.painter.draw(to, self.style, now, self.get_width(), self.get_height())


class Picker(Gtk.Box):
    """A large one that plays, and all of them below. The one under the mouse plays, or else the chosen one."""

    def __init__(self, painter: Painter, style: str, on_chosen: Callable[[str], None]) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=6, margin_start=18, margin_end=18)
        self.chosen, self._on_chosen = style, on_chosen
        self.big = Preview(painter, style, 416, playing=True)
        self.big.add_css_class("card")
        self.append(self.big)
        self.title = Gtk.Label(css_classes=["title-4"])
        self.about = Gtk.Label(css_classes=["dim-label"], wrap=True, justify=Gtk.Justification.CENTER)
        self.append(self.title)
        self.append(self.about)
        grid = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=2, max_children_per_line=4, row_spacing=6, column_spacing=6, margin_bottom=18
        )
        self.buttons: Dict[str, Gtk.ToggleButton] = {}
        for name, (title, _about) in STYLES.items():
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=4, margin_bottom=2)
            card.append(Preview(painter, name, 128))
            card.append(Gtk.Label(label=title, css_classes=["caption"]))
            button = Gtk.ToggleButton(child=card, active=name == style, css_classes=["flat"])
            button.update_property([Gtk.AccessibleProperty.LABEL], [title])
            if self.buttons:
                button.set_group(self.buttons["classic"])
            self.buttons[name] = button
            button.connect("toggled", self._toggled, name)
            mouse = Gtk.EventControllerMotion()
            mouse.connect("enter", lambda _c, _x, _y, name=name: self._show(name))
            mouse.connect("leave", lambda _c: self._show(self.chosen))
            button.add_controller(mouse)
            grid.append(button)
        # The preview above stays where it is
        self.append(Gtk.ScrolledWindow(child=grid, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, min_content_height=110))
        self._show(style)

    def _show(self, name: str) -> None:
        self.big.play(name)
        self.title.set_label(STYLES[name][0])
        self.about.set_label(STYLES[name][1])

    def _toggled(self, button: Gtk.ToggleButton, name: str) -> None:
        if button.get_active() and name != self.chosen:
            self.chosen = name
            self._show(name)
            self._on_chosen(name)
