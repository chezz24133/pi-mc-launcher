"""The launcher's window for emotes: shows them, changes them frame by frame, and puts them into the game."""

from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from ..content import emotes  # noqa: E402
from ..core.config import write_text_atomic  # noqa: E402
from .emote_view import EmotePreview  # noqa: E402
from ..content.emotes import Emote, Frame, Part, Problem, Sound  # noqa: E402
from ..multimedia.media import EMOTE_RATE, MediaError, Track, sound_of_file  # noqa: E402

PAUSE = 1.0  # seconds between two rounds of an emote that ends, as in the game
MOST_UNDO = 100
START = """{
  "name": "My Emote", "loop": true, "length": 1,
  "frames": [
    { "time": 0, "right_arm": [0, 165], "head": [0, 15] },
    { "time": 0.5, "right_arm": [0, 120] }
  ]
}"""


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{seconds % 60:05.2f}"


def _still(widget: Gtk.Widget) -> None:
    """A slider that leaves the mouse wheel to the page it is on."""
    found = widget.observe_controllers()
    for controller in [found.get_item(i) for i in range(found.get_n_items())]:
        if isinstance(controller, Gtk.EventControllerScroll):
            widget.remove_controller(controller)


class Timeline(Gtk.DrawingArea):
    """All frames as diamonds. Click or drag to go somewhere, drag a diamond to give its frame another time."""

    EDGE, MIDDLE, GRAB = 14.0, 34.0, 8.0

    def __init__(self, seek: Callable[[float], None], moved: Callable[[int, float], int], dropped: Callable[[], None]) -> None:
        super().__init__(hexpand=True, content_height=52, focusable=True)
        self.seek, self.moved, self.dropped = seek, moved, dropped
        self.emote = Emote()
        self.now = 0.0
        self.held: Optional[int] = None
        self._x = 0.0
        self._hauled = False
        self._known: Tuple[Any, List[float]] = (None, [])
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Timeline"])
        self.set_tooltip_text("Click to go to a moment. Drag a diamond to move its frame")
        self.set_draw_func(self._draw)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", self._end)
        self.add_controller(drag)

    def show_emote(self, emote: Emote, now: float) -> None:
        self.emote, self.now = emote, now
        self.queue_draw()

    def forget(self) -> None:
        """The frames are others now."""
        self._known = None, []

    def _times(self, width: int) -> List[float]:
        """Of the frames, but of thousands only those that can be told apart."""
        frames = self.emote.frames
        if len(frames) < 200:
            return [f.time for f in frames]
        key = id(self.emote), len(frames), self.emote.length, width
        if key != self._known[0]:
            shown, last = [], -99.0
            for frame in frames:
                if self._place(frame.time) - last >= 3:
                    shown.append(frame.time)
                    last = self._place(frame.time)
            self._known = key, shown
        return self._known[1]

    def _place(self, seconds: float) -> float:
        return self.EDGE + seconds / self.emote.length * max(1.0, self.get_width() - 2 * self.EDGE)

    def _time(self, x: float) -> float:
        part = (x - self.EDGE) / max(1.0, self.get_width() - 2 * self.EDGE)
        return round(max(0.0, min(1.0, part)) * self.emote.length, 2)

    def _begin(self, _gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        self.grab_focus()
        self._x, self._hauled = x, False
        frames = self.emote.frames
        near = min(range(len(frames)), key=lambda i: abs(self._place(frames[i].time) - x))
        self.held = near if abs(self._place(frames[near].time) - x) <= self.GRAB and abs(y - self.MIDDLE) < 14 else None
        self.seek(self._time(x) if self.held is None else frames[near].time)

    def _update(self, _gesture: Gtk.GestureDrag, dx: float, _dy: float) -> None:
        if self.held is None:
            self.seek(self._time(self._x + dx))
        elif self._hauled or abs(dx) > 4:
            self._hauled = True
            self.held = self.moved(self.held, self._time(self._x + dx))

    def _end(self, *_args: Any) -> None:
        if self._hauled:
            self.dropped()
        self.held, self._hauled = None, False

    def _draw(self, _area: Gtk.DrawingArea, ctx: Any, width: int, _height: int) -> None:
        color = self.get_color()
        found, accent = self.get_style_context().lookup_color("accent_color")
        accent = accent if found else color

        def paint(c: Gdk.RGBA, alpha: float) -> None:
            ctx.set_source_rgba(c.red, c.green, c.blue, alpha)

        long = self.emote.length
        room = max(1.0, width - 2 * self.EDGE)
        step = next((s for s in (0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 300, 900, 3600) if s / long * room >= 42), long)
        ctx.set_font_size(10)
        for i in range(int(long / step + 1e-6) + 1):
            x = self._place(i * step)
            paint(color, 0.35)
            ctx.rectangle(round(x), 17, 1, 6)
            ctx.fill()
            text = f"{i * step:g}"
            paint(color, 0.6)
            ctx.move_to(x - ctx.text_extents(text).width / 2, 12)
            ctx.show_text(text)
        paint(color, 0.15)
        ctx.rectangle(self.EDGE, self.MIDDLE - 1.5, room, 3)
        ctx.fill()
        here_at = self.emote.frame_at(self.now)
        times = self._times(width) + ([] if here_at is None else [self.emote.frames[here_at].time])
        for i, seconds in enumerate(times):
            x = self._place(seconds)
            here = here_at is not None and i == len(times) - 1
            size = 7 if here else 5.5
            paint(accent if here else color, 1 if here else 0.7)
            ctx.move_to(x, self.MIDDLE - size)
            for dx, dy in ((size, 0), (0, size), (-size, 0)):
                ctx.line_to(x + dx, self.MIDDLE + dy)
            ctx.close_path()
            ctx.fill()
        paint(accent, 1)
        ctx.rectangle(self._place(min(self.now, long)) - 0.75, 16, 1.5, 34)
        ctx.fill()


class PartRow(Adw.ExpanderRow):
    """One part of the body, with a slider for each of its numbers."""

    def __init__(self, part: Part, changed: Callable[[str, Tuple[float, ...]], None], forget: Callable[[str], None]) -> None:
        super().__init__(title=part.title)
        self.part = part
        self.filling = False
        self.sliders: List[Gtk.Scale] = []
        self.values = part.rest
        self.changed = changed
        self.named = Gtk.Button(icon_name="edit-clear-symbolic", valign=Gtk.Align.CENTER, tooltip_text="This frame sets it. Click to take it out of this frame")
        self.named.add_css_class("flat")
        self.named.add_css_class("accent")
        self.named.connect("clicked", lambda _b: forget(part.key))
        self.add_suffix(self.named)
        if part.key.endswith("fingers"):
            hands = Gtk.DropDown.new_from_strings(["Shape…", *emotes.HANDS])
            hands.set_valign(Gtk.Align.CENTER)
            hands.connect("notify::selected", self._shape)
            row = Adw.ActionRow(title="Whole hand")
            row.add_suffix(hands)
            self.add_row(row)
        for i, number in enumerate(part.numbers):
            step = 0.5 if part.key in ("hips", "up") else 1
            slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, number.low, number.high, step)
            slider.set_digits(1 if step < 1 else 0)
            slider.set_draw_value(True)
            slider.set_value_pos(Gtk.PositionType.RIGHT)
            slider.set_size_request(168, -1)
            slider.set_valign(Gtk.Align.CENTER)
            slider.add_mark(part.rest[i], Gtk.PositionType.BOTTOM, None)
            slider.update_property([Gtk.AccessibleProperty.LABEL], [f"{part.title}: {number.label}"])
            slider.connect("value-changed", self._slid, i)
            _still(slider)
            self.sliders.append(slider)
            row = Adw.ActionRow(title=number.label)
            row.add_suffix(slider)
            self.add_row(row)

    def _slid(self, slider: Gtk.Scale, number: int) -> None:
        if not self.filling:
            value = round(slider.get_value(), slider.get_digits())
            self.changed(self.part.key, (*self.values[:number], value, *self.values[number + 1 :]))

    def _shape(self, hands: Gtk.DropDown, _pspec: Any) -> None:
        if hands.get_selected():
            self.changed(self.part.key, tuple(map(float, list(emotes.HANDS.values())[hands.get_selected() - 1])))
            hands.set_selected(0)

    def fill(self, values: Optional[Tuple[float, ...]], named: bool) -> None:
        """values: None if no frame names this part."""
        self.values = values or self.part.rest
        self.named.set_opacity(1 if named else 0)
        self.named.set_sensitive(named)
        self.set_subtitle(", ".join(f"{v:.0f}" for v in self.values) if values else "")
        self.filling = True
        for slider, number, value in zip(self.sliders, self.part.numbers, self.values):
            reach = slider.get_adjustment()
            reach.set_lower(min(number.low, value))  # a file can have more than one turn
            reach.set_upper(max(number.high, value))
            slider.set_value(value)
        self.filling = False


