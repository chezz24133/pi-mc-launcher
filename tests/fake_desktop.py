"""A stand-in for the desktop's notification service, on a private connection. Nothing appears on the screen."""

from __future__ import annotations

import tempfile

from gi.repository import Gio, GLib

XML = """<node><interface name="org.freedesktop.Notifications">
<method name="GetCapabilities"><arg type="as" direction="out"/></method>
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
</interface></node>"""
NAME, PATH = "org.freedesktop.Notifications", "/org/freedesktop/Notifications"


class Desktop:
    def __init__(self) -> None:
        self.shown: dict[int, dict] = {}
        self.log: list[str] = []
        self.sent = 0
        self._last = 0
        self._ends: list[Gio.DBusConnection] = []
        folder = tempfile.mkdtemp(prefix="pimc-bus-")
        self._server = Gio.DBusServer.new_sync(f"unix:dir={folder}", Gio.DBusServerFlags.NONE, Gio.dbus_generate_guid(), None, None)
        self._server.connect("new-connection", self._on_connection)
        self._server.start()
        opened: list[Gio.DBusConnection] = []
        Gio.DBusConnection.new_for_address(
            self._server.get_client_address(),
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT,
            None,
            None,
            lambda _o, result: opened.append(Gio.DBusConnection.new_for_address_finish(result)),
        )
        while not (opened and self._ends):
            GLib.MainContext.default().iteration(True)
        self.bus = opened[0]

    def _on_connection(self, _server: Gio.DBusServer, connection: Gio.DBusConnection) -> bool:
        self._ends.append(connection)
        connection.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], self._on_call, None, None)
        return True

    def _on_call(self, _bus, _sender, _path, _interface, method, args, call) -> None:
        if method == "GetCapabilities":
            call.return_value(GLib.Variant("(as)", (["actions", "body", "body-markup"],)))
        elif method == "Notify":
            _app, number, icon, title, body, actions, hints, _time = args.unpack()
            if number not in self.shown:
                self._last += 1
                number = self._last
            self.sent += 1
            self.shown[number] = {"title": title, "body": body, "buttons": actions[::2], "hints": hints, "icon": icon}
            self.log.append(title)
            call.return_value(GLib.Variant("(u)", (number,)))
        else:
            self.shown.pop(args.unpack()[0], None)
            call.return_value(None)

    def click(self, title: str, button: str = "default") -> None:
        number = next(n for n, note in self.shown.items() if note["title"] == title)
        for name, value in (("ActivationToken", f"token-{number}"), ("ActionInvoked", button)):
            self._ends[0].emit_signal(None, PATH, NAME, name, GLib.Variant("(us)", (number, value)))

    def titles(self) -> list[str]:
        return [note["title"] for note in self.shown.values()]


def settle(milliseconds: int = 150) -> None:
    loop = GLib.MainLoop()
    GLib.timeout_add(milliseconds, loop.quit)
    loop.run()
