"""What is playing, on a phone with KDE Connect or on this computer, and the buttons for it.

Programs that play something offer the same controls over D-Bus (MPRIS), and KDE Connect adds the ones of the phone.
music_windows.py does the same on Windows.
`launcher.py --music` is started by Pi Client: it writes what is playing as lines of JSON and reads orders the same way.
"""

from __future__ import annotations

import base64
import json
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from gi.repository import Gio, GLib

BUS = "org.freedesktop.DBus"
PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
PROPERTIES = "org.freedesktop.DBus.Properties"
KDE = "org.kde.kdeconnect"
DEVICES = "/modules/kdeconnect/devices/"
REPEATS = ["None", "Playlist", "Track"]
VOLUME_EVERY = 100  # milliseconds; a slider would send far more
BIGGEST_COVER = 10_000_000  # bytes
GAME_COVER = 96  # pixels
PICTURES: Dict[str, bytes] = {}  # those without an address of their own, by the name they got here


class Player:
    def __init__(self, name: str) -> None:
        self.name = name
        self.app = ""
        self.phone = ""  # the device's name in KDE Connect
        self.battery = -1
        self.charging = False
        self.facts: Dict[str, Any] = {}
        self.song: Dict[str, Any] = {}
        self.at = 0.0  # milliseconds, at the moment `told`
        self.told = 0.0
        self.since = 0.0  # when it began to play
        self.loud = 0.5  # the volume from before it was muted
        self.watches: List[int] = []

    @property
    def playing(self) -> bool:
        return self.facts.get("PlaybackStatus") == "Playing"

    @property
    def length(self) -> int:
        return max(0, int(self.song.get("mpris:length") or 0) // 1000)

    @property
    def volume(self) -> float:
        """-1 if it can't be changed."""
        volume = self.facts.get("Volume")
        return min(1.0, max(0.0, float(volume))) if isinstance(volume, (int, float)) else -1.0

    def position(self) -> int:
        at = self.at + ((time.monotonic() - self.told) * 1000 * float(self.facts.get("Rate") or 1) if self.playing else 0)
        return int(max(0, min(at, self.length) if self.length else at))

    def text(self, key: str) -> str:
        value = self.song.get(key)
        return ", ".join(map(str, value)) if isinstance(value, list) else str(value or "")

    def state(self) -> Dict[str, Any]:
        can = self.facts.get
        return {
            "id": self.name,
            "title": self.text("xesam:title") or self.app,
            "artist": self.text("xesam:artist"),
            "album": self.text("xesam:album"),
            "cover": self.text("mpris:artUrl"),
            "app": self.app,
            "phone": self.phone,
            "battery": self.battery,
            "charging": self.charging,
            "playing": self.playing,
            "at": self.position(),
            "length": self.length,
            "volume": self.volume,
            "next": bool(can("CanGoNext")),
            "previous": bool(can("CanGoPrevious")),
            "seek": bool(can("CanSeek")) and self.length > 0,
            "shuffle": can("Shuffle") if isinstance(can("Shuffle"), bool) else None,
            "repeat": can("LoopStatus") if can("LoopStatus") in REPEATS else None,
        }


class Players:
    """For the thread of the main loop only. `changed` is called when something else is worth showing."""

    def __init__(self, changed: Callable[[], None], bus: Optional[Gio.DBusConnection] = None, connect: bool = True) -> None:
        self._changed = changed
        self.all: Dict[str, Player] = {}
        self.picked = ""
        self._last = ""
        self._volume: Optional[float] = None
        self._volume_timer = 0
        self._bus = bus
        if not connect:
            return
        if bus is None:
            try:
                self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error:
                return
        self._direct = self._bus.get_unique_name() is None  # the tests have no bus in between
        self._watch(BUS, BUS, "NameOwnerChanged", self._on_owner)
        self._watch(KDE, KDE + ".device.battery", "refreshed", lambda _args: self._read_phones())
        self._call(BUS, "/org/freedesktop/DBus", BUS, "ListNames", None, self._on_names)

    # D-Bus

    def _watch(self, sender: str, interface: str, signal: str, then: Callable[[Any], None], path: Optional[str] = None) -> int:
        return self._bus.signal_subscribe(
            None if self._direct else sender, interface, signal, path, None, Gio.DBusSignalFlags.NONE, lambda *a: then(a[5].unpack())
        )

    def _call(self, name: str, path: str, interface: str, method: str, args: Optional[GLib.Variant], then: Callable[[Any], None]) -> None:
        def _finish(bus: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
            try:
                reply = bus.call_finish(result)
            except GLib.Error:
                return  # it ended, or can't do this
            then(reply.unpack())

        self._bus.call(name, path, interface, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, _finish)

    def _on_names(self, reply: Any) -> None:
        for name in reply[0]:
            self._add(name)

    def _on_owner(self, args: Any) -> None:
        name, _old, new = args
        if new:
            self._add(name)
        elif name in self.all:
            for watch in self.all.pop(name).watches:
                self._bus.signal_unsubscribe(watch)
            self._changed()

    def _add(self, name: str) -> None:
        if not name.startswith(PREFIX) or name in self.all or name == PREFIX + "playerctld":  # that one repeats the others
            return
        player = self.all[name] = Player(name)

        def _news(args: Any) -> None:
            if args[0] == PLAYER:
                self._read(player)

        def _jumped(args: Any) -> None:
            player.at, player.told = args[0] / 1000, time.monotonic()
            self._changed()

        player.watches = [
            self._watch(name, PROPERTIES, "PropertiesChanged", _news, PATH),
            self._watch(name, PLAYER, "Seeked", _jumped, PATH),
        ]

        def _on_root(reply: Any) -> None:
            player.app = str(reply[0].get("Identity") or name.removeprefix(PREFIX).split(".")[0])
            if ".kdeconnect." in name:
                self._read_phones()
            self._changed()

        self._call(name, PATH, PROPERTIES, "GetAll", GLib.Variant("(s)", ("org.mpris.MediaPlayer2",)), _on_root)
        self._read(player)

    def _read(self, player: Player) -> None:
        def _done(reply: Any) -> None:
            facts = reply[0]
            was = player.playing
            player.facts = facts
            player.song = facts.get("Metadata") or {}
            player.at, player.told = (facts.get("Position") or 0) / 1000, time.monotonic()
            if player.playing and not was:
                player.since = player.told
            self._changed()

        self._call(player.name, PATH, PROPERTIES, "GetAll", GLib.Variant("(s)", (PLAYER,)), _done)

    def look(self, on: bool) -> None:
        """Someone looks at it, or no longer does."""

    def refresh(self) -> None:
        """Players don't tell where they are in a song, so ask now and then while someone looks."""
        now = self.current()
        if now:
            self._read(now)

    def _read_phones(self) -> None:
        """KDE Connect calls a player "App - Phone"."""

        def _on_devices(reply: Any) -> None:
            for device, name in reply[0].items():
                mine = [p for p in self.all.values() if ".kdeconnect." in p.name and (p.app.endswith(f" - {name}") or p.phone == name)]
                for player in mine:
                    player.phone = name
                    player.app = player.app.removesuffix(f" - {name}")
                if mine:
                    self._call(KDE, f"{DEVICES}{device}/battery", PROPERTIES, "GetAll", GLib.Variant("(s)", (KDE + ".device.battery",)),
                               lambda reply, mine=mine: _on_battery(reply, mine))  # fmt: skip

        def _on_battery(reply: Any, mine: List[Player]) -> None:
            for player in mine:
                player.battery = int(reply[0].get("charge", -1))
                player.charging = bool(reply[0].get("isCharging"))
            self._changed()

        self._call(KDE, "/modules/kdeconnect", KDE + ".daemon", "deviceNames", GLib.Variant("(bb)", (True, True)), _on_devices)

    # What to show

    def current(self) -> Optional[Player]:
        """The one the player chose, else what began last, else what was shown before."""
        found = self.all.get(self.picked)
        if found is None:
            shown = [p for p in self.all.values() if p.facts]
            found = max(shown, key=lambda p: (p.playing, p.since if p.playing else 0, p.name == self._last, bool(p.phone)), default=None)
        self._last = found.name if found else ""
        return found

    def order(self, what: str, value: Any = None) -> None:
        """pick, toggle, next, previous, seek (milliseconds), volume (0 to 1), mute, shuffle or repeat."""
        if what == "pick":
            self.picked = str(value)
            self.refresh()
            self._changed()
            return
        now = self.current()
        if now is None:
            return
        if what == "toggle":
            now.at, now.told = now.position(), time.monotonic()
            now.facts["PlaybackStatus"] = "Paused" if now.playing else "Playing"  # the answer of a phone takes a moment
            self._do(now, "PlayPause")
        elif what in ("next", "previous"):
            self._do(now, what.capitalize())
        elif what == "seek":
            goal = max(0, min(int(value), now.length))
            track = str(now.song.get("mpris:trackid") or "")
            if GLib.Variant.is_object_path(track):
                self._do(now, "SetPosition", GLib.Variant("(ox)", (track, goal * 1000)))
            else:
                self._do(now, "Seek", GLib.Variant("(x)", ((goal - now.position()) * 1000,)))
            now.at, now.told = goal, time.monotonic()
        elif what == "mute" and now.volume >= 0:
            if now.volume > 0:
                now.loud = now.volume
            self.order("volume", 0.0 if now.volume > 0 else now.loud)
            return
        elif what == "volume" and now.volume >= 0:
            now.facts["Volume"] = self._volume = max(0.0, min(1.0, float(value)))
            if not self._volume_timer:
                self._send_volume(now)
                self._volume_timer = GLib.timeout_add(VOLUME_EVERY, self._send_volume, now)
        elif what == "shuffle" and isinstance(now.facts.get("Shuffle"), bool):
            now.facts["Shuffle"] = not now.facts["Shuffle"]
            self._set(now, "Shuffle", GLib.Variant("b", now.facts["Shuffle"]))
        elif what == "repeat" and now.facts.get("LoopStatus") in REPEATS:
            now.facts["LoopStatus"] = REPEATS[(REPEATS.index(now.facts["LoopStatus"]) + 1) % len(REPEATS)]
            self._set(now, "LoopStatus", GLib.Variant("s", now.facts["LoopStatus"]))
        self._changed()

    def _send_volume(self, player: Player) -> bool:
        if self._volume is None:
            self._volume_timer = 0
            return False
        self._set(player, "Volume", GLib.Variant("d", self._volume))
        self._volume = None
        return True

    def _do(self, player: Player, method: str, args: Optional[GLib.Variant] = None) -> None:
        self._call(player.name, PATH, PLAYER, method, args, lambda _reply: None)

    def _set(self, player: Player, name: str, value: GLib.Variant) -> None:
        self._call(player.name, PATH, PROPERTIES, "Set", GLib.Variant("(ssv)", (PLAYER, name, value)), lambda _reply: None)


def open_players(changed: Callable[[], None]) -> Players:
    """The right ones for this system."""
    if sys.platform == "win32":
        from .music_windows import WindowsPlayers

        return WindowsPlayers(changed)
    return Players(changed)


def cover(address: str, size: int) -> Optional[Any]:
    """The picture of a song as a square GdkPixbuf.Pixbuf. Takes a while, so not for the thread of a window."""
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    from .media import MediaError, check_public

    try:
        parts = urllib.parse.urlsplit(address)
        if parts.scheme == "memory":
            data = PICTURES.get(address, b"")
        elif parts.scheme == "file":
            with Path(GLib.filename_from_uri(address)[0]).open("rb") as file:
                data = file.read(BIGGEST_COVER + 1)
        elif parts.scheme == "https":
            check_public(address)  # a web page may have chosen it
            with urllib.request.urlopen(address, timeout=10) as answer:
                data = answer.read(BIGGEST_COVER + 1)
        else:
            return None
        if len(data) > BIGGEST_COVER:
            return None
        whole = GdkPixbuf.Pixbuf.new_from_stream(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)), None)
        width, height = whole.get_width(), whole.get_height()
        side = min(width, height)
        square = whole.new_subpixbuf((width - side) // 2, (height - side) // 2, side, side)
        return square.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
    except (GLib.Error, OSError, ValueError, MediaError):
        return None


def colors(picture: Any) -> bytes:
    """Three bytes for each pixel, without the gaps between the rows."""
    data, row, parts = picture.get_pixels(), picture.get_rowstride(), picture.get_n_channels()
    lines = (data[y * row : y * row + picture.get_width() * parts] for y in range(picture.get_height()))
    return b"".join(line if parts == 3 else bytes(b for i, b in enumerate(line) if i % 4 != 3) for line in lines)


def for_game() -> int:
    """`launcher.py --music`"""
    from .media import _lines

    loop = GLib.MainLoop()
    sent: Dict[str, Any] = {"state": None, "cover": ""}
    writing = threading.Lock()

    def _write(message: Dict[str, Any]) -> None:
        try:
            with writing:
                sys.stdout.write(json.dumps(message) + "\n")
                sys.stdout.flush()
        except OSError:
            loop.quit()  # the game is gone

    def _send_cover(address: str) -> None:
        picture = cover(address, GAME_COVER) if address else None
        _write({"t": "cover", "of": address, "data": base64.b64encode(colors(picture)).decode() if picture else ""})

    def _send() -> bool:
        nonlocal waiting
        waiting = False
        now = players.current()
        state = now.state() if now else None
        others = [{"id": p.name, "name": p.app + (f" ({p.phone})" if p.phone else "")} for p in players.all.values() if p.app]
        _write({"t": "now", "now": state, "players": others})
        address = state["cover"] if state else ""
        if address != sent["cover"]:
            sent["cover"] = address
            threading.Thread(target=_send_cover, args=(address,), daemon=True).start()
        return False

    waiting = False

    def _changed() -> None:
        nonlocal waiting
        if not waiting:  # several news often come together
            waiting = True
            GLib.timeout_add(30, _send)

    def _listen() -> None:
        for line in _lines():
            try:
                order = json.loads(line)
                what, value = str(order["do"]), order.get("value")
            except (ValueError, KeyError, TypeError):
                continue
            GLib.idle_add(lambda what=what, value=value: (players.refresh() if what == "refresh" else players.order(what, value), False)[1])
        GLib.idle_add(loop.quit)

    players = open_players(_changed)
    players.look(True)
    _changed()
    threading.Thread(target=_listen, daemon=True).start()
    loop.run()
    return 0