class EmoteWindow(Adw.Window):
    def __init__(self, parent: Optional[Gtk.Window], game: Path, profile: str, data: Path) -> None:
        """game: the game folder of the profile. data: where temporary files may go."""
        super().__init__(title="Emotes", default_width=1160, default_height=720)
        if parent is not None:
            self.set_transient_for(parent)
        self.set_size_request(900, 480)
        self.game, self.profile, self.data = game, profile, data
        self.emote = Emote.read(START)
        self.moves = self.emote.moves()
        self.file: Optional[Path] = None  # where Save goes
        self.noted = False  # that file has notes, which would get lost
        self.source: Optional[Path] = None  # the one in the game that this came from
        self.saved = self.emote.write()
        self.sound: Optional[Sound] = None
        self.sound_file: Optional[Path] = None
        self.sound_saved: Optional[Sound] = None
        self.gain = 1.0
        self.heard = (0.0, 0.0)  # what was asked of the sound file
        self.reading = 0
        self.track: Optional[Track] = None
        self.now = 0.0
        self.playing = False
        self.busy = False
        self.closed = False
        self._tick = 0
        self._drawn = 0.0
        self._wait = 0
        self._moved = 0
        self._filling = False
        self._before: List[Emote] = []
        self._after: List[Emote] = []
        self._last_change = ("", 0.0)
        for left in data.glob("emote-*.pcm"):  # the launcher was killed
            left.unlink(missing_ok=True)
        self._build()
        self._show_list()
        self._show_all()
        self.connect("close-request", self._on_close)

    # The window

    def _build(self) -> None:
        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        view = Adw.ToolbarView()
        self.toasts.set_child(view)
        header = Adw.HeaderBar()
        self.title = Adw.WindowTitle(title="Emotes", subtitle=self.profile)
        header.set_title_widget(self.title)
        view.add_top_bar(header)

        def button(label: str, tip: str, do: Callable[[], None], icon: bool = False) -> Gtk.Button:
            made = Gtk.Button(icon_name=label, tooltip_text=tip) if icon else Gtk.Button(label=label, tooltip_text=tip)
            made.connect("clicked", lambda _b: do())
            return made

        header.pack_start(button("New", "Start a new emote (Ctrl+N)", self.new))
        header.pack_start(button("Open…", "Open a .piemote file (Ctrl+O). You can also drag one onto this window", self.choose))
        self.undo_button = button("edit-undo-symbolic", "Undo (Ctrl+Z)", self.undo, True)
        self.redo_button = button("edit-redo-symbolic", "Redo (Ctrl+Shift+Z)", self.redo, True)
        header.pack_start(self.undo_button)
        header.pack_start(self.redo_button)
        self.add_button = button("Add to Game", "", self.add)
        self.add_button.add_css_class("suggested-action")
        header.pack_end(self.add_button)
        header.pack_end(button("Save", "Save as a .piemote file (Ctrl+S). The sound stays a file of its own", self.save))

        across = Gtk.Box()
        view.set_content(across)
        across.append(self._build_list())
        across.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        across.append(self._build_stage(button))
        across.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        across.append(self._build_numbers(button))

        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.connect("drop", self._dropped)
        self.add_controller(drop)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)

    def _build_list(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=215)
        scrolled = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.add_css_class("navigation-sidebar")
        self.list.connect("row-activated", lambda _l, row: row.open())
        scrolled.set_child(self.list)
        box.append(scrolled)
        return box

    def _build_stage(self, button: Callable[..., Gtk.Button]) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True, margin_start=12, margin_end=12, margin_bottom=12)
        self.preview = EmotePreview()
        box.append(self.preview)
        self.timeline = Timeline(self._seek, self._move_frame, self._frame_dropped)
        box.append(self.timeline)
        row = Gtk.Box(spacing=6)
        self.play_button = button("media-playback-start-symbolic", "Play (Space)", self.play, True)
        row.append(self.play_button)
        row.append(button("go-previous-symbolic", "The frame before (Left)", lambda: self._step(-1), True))
        row.append(button("go-next-symbolic", "The next frame (Right)", lambda: self._step(1), True))
        self.clock = Gtk.Label(xalign=0, hexpand=True, margin_start=6, ellipsize=Pango.EllipsizeMode.END)
        self.clock.add_css_class("numeric")
        row.append(self.clock)
        self.frame_button = button("Add Frame", "A new frame at this moment", self._add_frame)
        row.append(self.frame_button)
        self.delete_button = button("user-trash-symbolic", "Delete this frame (Delete)", self._delete_frame, True)
        row.append(self.delete_button)
        box.append(row)
        return box

    def _build_numbers(self, button: Callable[..., Gtk.Button]) -> Gtk.Widget:
        scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, width_request=370)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=12, margin_bottom=18, margin_start=12, margin_end=12)
        scrolled.set_child(Adw.Clamp(child=page, maximum_size=370, tightening_threshold=370))  # always as wide
        # Whoever wants to change something wants it to hold still
        press = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        press.connect("pressed", lambda *_a: self.stop())
        page.add_controller(press)

        about = Adw.PreferencesGroup()
        self.name_row = Adw.EntryRow(title="Name", max_length=emotes.LONGEST_NAME)
        self.name_row.connect("changed", lambda row: self._set("name", row.get_text()))
        about.add(self.name_row)
        self.loop_row = Adw.SwitchRow(title="Goes On Until You Move")
        self.loop_row.connect("notify::active", lambda row, _p: self._set("loop", row.get_active()))
        about.add(self.loop_row)
        self.length_row = Adw.SpinRow.new_with_range(0.1, 36_000, 0.1)
        self.length_row.set_title("Seconds")
        self.length_row.set_digits(2)
        self.length_row.connect("notify::value", lambda row, _p: self._set("length", row.get_value()))
        about.add(self.length_row)
        page.append(about)

        music = Adw.PreferencesGroup(title="Sound")
        self.sound_row = Adw.ActionRow(title="No sound", title_lines=1, subtitle_lines=3)
        self.sound_row.add_suffix(button("document-open-symbolic", "Choose a sound or video file", self.choose_sound, True))
        self.silent_button = button("edit-clear-symbolic", "Without sound", self._silent, True)
        self.sound_row.add_suffix(self.silent_button)
        for child in (self.silent_button, self.silent_button.get_prev_sibling()):
            child.set_valign(Gtk.Align.CENTER)
            child.add_css_class("flat")
        music.add(self.sound_row)
        self.start_row = Adw.SpinRow.new_with_range(0, 36_000, 0.1)
        self.start_row.set_title("Start the Sound At")
        self.start_row.set_digits(2)
        self.start_row.connect("notify::value", lambda row, _p: self._set("sound_start", row.get_value()))
        music.add(self.start_row)
        page.append(music)

        self.pose_group = Adw.PreferencesGroup(title="Pose")
        mirror = button("Mirror", "Swap left and right at this moment", self._mirror)
        mirror.add_css_class("flat")
        self.pose_group.set_header_suffix(mirror)
        self.ease_row = Adw.ComboRow(title="Gets Here", model=Gtk.StringList.new(["Softly", "Evenly", "At Once"]))
        self.ease_row.connect("notify::selected", self._ease_chosen)
        self.pose_group.add(self.ease_row)
        self.parts: Dict[str, PartRow] = {}
        for key, part in emotes.PARTS.items():
            self.parts[key] = PartRow(part, self._set_part, self._forget_part)
            self.pose_group.add(self.parts[key])
        page.append(self.pose_group)
        return scrolled

    def tell(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=4))

    # The list at the side

    def _show_list(self) -> None:
        self.list.remove_all()

        def heading(text: str) -> None:
            label = Gtk.Label(label=text, xalign=0, margin_top=8)
            label.add_css_class("heading")
            self.list.append(Gtk.ListBoxRow(child=label, activatable=False, selectable=False))

        def row(name: str, about: str, do: Callable[[], None], delete: Optional[Callable[[], None]] = None) -> None:
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            words.append(Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END))
            if about:
                small = Gtk.Label(label=about, xalign=0, ellipsize=Pango.EllipsizeMode.END)
                small.add_css_class("caption")
                small.add_css_class("dim-label")
                words.append(small)
            box = Gtk.Box(spacing=4)
            box.append(words)
            if delete:
                cross = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text=f"Delete {name} from the game")
                cross.add_css_class("flat")
                cross.connect("clicked", lambda _b: delete())
                box.append(cross)
            made = Gtk.ListBoxRow(child=box)
            made.open = do
            self.list.append(made)

        heading("In the Game")
        there = emotes.added(self.game)
        for one in there:
            row(one.name, f"{clock(one.seconds)} of sound" if one.seconds else "", lambda p=one.path: self._leave(lambda: self.open(p)), lambda o=one: self._ask_delete(o))
        if not there:
            row("None yet", "Make one, then Add to Game", lambda: None)
        own = sorted((self.game / emotes.OWN_FOLDER).glob("*" + emotes.END))[:200]
        if own:
            heading("Your Files")
            for path in own:
                row(path.stem, "", lambda p=path: self._leave(lambda: self.open(p)))

    def _ask_delete(self, one: emotes.Added) -> None:
        def answered(_dialog: Any, answer: str) -> None:
            if answer != "delete":
                return
            if self.sound is not None and self.sound.path == one.path:
                self._use_sound(None)
            self.stop()
            try:
                one.path.unlink(missing_ok=True)
            except OSError as exc:
                self.tell(f"It can't be deleted: {exc}")
            if self.source == one.path:
                self.source = None
                self._show_title()
            self._show_list()

        self._ask(f"Delete {one.name}?", "It is taken out of the game together with its sound.", "delete", "Delete", answered)

    def _ask(self, title: str, text: str, answer: str, label: str, then: Callable[[Any, str], None]) -> None:
        dialog = Adw.AlertDialog(heading=title, body=text)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response(answer, label)
        dialog.set_response_appearance(answer, Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", then)
        dialog.present(self)

    # Opening and saving

    def changed(self) -> bool:
        return self.emote.write() != self.saved or self.sound is not self.sound_saved

    def _leave(self, then: Callable[[], None]) -> None:
        """Does it, after a question if something would be lost."""
        if self.busy:
            self.tell("One moment, it is still being added")
        elif self.changed():
            self._ask("Discard Your Changes?", f"{self.emote.name or 'This emote'} isn't saved or in the game.", "discard", "Discard", lambda _d, a: then() if a == "discard" else None)
        else:
            then()

    def new(self) -> None:
        self._leave(lambda: self._take(Emote.read(START), None))

    def choose(self) -> None:
        def chosen(dialog: Gtk.FileDialog, result: Any) -> None:
            try:
                path = Path(dialog.open_finish(result).get_path())
            except (GLib.Error, TypeError):
                return
            self._leave(lambda: self.open(path))

        dialog = Gtk.FileDialog(title="Open an Emote", filters=self._filter("Emotes", "*" + emotes.END, "*" + emotes.ADDED_END))
        dialog.open(self, None, chosen)

    @staticmethod
    def _filter(name: str, *patterns: str) -> Gio.ListStore:
        one = Gtk.FileFilter(name=name)
        for pattern in patterns:
            one.add_pattern(pattern)
        out = Gio.ListStore.new(Gtk.FileFilter)
        out.append(one)
        return out

    def _dropped(self, _target: Any, file: Gio.File, _x: float, _y: float) -> bool:
        path = Path(file.get_path() or "")
        if path.suffix in (emotes.END, emotes.ADDED_END):
            self._leave(lambda: self.open(path))
        else:
            self._read_sound(path)
        return True

    def open(self, path: Path) -> bool:
        try:
            if path.suffix == emotes.ADDED_END:
                text, sound = emotes.open_added(path)
            elif path.stat().st_size > emotes.MOST_TEXT:
                raise Problem("The file is too big, 2 MB at most")
            else:
                text, sound = path.read_text(encoding="utf-8", errors="replace"), None
            emote = Emote.read(text)
        except (OSError, Problem) as exc:
            self.tell(f"{path.name}: {exc}")
            return False
        in_game = path.parent == self.game / emotes.FOLDER
        self._take(emote, sound)
        if path.suffix == emotes.END:
            self.file, self.noted = path, emotes.has_notes(text)
        elif in_game:
            self.source = path
        self._show_title()
        self.play()
        return True

    def _take(self, emote: Emote, sound: Optional[Sound]) -> None:
        self.stop()
        self.emote, self.moves = emote, emote.moves()
        self.timeline.forget()
        self.file = self.source = self.sound_file = None
        self.noted = False
        self.saved = emote.write()
        self._before, self._after = [], []
        self._last_change = ("", 0.0)
        self._use_sound(sound)
        self.sound_saved = sound
        self.now = 0.0
        self._show_all()

    def save(self) -> None:
        if not self._good():
            return
        if self.file is not None and not self.noted:
            self._write(self.file)
            return

        def chosen(dialog: Gtk.FileDialog, result: Any) -> None:
            try:
                path = Path(dialog.save_finish(result).get_path())
            except (GLib.Error, TypeError):
                return
            self._write(path if path.suffix == emotes.END else path.with_name(path.name + emotes.END))

        if self.noted:
            self.tell("Your notes in the old file would get lost, so save this as a new one")
        name = "".join(c if c.isalnum() else "-" for c in self.emote.name.lower()).strip("-") or "my-emote"
        if self.noted and self.file is not None and self.file.stem == name:
            name += "-2"
        folder = self.file.parent if self.file is not None else self.game / emotes.OWN_FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        dialog = Gtk.FileDialog(title="Save the Emote", initial_name=name + emotes.END, initial_folder=Gio.File.new_for_path(str(folder)), filters=self._filter("Emotes", "*" + emotes.END))
        dialog.save(self, None, chosen)

    def _write(self, path: Path) -> None:
        try:
            write_text_atomic(path, self.emote.write())
        except OSError as exc:
            self.tell(f"It can't be saved: {exc}")
            return
        self.file, self.noted = path, False
        self.saved = self.emote.write()
        self.sound_saved = self.sound
        self.tell(f"Saved as {path.name}")
        self._show_title()
        self._show_list()

    def _good(self) -> bool:
        try:
            Emote.read(self.emote.write())
            return True
        except Problem as exc:
            self.tell(str(exc))
            return False

    def add(self) -> None:
        """Into the game, in place of the one it came from."""
        if self.busy or not self._good():
            return
        if self.reading:
            self.tell("One moment, the sound is still being read")
            return
        self.stop()
        text, sound, source = self.emote.write(), self.sound, self.source
        self._set_busy(True)

        def told(part: float) -> None:
            GLib.idle_add(lambda: self.add_button.set_label(f"Adding… {part:.0%}") if self.busy else None)

        def work() -> None:
            try:
                GLib.idle_add(done, emotes.add(self.game, text, sound, told, source), "")
            except (OSError, Problem) as exc:
                GLib.idle_add(done, None, str(exc))

        def done(path: Optional[Path], problem: str) -> None:
            self._set_busy(False)
            if path is None:
                self.tell(problem)
                return
            if sound is not None and self.sound is sound:
                _text, packed = emotes.open_added(path)
                self._use_sound(packed)
            self.source, self.saved, self.sound_saved = path, text, self.sound
            self.tell(f"{self.emote.name} is in the game. Press B there, then look under Added")
            self._show_title()
            self._show_list()

        threading.Thread(target=work, daemon=True).start()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.add_button.set_sensitive(not busy)
        self._show_title()

    def _show_title(self) -> None:
        where = self.file.name if self.file else "in the game" if self.source else "new"
        self.title.set_title(self.emote.name or "No name")
        self.title.set_subtitle(f"{self.profile}, {where}" + (", changed" if self.changed() else ""))
        if not self.busy:
            self.add_button.set_label("Update in Game" if self.source else "Add to Game")
            self.add_button.set_tooltip_text("Replaces the one in the game. If it was on a number key, put it there again" if self.source else f"For the profile {self.profile}. Others see and hear it too")

    # Sound

    def choose_sound(self) -> None:
        def chosen(dialog: Gtk.FileDialog, result: Any) -> None:
            try:
                self._read_sound(Path(dialog.open_finish(result).get_path()))
            except (GLib.Error, TypeError):
                return

        Gtk.FileDialog(title="Choose a Sound").open(self, None, chosen)

    def _read_sound(self, path: Path) -> None:
        """Any sound or video file. It is unpacked into a temporary file, so it can be as long as it likes."""
        self.stop()
        self.reading += 1
        asked = self.reading
        self.sound_file = path
        self.heard = start, seconds = self.emote.sound_start, self.emote.sound_wanted()
        self.sound_row.set_title(GLib.markup_escape_text(path.name))
        self.sound_row.set_subtitle("Reading…")

        def work() -> None:
            sound, problem = None, ""
            temp = None
            try:
                self.data.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=self.data, prefix="emote-", suffix=".pcm", delete=False) as file:
                    temp = Path(file.name)

                    def take(data: bytes) -> None:
                        if asked != self.reading or self.closed:
                            raise MediaError("Not needed any more")
                        file.write(data)

                    sound_of_file(path, take, start, seconds)
                sound = Sound(temp, packed=False, own=True)
                gain = sound.gain()
            except (MediaError, OSError) as exc:
                gain, problem, sound = 1.0, str(exc), None
                if temp is not None:
                    temp.unlink(missing_ok=True)
            GLib.idle_add(done, sound, gain, problem)

        def done(sound: Optional[Sound], gain: float, problem: str) -> None:
            if asked != self.reading or self.closed:
                if sound is not None:
                    sound.close()
                return
            self.reading = 0
            if sound is None:
                self.sound_file = None
                self._show_sound()
                self.tell(f"{path.name}: {problem}")
                return
            self._use_sound(sound, gain)
            self._show_title()
            self.play()

        threading.Thread(target=work, daemon=True).start()

    def _use_sound(self, sound: Optional[Sound], gain: Optional[float] = None) -> None:
        self._hush()
        if self.sound is not None and self.sound is not sound:
            self.sound.close()
        self.sound = sound
        self.gain = gain if gain is not None else sound.gain() if sound is not None else 1.0
        self._show_sound()

    def _silent(self) -> None:
        self.reading = 0
        self.sound_file = None
        self._use_sound(None)
        self._show_title()

    def _show_sound(self) -> None:
        if self.sound is None:
            self.sound_row.set_title("No sound")
            self.sound_row.set_subtitle("Any sound or video file works")
        else:
            self.sound_row.set_title(GLib.markup_escape_text(self.sound_file.name) if self.sound_file else "Its own sound")
            self.sound_row.set_subtitle(clock(self.sound.seconds))
        self.silent_button.set_visible(self.sound is not None)
        self.start_row.set_visible(self.sound_file is not None)

    def _hear(self) -> None:
        """Starts the sound where the moves are."""
        self._hush()
        if self.sound is None or not self.sound.pieces:
            return
        sound = self.sound
        first = int(self.now * EMOTE_RATE / emotes.PACKET)
        if self.emote.loop:
            first %= sound.pieces
        elif first >= sound.pieces:
            return
        try:
            self.track = Track(lambda number: sound.samples(number, 1), sound.pieces, EMOTE_RATE, first, self.emote.loop, self.gain)
        except MediaError as exc:
            self.tell(str(exc))

    def _hush(self) -> None:
        if self.track is not None:
            self.track.stop()
            self.track = None

    # Playing

    def play(self) -> None:
        if self.playing:
            self.stop()
            return
        self.playing = True
        if not self.emote.loop and self.now >= self.emote.length:
            self.now = 0.0
        self.play_button.set_icon_name("media-playback-pause-symbolic")
        self._started = time.monotonic() - self.now
        self._hear()
        if not self._tick:
            self._tick = self.add_tick_callback(self._on_tick)

    def stop(self) -> None:
        if not self.playing:
            return
        self.playing = False
        self._hush()
        if self._tick:
            self.remove_tick_callback(self._tick)
            self._tick = 0
        self.play_button.set_icon_name("media-playback-start-symbolic")
        self.now = round(min(self.now % self.emote.length if self.emote.loop else self.now, self.emote.length), 2)
        self._show_moment()

    def _on_tick(self, _widget: Any, _clock: Any) -> bool:
        now = time.monotonic()
        if now - self._drawn < 0.03:  # 30 a second is enough, and leaves the Pi something to do for the game
            return True
        self._drawn = now
        self.now = now - self._started
        if not self.emote.loop and self.now >= self.emote.length + PAUSE:
            self.now, self._started = 0.0, now
            self._hear()
        self.preview.show_values(self.moves.at(self.now))
        shown = self.now % self.emote.length if self.emote.loop else min(self.now, self.emote.length)
        self.timeline.show_emote(self.emote, shown)
        self.clock.set_label(f"{clock(shown)} of {clock(self.emote.length)}")
        return True

    def _seek(self, seconds: float) -> None:
        self.stop()
        self.now = seconds
        self._show_moment()

    def _step(self, way: int) -> None:
        self.stop()
        times = [f.time for f in self.emote.frames]
        if way > 0:
            self.now = next((t for t in times if t > self.now + 0.011), times[0])
        else:
            self.now = next((t for t in reversed(times) if t < self.now - 0.011), times[-1])
        self._show_moment()

    # Changing. Everything goes through _change, so that it can be undone

    def _change(self, what: str, do: Callable[[Emote], None]) -> None:
        """what: changes of the same thing right after each other are undone together."""
        before = self.emote.copy()
        do(self.emote)
        if self.emote == before:
            return
        last, when = self._last_change
        now = time.monotonic()
        if not what or what != last or now - when > 1.5 or not self._before:
            self._before.append(before)
            del self._before[:-MOST_UNDO]
        self._last_change = (what, now)
        self._after.clear()
        self._changed()

    def _changed(self) -> None:
        self.moves = self.emote.moves()
        self.timeline.forget()
        self.now = min(self.now, self.emote.length)
        self._show_moment()
        self._show_title()
        if self.sound_file is not None and self.heard != (self.emote.sound_start, self.emote.sound_wanted()):
            if self._wait:
                GLib.source_remove(self._wait)
            self._wait = GLib.timeout_add(700, self._read_again)  # once the number stands still

    def _read_again(self) -> bool:
        self._wait = 0
        if self.sound_file is not None and not self.closed:
            self._read_sound(self.sound_file)
        return False

    def undo(self) -> None:
        self._go_back(self._before, self._after)

    def redo(self) -> None:
        self._go_back(self._after, self._before)

    def _go_back(self, those: List[Emote], others: List[Emote]) -> None:
        self.stop()
        if those:
            others.append(self.emote)
            self.emote = those.pop()
            self._last_change = ("", 0.0)
            self._show_about()
            self._changed()

    def _set(self, what: str, value: Any) -> None:
        if self._filling:
            return

        def do(emote: Emote) -> None:
            if what == "length":
                emote.set_length(value)
            else:
                setattr(emote, what, round(value, 2) if isinstance(value, float) else value)

        self._change(what, do)
        if what == "length" and self.emote.length != round(value, 2):
            self._show_about()
            self.tell("The last frame is there. Move or delete it first")

    def _here(self, emote: Emote) -> Frame:
        return emote.frames[emote.add_frame(self.now)]

    def _set_part(self, key: str, values: Tuple[float, ...]) -> None:
        self.stop()

        def do(emote: Emote) -> None:
            frame = self._here(emote)
            # A part that is named only once stays like that all the time, which nobody expects
            if frame is not emote.frames[0] and not any(key in f.parts for f in emote.frames):
                emote.frames[0].parts[key] = tuple(map(float, emotes.PARTS[key].rest))
            frame.parts[key] = tuple(map(float, values))

        self._try(f"{key} {self.now}", do)

    def _try(self, what: str, do: Callable[[Emote], None]) -> None:
        try:
            self._change(what, do)
        except Problem as exc:
            self.tell(str(exc))

    def _forget_part(self, key: str) -> None:
        number = self.emote.frame_at(self.now)
        if number is not None:
            self._change("", lambda emote: emote.frames[number].parts.pop(key, None) and None)

    def _mirror(self) -> None:
        self.stop()
        values = emotes.mirrored(self.moves.at(self.now))

        def do(emote: Emote) -> None:
            self._here(emote).parts.update(values)

        self._try("", do)

    def _ease_chosen(self, row: Adw.ComboRow, _pspec: Any) -> None:
        number = self.emote.frame_at(self.now)
        if not self._filling and number is not None:
            self._change("", lambda emote: setattr(emote.frames[number], "ease", emotes.EASES[row.get_selected()]))

    def _add_frame(self) -> None:
        """It keeps the pose of this moment, so that only what you change moves."""
        self.stop()
        values = self.moves.at(self.now)
        self._try("", lambda emote: self._here(emote).parts.update({k: tuple(round(n, 1) for n in v) for k, v in values.items()}))

    def _delete_frame(self) -> None:
        self.stop()
        number = self.emote.frame_at(self.now)
        if number is not None and len(self.emote.frames) > 1:
            self._change("", lambda emote: emote.frames.pop(number) and None)

    def _move_frame(self, number: int, seconds: float) -> int:
        self._change("move", lambda emote: setattr(self, "_moved", emote.move_frame(number, seconds)))
        self.now = self.emote.frames[self._moved].time
        self._show_moment()
        return self._moved

    def _frame_dropped(self) -> None:
        self._last_change = ("", 0.0)

    # Showing

    def _show_all(self) -> None:
        self._show_about()
        self._show_moment()
        self._show_title()
        self._show_sound()

    def _show_about(self) -> None:
        self._filling = True
        self.name_row.set_text(self.emote.name)
        self.loop_row.set_active(self.emote.loop)
        self.length_row.set_value(self.emote.length)
        self.start_row.set_value(self.emote.sound_start)
        self._filling = False

    def _show_moment(self) -> None:
        """The pose, and what the frame that is there says about it."""
        values = self.moves.at(self.now) if self.emote.loop is False or self.now < self.emote.length else self.moves.at(0)
        number = self.emote.frame_at(self.now)
        frame = self.emote.frames[number] if number is not None else None
        self.preview.show_values(values)
        self.timeline.show_emote(self.emote, self.now)
        count = len(self.emote.frames)
        self.clock.set_label(f"{clock(self.now)} of {clock(self.emote.length)}" + (f", frame {number + 1} of {count}" if number is not None else ""))
        self.frame_button.set_sensitive(frame is None)
        self.delete_button.set_sensitive(frame is not None and count > 1)
        self.undo_button.set_sensitive(bool(self._before))
        self.redo_button.set_sensitive(bool(self._after))
        self.pose_group.set_description(f"Frame {number + 1}" if number is not None else "Between two frames. Change something to make a frame here")
        self._filling = True
        self.ease_row.set_sensitive(frame is not None)
        self.ease_row.set_selected(emotes.EASES.index(frame.ease) if frame else 0)
        self._filling = False
        for key, row in self.parts.items():
            row.fill(values.get(key), frame is not None and key in frame.parts)

    def _key(self, _controller: Any, key: int, _code: int, state: Gdk.ModifierType) -> bool:
        control = bool(state & Gdk.ModifierType.CONTROL_MASK)
        name = (Gdk.keyval_name(key) or "").lower()
        writing = isinstance(self.get_focus(), (Gtk.Text, Gtk.TextView))
        if control and not (writing and name == "z"):
            do = {"s": self.save, "o": self.choose, "n": self.new, "z": self.redo if state & Gdk.ModifierType.SHIFT_MASK else self.undo, "y": self.redo, "w": self.close}.get(name)
        elif writing or control or isinstance(self.get_focus(), Gtk.Scale):
            do = None
        else:
            do = {"space": self.play, "left": lambda: self._step(-1), "right": lambda: self._step(1), "delete": self._delete_frame}.get(name)
        if name == "space" and isinstance(self.get_focus(), (Gtk.Button, Gtk.Switch)) and self.get_focus() is not self.play_button:
            return False
        if do is None:
            return False
        do()
        return True

    def _on_close(self, _window: Any) -> bool:
        if not self.closed and self.busy:
            self.tell("One moment, it is still being added")
            return True
        if not self.closed and self.changed():
            self._leave(self._close_now)
            return True
        self._end()
        return False

    def _close_now(self) -> None:
        self._end()
        self.close()

    def _end(self) -> None:
        self.stop()
        self.closed = True
        self.reading = 0
        if self._wait:
            GLib.source_remove(self._wait)
            self._wait = 0
        if self.sound is not None:
            self.sound.close()
            self.sound = None
        self.sound_saved = None
        self.saved = self.emote.write()

