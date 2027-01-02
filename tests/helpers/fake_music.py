"""Stand-ins for music players, on a private connection: nothing here touches the music of this computer."""

from __future__ import annotations

import sys
from typing import Optional

from fake_desktop import peers
from gi.repository import Gio, GLib

KDE = "org.kde.kdeconnect"
PHONE = "org.mpris.MediaPlayer2.kdeconnect.mpris_1"
LOCAL = "org.mpris.MediaPlayer2.local"
P = "org.mpris.MediaPlayer2.Player"
XML = """<node>
<interface name="org.freedesktop.DBus"><method name="ListNames"><arg type="as" direction="out"/></method></interface>
<interface name="org.kde.kdeconnect.daemon"><method name="deviceNames"><arg type="b" direction="in"/><arg type="b" direction="in"/>
<arg type="a{ss}" direction="out"/></method></interface>
<interface name="org.kde.kdeconnect.device.battery"><property name="charge" type="i" access="read"/><property name="isCharging" type="b" access="read"/></interface>
<interface name="org.mpris.MediaPlayer2"><property name="Identity" type="s" access="read"/></interface>
<interface name="org.mpris.MediaPlayer2.Player"><method name="PlayPause"/><method name="Next"/><method name="Previous"/>
<method name="SetPosition"><arg type="o" direction="in"/><arg type="x" direction="in"/></method></interface>
<interface name="org.freedesktop.DBus.Properties"><method name="GetAll"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
<method name="Set"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/></method></interface>
</node>"""


def song(title: str, cover: str = "") -> GLib.Variant:
    facts = {"xesam:title": GLib.Variant("s", title), "xesam:artist": GLib.Variant("as", ["One", "Two"]), "xesam:album": GLib.Variant("s", "Album"),
             "mpris:length": GLib.Variant("x", 180_000_000), "mpris:trackid": GLib.Variant("o", "/song/1")}  # fmt: skip
    return GLib.Variant("a{sv}", {**facts, **({"mpris:artUrl": GLib.Variant("s", cover)} if cover else {})})


def facts(title: str, playing: bool, cover: str = "", **more: GLib.Variant) -> dict:
    yes = GLib.Variant("b", True)
    return {"PlaybackStatus": GLib.Variant("s", "Playing" if playing else "Paused"), "Metadata": song(title, cover), "Volume": GLib.Variant("d", 0.8),
            "Position": GLib.Variant("x", 60_000_000), "CanGoNext": yes, "CanGoPrevious": yes, "CanSeek": yes, **more}  # fmt: skip


class Music:
    """On a private connection, or on a real `bus` that only the test uses."""

    def __init__(self, cover: str = "", bus: Optional[Gio.DBusConnection] = None) -> None:
        self.apps = {PHONE: "YouTube Music - Test Phone", LOCAL: "Local"}
        self.facts = {
            PHONE: facts("On the phone", True, cover),
            LOCAL: facts("On the computer", False, Shuffle=GLib.Variant("b", False), LoopStatus=GLib.Variant("s", "None")),
        }
        self.done: list[tuple] = []
        self.battery = 38
        self.on_order = lambda *_args: None
        if bus is None:
            self.bus, self.end, self._server = peers(self._serve)
        else:
            self.end = bus
            self._serve(bus)
            for name in (KDE, *self.apps):
                Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)

    def _serve(self, end: Gio.DBusConnection) -> None:
        kinds = {i.name: i for i in Gio.DBusNodeInfo.new_for_xml(XML).interfaces}
        end.add_filter(self._filter)
        for path, name in (("/org/freedesktop/DBus", "org.freedesktop.DBus"), ("/modules/kdeconnect", "org.kde.kdeconnect.daemon")):
            end.register_object(path, kinds[name], self._on_call, None, None)

    def _filter(self, end: Gio.DBusConnection, message: Gio.DBusMessage, incoming: bool) -> Gio.DBusMessage:
        """The players all have the same path, and only differ in whom the message is for."""
        path = message.get_path() or ""
        if not incoming or message.get_message_type() != Gio.DBusMessageType.METHOD_CALL or not (path.endswith("/battery") or "mpris" in path):
            return message
        body = message.get_body()
        args = body.unpack() if body else ()
        name, member, reply = message.get_destination(), message.get_member(), None
        if member == "GetAll":
            if args[0].endswith("battery"):
                reply = {"charge": GLib.Variant("i", self.battery), "isCharging": GLib.Variant("b", True)}
            elif args[0] == P:
                reply = self.facts[name]
            else:
                reply = {"Identity": GLib.Variant("s", self.apps[name])}
        else:
            self.done.append((name, member, *args))
            self.on_order(name.split(".")[3], member, *args)
        answer = Gio.DBusMessage.new_method_reply(message)
        if reply is not None:
            answer.set_body(GLib.Variant("(a{sv})", (reply,)))
        end.send_message(answer, Gio.DBusSendMessageFlags.NONE)
        return None

    def _on_call(self, _bus, _sender, _path, _interface, method, _args, call) -> None:
        if method == "ListNames":
            call.return_value(GLib.Variant("(as)", (["org.example.Other", "org.mpris.MediaPlayer2.playerctld", *self.apps],)))
        else:
            call.return_value(GLib.Variant("(a{ss})", ({"abc123": "Test Phone"},)))

    def change(self, name: str, **more: GLib.Variant) -> None:
        self.facts[name].update(more)
        args = GLib.Variant("(sa{sv}as)", (P, more, []))
        self.end.emit_signal(None, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "PropertiesChanged", args)

    def leave(self, name: str) -> None:
        self.end.emit_signal(None, "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameOwnerChanged", GLib.Variant("(sss)", (name, ":1.5", "")))


if __name__ == "__main__":  # for the real games: fake_music.py COVER, with a session bus of their own
    music = Music(sys.argv[1], Gio.bus_get_sync(Gio.BusType.SESSION, None))
    music.on_order = lambda *args: print(*args, flush=True)
    GLib.MainLoop().run()
