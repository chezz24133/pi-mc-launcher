"""The music button of the GTK launcher, with everything to control what plays on the phone or this computer."""

from __future__ import annotations

import sys
import threading
from typing import Any, Dict, List

from gi.repository import Gdk, GLib, Gtk, Pango

from ..multimedia.music import colors, cover, open_players

COVER = 220
REFRESH = 10  # half seconds


def clock(milliseconds: float) -> str:
    seconds = int(milliseconds) // 1000
    hours, minutes = seconds // 3600, seconds // 60 % 60
    return f"{hours}:{minutes:02}:{seconds % 60:02}" if hours else f"{minutes}:{seconds % 60:02}"


def volume_icon(volume: float) -> str:
    level = "muted" if volume <= 0 else "low" if volume < 0.34 else "medium" if volume < 0.67 else "high"
    return f"audio-volume-{level}-symbolic"


def battery_icon(percent: int, charging: bool) -> str:
    level = min(100, max(0, round(percent / 10) * 10))
    return f"battery-level-{level}{('-charged' if level == 100 else '-charging') if charging else ''}-symbolic"


class MusicButton(Gtk.MenuButton):
    def __init__(self) -> None:
        super().__init__(icon_name="audio-x-generic-symbolic", tooltip_text="Music")
        self.players = open_players(self._changed)
        self.shown_cover = ""
        self.ids: List[str] = []
        self.filling = False
        self.waiting = False
        self.ticks = 0
        self.timer = 0
        self.set_popover(self._build())
        self.get_popover().connect("map", lambda _p: self._opened())
        self.get_popover().connect("unmap", lambda _p: self._closed())

    # Building

    def _icon_button(self, icon: str, tip: str, what: str, *styles: str) -> Gtk.Button:
        button = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER)
        for style in ("circular", *(styles or ("flat",))):
            button.add_css_class(style)
        button.connect("clicked", lambda _b: self.players.order(what))
        return button

    def _build(self) -> Gtk.Popover:
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, overflow=Gtk.Overflow.HIDDEN)
        self.picture.set_size_request(COVER, COVER)
        self.picture.add_css_class("card")
        self.no_picture = Gtk.Image(icon_name="audio-x-generic-symbolic", pixel_size=72, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.no_picture.add_css_class("dim-label")
        art = Gtk.Overlay(child=self.picture, halign=Gtk.Align.CENTER)
        art.add_overlay(self.no_picture)

        def _label(*styles: str) -> Gtk.Label:
            label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=1, hexpand=True)  # as wide as the rest
            for style in styles:
                label.add_css_class(style)
            return label

        self.title, self.artist, self.album = _label("title-4"), _label(), _label("caption", "dim-label")

        self.seek = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, hexpand=True, adjustment=Gtk.Adjustment(lower=0, upper=1, step_increment=5000))
        self.seek.connect("change-value", self._on_seek)
        self.at, self.length = Gtk.Label(label="0:00", width_chars=5, xalign=0), Gtk.Label(label="0:00", width_chars=5, xalign=1)
        for label in (self.at, self.length):
            label.add_css_class("caption")
            label.add_css_class("numeric")
        times = Gtk.Box(spacing=2)
        for part in (self.at, self.seek, self.length):
            times.append(part)

        self.shuffle = self._icon_button("media-playlist-shuffle-symbolic", "Shuffle", "shuffle")
        self.previous = self._icon_button("media-skip-backward-symbolic", "Previous", "previous")
        self.play = self._icon_button("media-playback-start-symbolic", "Play", "toggle", "suggested-action")
        self.play.set_size_request(48, 48)
        self.next = self._icon_button("media-skip-forward-symbolic", "Next", "next")
        self.repeat = self._icon_button("media-playlist-repeat-symbolic", "Repeat", "repeat")
        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        for button in (self.shuffle, self.previous, self.play, self.next, self.repeat):
            buttons.append(button)

        self.mute = self._icon_button("audio-volume-high-symbolic", "Mute", "mute")
        self.volume = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, hexpand=True, adjustment=Gtk.Adjustment(lower=0, upper=1, step_increment=0.05))
        self.volume.connect("change-value", self._on_volume)
        self.percent = Gtk.Label(width_chars=5, xalign=1)
        self.percent.add_css_class("caption")
        self.percent.add_css_class("numeric")
        self.loudness = Gtk.Box(spacing=2)
        for part in (self.mute, self.volume, self.percent):
            self.loudness.append(part)

        self.where_icon, self.where = Gtk.Image(), _label("caption")
        self.where.set_xalign(0)
        self.battery_icon, self.battery = Gtk.Image(), Gtk.Label()
        self.battery.add_css_class("caption")
        self.source = Gtk.Box(spacing=6)
        for part in (self.where_icon, self.where, self.battery_icon, self.battery):
            self.source.append(part)
        self.pick_model = Gtk.StringList()
        self.pick = Gtk.DropDown(model=self.pick_model, tooltip_text="Which player to control")
        self.pick.connect("notify::selected", self._on_pick)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        main.set_size_request(290, -1)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for label in (self.title, self.artist, self.album):
            words.append(label)
        for part in (art, words, times, buttons, self.loudness, self.source, self.pick):
            main.append(part)

        nothing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=20, margin_bottom=20, margin_start=16, margin_end=16)
        nothing.append(Gtk.Image(icon_name="audio-x-generic-symbolic", pixel_size=48))
        heading = Gtk.Label(label="Nothing Is Playing")
        heading.add_css_class("title-4")
        nothing.append(heading)
        text = "Play something on this computer, or on a phone that is connected with KDE Connect."
        if sys.platform == "win32":
            text = "Play something on this computer, for example in Spotify or your browser."
        nothing.append(Gtk.Label(label=text, wrap=True, max_width_chars=30, justify=Gtk.Justification.CENTER))
        self.pages = Gtk.Stack(vhomogeneous=False, hhomogeneous=False)
        self.pages.add_named(nothing, "nothing")
        self.pages.add_named(main, "music")
        return Gtk.Popover(child=self.pages)

    # Showing

    def _opened(self) -> None:
        self.players.look(True)
        self.players.refresh()
        self._show()
        if not self.timer:
            self.timer = GLib.timeout_add(500, self._tick)

    def _closed(self) -> None:
        self.players.look(False)
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def _tick(self) -> bool:
        self.ticks += 1
        if self.ticks % REFRESH == 0:
            self.players.refresh()
        now = self.players.current()
        if now:
            self._show_time(now.position(), now.length)
        return True

    def _changed(self) -> None:
        if not self.waiting:
            self.waiting = True
            GLib.idle_add(self._show)

    def _show(self) -> bool:
        self.waiting = False
        player = self.players.current()
        now: Dict[str, Any] = player.state() if player else {}
        song = " • ".join(part for part in (now.get("title"), now.get("artist")) if part)
        self.set_tooltip_text(song or "Music")
        (self.add_css_class if now.get("playing") else self.remove_css_class)("accent")
        if not self.get_popover().get_mapped():
            return False
        self.pages.set_visible_child_name("music" if now else "nothing")
        if not now:
            return False
        self.title.set_text(now["title"])
        self.title.set_tooltip_text(now["title"])
        for label, text in ((self.artist, now["artist"]), (self.album, now["album"])):
            label.set_text(text)
            label.set_visible(bool(text))
        self._show_time(now["at"], now["length"])
        self.seek.set_sensitive(now["seek"])
        self.play.set_icon_name("media-playback-pause-symbolic" if now["playing"] else "media-playback-start-symbolic")
        self.play.set_tooltip_text("Pause" if now["playing"] else "Play")
        self.next.set_sensitive(now["next"])
        self.previous.set_sensitive(now["previous"])
        for button, value, on in ((self.shuffle, now["shuffle"], now["shuffle"]), (self.repeat, now["repeat"], now["repeat"] != "None")):
            button.set_visible(value is not None)
            (button.add_css_class if on else button.remove_css_class)("accent")
        self.repeat.set_icon_name("media-playlist-repeat-song-symbolic" if now["repeat"] == "Track" else "media-playlist-repeat-symbolic")
        self.loudness.set_visible(now["volume"] >= 0)
        self.volume.set_value(max(0, now["volume"]))
        self.percent.set_text(f"{max(0, now['volume']):.0%}")
        self.mute.set_icon_name(volume_icon(now["volume"]))
        self.mute.set_tooltip_text("Mute" if now["volume"] > 0 else "Sound on")
        self.where_icon.set_from_icon_name("phone-symbolic" if now["phone"] else "computer-symbolic")
        self.where.set_text(f"{now['app']} on {now['phone']}" if now["phone"] else now["app"])
        for part in (self.battery, self.battery_icon):
            part.set_visible(now["battery"] >= 0)
        self.battery_icon.set_from_icon_name(battery_icon(now["battery"], now["charging"]))
        self.battery.set_text(f"{now['battery']}%")
        self._show_players(now["id"])
        if now["cover"] != self.shown_cover:
            self.shown_cover = address = now["cover"]
            threading.Thread(target=self._load, args=(address,), daemon=True).start()
        return False

    def _show_time(self, at: int, length: int) -> None:
        self.seek.get_adjustment().set_upper(max(1, length))
        self.seek.set_value(at)
        self.at.set_text(clock(at))
        self.length.set_text(clock(length) if length else "")

    def _show_players(self, now: str) -> None:
        players = {p.name: p.app + (f" ({p.phone})" if p.phone else "") for p in self.players.all.values() if p.app}
        names = list(players.values())
        self.filling = True
        if list(players) != self.ids or names != [self.pick_model.get_string(i) for i in range(self.pick_model.get_n_items())]:
            self.ids = list(players)
            self.pick_model.splice(0, self.pick_model.get_n_items(), names)
        if now in self.ids:
            self.pick.set_selected(self.ids.index(now))
        self.filling = False
        self.pick.set_visible(len(names) > 1)

    def _load(self, address: str) -> None:
        picture = cover(address, COVER * 2) if address else None
        texture = None
        if picture:
            data, size = GLib.Bytes.new(colors(picture)), picture.get_width()
            texture = Gdk.MemoryTexture.new(size, size, Gdk.MemoryFormat.R8G8B8, data, size * 3)

        def _done() -> bool:
            if address == self.shown_cover:
                self.picture.set_paintable(texture)
                self.no_picture.set_visible(texture is None)
            return False

        GLib.idle_add(_done)

    # Changing

    def _on_seek(self, _scale: Gtk.Scale, _how: Gtk.ScrollType, value: float) -> bool:
        self.players.order("seek", value)
        return False

    def _on_volume(self, _scale: Gtk.Scale, _how: Gtk.ScrollType, value: float) -> bool:
        self.players.order("volume", value)
        return False

    def _on_pick(self, *_a: Any) -> None:
        if not self.filling and self.pick.get_selected() < len(self.ids):
            self.players.order("pick", self.ids[self.pick.get_selected()])
