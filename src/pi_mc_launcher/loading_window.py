"""The window you see from Play until Minecraft has one of its own: what the game does right now, and its log.

It is a program of its own (`launcher.py --loading PID`), so that it moves smoothly whatever the launcher does.
"""

from __future__ import annotations

import queue
import re
import subprocess
import sys
import threading
import time
import zipfile
from collections import deque
from pathlib import Path
from typing import Callable, Deque, Dict, Iterator, List, Optional, Tuple

from .discord_status import alive
from .pi_client import JAR_FOLDER, JARS
from .system import NO_WINDOW

PICTURES = "shaderpack/assets/piclient/textures/loading/"
LINES = 6
LONGEST = 300  # seconds
# Minecraft draws its own loading screen from here on. Newer versions with Pi Client say so themselves
READY = re.compile(r"Loading screen: it has its own thread|Reloading ResourceManager|Sound engine started|Starting up SoundSystem")
_FRONT = re.compile(r"^\[[^\]]*\] \[[^\]]*\](?: \[[^\]]*\])?:? ?")
_STEPS: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"Loading (\d+) mods"), "Loading {} mods"),
    (re.compile(r"Loading Minecraft \S+ with|ModLauncher running|Launching wrapped minecraft"), "Looking for mods"),
    (re.compile(r"SpongePowered MIXIN|Compatibility level set"), "Fitting the mods into the game"),
    (re.compile(r"Datafixer|[Bb]ootstrap"), "Getting blocks and items ready"),
    (re.compile(r"Setting user|Authenticating|Environment: "), "Starting Minecraft"),
    (re.compile(r"Backend library|LWJGL [Vv]ersion|graphics backend|Created window"), "Opening the window"),
)


def step(line: str) -> str:
    """What a line of the log says about how far the game is, or ''."""
    for pattern, text in _STEPS:
        found = pattern.search(line)
        if found:
            return text.format(*found.groups())
    return ""


def shown(line: str) -> str:
    """A line as it is shown, or '' if it isn't: without its time, and never with a key of the player."""
    text = _FRONT.sub("", line).strip()
    return "" if "eyJ" in text or "M.C5" in text or "accessToken" in text else text[:160]


def pictures() -> Dict[str, bytes]:
    """The same as in the game, out of Pi Client."""
    for name in JARS.values():
        try:
            with zipfile.ZipFile(JAR_FOLDER / name) as jar:
                return {what: jar.read(f"{PICTURES}{what}.png") for what in ("logo", "title")}
        except (OSError, KeyError, zipfile.BadZipFile):
            continue
    return {}


class LoadingWindow:
    """The launcher's side of it."""

    def __init__(self, launcher: List[str], pid: int, env: Dict[str, str], log: Optional[Path] = None) -> None:
        """log: a file to read instead of what feed() gets, for a game that outlives the launcher."""
        self._lines: "queue.Queue[str]" = queue.Queue(4000)
        self._over = False
        command = [*launcher, "--loading", str(pid), *(["--log", str(log)] if log else [])]
        try:
            self._window: Optional[subprocess.Popen] = subprocess.Popen(
                command, env=env, stdin=subprocess.DEVNULL if log else subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True, **NO_WINDOW,
            )  # fmt: skip
        except OSError:
            self._window = None
        if self._window and not log:
            threading.Thread(target=self._write, name="loading window", daemon=True).start()

    def feed(self, line: str) -> None:
        """Never waits: the game would stand still if nobody read what it writes."""
        if self._window is None or self._over:
            return
        self._over = bool(READY.search(line))
        try:
            self._lines.put_nowait(line)
        except queue.Full:
            pass

    def close(self) -> None:
        self._over = True
        try:
            self._lines.put_nowait("")
        except queue.Full:
            pass

    def _write(self) -> None:
        out = self._window.stdin
        try:
            while True:
                line = self._lines.get()
                if line or not self._over:
                    out.write((line + "\n").encode("utf-8", "replace"))
                    out.flush()
                if self._over and self._lines.empty():
                    break
            out.close()
        except (OSError, ValueError):
            pass  # the player closed it
        self._window.wait()


def _follow(log: Path, pid: int) -> Iterator[str]:
    rest = ""
    with log.open(encoding="utf-8", errors="replace") as text:
        while alive(pid):
            rest += text.read()
            *lines, rest = rest.split("\n")
            yield from lines
            time.sleep(0.1)


def _memory(pid: int) -> str:
    try:
        found = re.search(r"VmRSS:\s*(\d+) kB", Path(f"/proc/{pid}/status").read_text())
        return f"Memory {int(found[1]) / 1e6:.1f} GB" if found else ""
    except OSError:
        return ""


def turn(now: float) -> float:
    """How far the logo has turned, in degrees. The same as in Loading.java."""
    since = now % 1.86
    part = min(1.0, since / 0.7)
    degrees = 720 * part * part
    since -= 0.7
    for long, back in ((0.42, 55), (0.3, 28), (0.2, 12), (0.12, 4)):
        at = max(0.0, min(1.0, since / long))
        degrees -= 4 * back * at * (1 - at)
        since -= long
    return degrees


def show(pid: int, log: str = "") -> int:
    """`launcher.py --loading`"""
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk, Pango
    except (ImportError, ValueError):
        return 0
    if not Gtk.init_check():
        return 0
    loop = GLib.MainLoop()
    images = {name: Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)) for name, data in pictures().items()}
    begun = time.monotonic()

    def color(value: int) -> Gdk.RGBA:
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = (value >> 16 & 255) / 255, (value >> 8 & 255) / 255, (value & 255) / 255, 1.0
        return rgba

    def box(x1: float, y1: float, x2: float, y2: float) -> Graphene.Rect:
        return Graphene.Rect().init(x1, y1, x2 - x1, y2 - y1)

    class Picture(Gtk.Widget):
        """All places are those of a drawing that is 1440 wide and 810 high, as in Loading.java."""

        def __init__(self) -> None:
            super().__init__(hexpand=True, vexpand=True)
            self.step = "Starting Java"
            self.lines: Deque[str] = deque(maxlen=LINES)
            self.memory = ""
            self.drawn: List[float] = []
            self.add_tick_callback(lambda *_: (self.queue_draw(), True)[1])

        def do_snapshot(self, to: Gtk.Snapshot) -> None:
            self.drawn.append(time.monotonic())
            wide, high = self.get_width(), self.get_height()
            to.append_color(color(0x181818), box(0, 0, wide, high))
            scale = min(wide / 1440, high / 810)
            to.save()
            to.translate(Graphene.Point().init((wide - 1440 * scale) / 2, (high - 810 * scale) / 2))
            to.scale(scale, scale)
            now = time.monotonic() - begun
            to.save()
            to.translate(Graphene.Point().init(720, 200))
            to.rotate(turn(now))
            self._image(to, "logo", box(-116, -116, 116, 116))
            to.restore()
            self._image(to, "title", box(568, 352, 872, 412))
            self._text(to, self.step, 720, 436, 30, 0xFFFFFF, 0.5)
            for number, line in enumerate(self.lines):
                newest = number == len(self.lines) - 1
                self._text(to, line, 82, 500 + (LINES - len(self.lines) + number) * 25, 19, 0xD8D8D8 if newest else 0x7C7C7C, 0)
            self._bar(to, now)
            self._text(to, f"{int(now)} s", 82, 748, 19, 0x7C7C7C, 0)
            self._text(to, self.memory, 1358, 748, 19, 0x7C7C7C, 1)
            to.restore()

        def _image(self, to: Gtk.Snapshot, name: str, where: Graphene.Rect) -> None:
            if name in images:
                if hasattr(to, "append_scaled_texture"):
                    to.append_scaled_texture(images[name], Gsk.ScalingFilter.TRILINEAR, where)
                else:
                    to.append_texture(images[name], where)

        def _text(self, to: Gtk.Snapshot, text: str, x: float, y: float, size: int, shade: int, align: float) -> None:
            layout = self.create_pango_layout(text)
            font = Pango.FontDescription.from_string("Monospace")
            font.set_absolute_size(size * Pango.SCALE)
            layout.set_font_description(font)
            if not align:
                layout.set_width(1276 * Pango.SCALE)
                layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_single_paragraph_mode(True)
            to.save()
            to.translate(Graphene.Point().init(x - layout.get_pixel_size()[0] * align, y))
            to.append_layout(layout, color(shade))
            to.restore()

        @staticmethod
        def _bar(to: Gtk.Snapshot, now: float) -> None:
            for x, y in ((98, 658), (90, 666), (82, 674)):
                to.append_color(color(0), box(x, y, 1440 - x, 1388 - y))
            for x, y in ((106, 674), (98, 682)):
                to.append_color(color(0x1B1F2A), box(x, y, 1440 - x, 1388 - y))
            # Nobody knows how long it takes, so a few blocks run through it
            head = int(now * 14) % 40
            for tail in range(8):
                block = head - tail
                if 0 <= block < 31:
                    x = 106 + block * 40
                    end = min(x + 36, 1334)
                    to.append_color(color(0xC2185B), box(x, 674, end, 714))
                    to.append_color(color(0xD93A78), box(x, 674, end, 682))
                    to.append_color(color(0x8E1246), box(x, 706, end, 714))

    GLib.set_prgname("dev.local.PiMcLauncher")
    window = Gtk.Window(title="Starting Minecraft", default_width=960, default_height=540, icon_name="dev.local.PiMcLauncher")
    picture = Picture()
    window.set_child(picture)
    window.connect("close-request", lambda _w: (loop.quit(), False)[1])

    def take(line: str) -> bool:
        picture.step = step(line) or picture.step
        text = shown(line)
        if text:
            picture.lines.append(text)
        return False

    def read() -> None:
        lines: Callable[[], Iterator[str]] = (lambda: _follow(Path(log), pid)) if log else (lambda: (raw.decode("utf-8", "replace") for raw in sys.stdin.buffer))
        try:
            for line in lines():
                GLib.idle_add(take, line)
                if READY.search(line):
                    time.sleep(0.3)  # the game's window is there first, so nothing flickers
                    break
        except OSError:
            pass
        GLib.idle_add(loop.quit)

    def look() -> bool:
        picture.memory = _memory(pid)
        return True

    GLib.timeout_add(500, look)
    GLib.timeout_add_seconds(LONGEST, loop.quit)
    window.present()
    threading.Thread(target=read, daemon=True).start()
    loop.run()
    drawn = picture.drawn
    if len(drawn) > 1:
        longest = max(b - a for a, b in zip(drawn, drawn[1:]))
        print(f"Loading window: {len(drawn)} pictures in {drawn[-1] - drawn[0]:.1f} s, the longest stood for {longest * 1000:.0f} ms", file=sys.stderr)
    return 0
