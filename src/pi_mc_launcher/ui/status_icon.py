"""The icon in the top bar (Linux) or next to the clock (Windows) while the launcher runs without its window.

On Linux this is the StatusNotifierItem of KDE, which Ubuntu shows too, and most other desktops with an extension. Without
it there is no icon, and everything else works the same.
"""

from __future__ import annotations

import sys
from typing import Any, Callable, List, Optional, Tuple

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

NAME = "PiMC Launcher"
WATCHER, WATCHER_PATH = "org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher"
ITEM, ITEM_PATH = "org.kde.StatusNotifierItem", "/StatusNotifierItem"
MENU, MENU_PATH = "com.canonical.dbusmenu", "/StatusNotifierItem/Menu"
SIZES = (22, 32, 48)
XML = f"""<node><interface name="{ITEM}">
<property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/><property name="Title" type="s" access="read"/>
<property name="Status" type="s" access="read"/><property name="WindowId" type="i" access="read"/>
<property name="IconName" type="s" access="read"/><property name="IconThemePath" type="s" access="read"/>
<property name="IconPixmap" type="a(iiay)" access="read"/><property name="OverlayIconName" type="s" access="read"/>
<property name="AttentionIconName" type="s" access="read"/><property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
<property name="ItemIsMenu" type="b" access="read"/><property name="Menu" type="o" access="read"/>
<method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
<method name="ProvideXdgActivationToken"><arg type="s" direction="in"/></method>
</interface><interface name="{MENU}">
<property name="Version" type="u" access="read"/><property name="TextDirection" type="s" access="read"/>
<property name="Status" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
<arg type="u" direction="out"/><arg type="(ia{{sv}}av)" direction="out"/></method>
<method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{{sv}})" direction="out"/></method>
<method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/></method>
<method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/></method>
</interface></node>"""
Choice = Tuple[str, Callable[[str], None]]  # the text, and what to do. It gets a token to come to the front with


def pixels(file: str) -> List[Tuple[int, int, bytes]]:
    """The icon as the desktop wants it: alpha, red, green and blue of each pixel."""
    found = []
    for size in SIZES:
        try:
            picture = GdkPixbuf.Pixbuf.new_from_file_at_size(file, size, size).add_alpha(False, 0, 0, 0)
        except GLib.Error:
            continue
        w, h, row, raw = picture.get_width(), picture.get_height(), picture.get_rowstride(), picture.get_pixels()
        out = bytearray(w * h * 4)
        for y in range(h):
            line = raw[y * row : y * row + w * 4]
            for channel, place in ((3, 0), (0, 1), (1, 2), (2, 3)):
                out[y * w * 4 + place : (y + 1) * w * 4 : 4] = line[channel::4]
        found.append((w, h, bytes(out)))
    return found


class LinuxIcon:
    def __init__(self, app_id: str, file: str, choices: List[Choice], bus: Optional[Gio.DBusConnection] = None) -> None:
        self._app_id, self._file, self._choices = app_id, file, choices  # without a file, the desktop knows the icon by its name
        self._private = bus is not None  # the tests have no bus in between
        self._bus = bus
        self._objects: List[int] = []
        self._watch = 0
        self._token = ""

    def show(self) -> None:
        if self._objects:
            return
        try:
            if not self._private:  # a connection of its own: every desktop takes the icon away when that ends
                address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
                kind = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
                self._bus = Gio.DBusConnection.new_for_address_sync(address, kind, None, None)
            for path, about in zip((ITEM_PATH, MENU_PATH), Gio.DBusNodeInfo.new_for_xml(XML).interfaces):
                self._objects.append(self._bus.register_object(path, about, self._on_call, self._on_get, None))
        except GLib.Error:
            self.hide()
            return
        if self._private:
            self._register()
        else:  # it can come later than the launcher, which starts at login, and again after a crash
            self._watch = Gio.bus_watch_name_on_connection(self._bus, WATCHER, Gio.BusNameWatcherFlags.NONE, lambda *_a: self._register(), None)

    def _register(self) -> None:
        name = None if self._private else WATCHER
        args = GLib.Variant("(s)", (ITEM_PATH,))
        self._bus.call(name, WATCHER_PATH, WATCHER, "RegisterStatusNotifierItem", args, None, Gio.DBusCallFlags.NONE, 5000, None, self._registered)

    @staticmethod
    def _registered(bus: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
        try:
            bus.call_finish(result)
        except GLib.Error:
            pass  # this desktop has no place for it

    def hide(self) -> None:
        if self._watch:
            Gio.bus_unwatch_name(self._watch)
            self._watch = 0
        for number in self._objects:
            self._bus.unregister_object(number)
        self._objects = []
        if self._bus and not self._private:
            self._bus.close(None, None)
            self._bus = None

    close = hide

    def _on_get(self, _bus: Any, _sender: str, _path: str, interface: str, name: str) -> GLib.Variant:
        if interface == MENU:
            return {
                "Version": GLib.Variant("u", 3),
                "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "normal"),
                "IconThemePath": GLib.Variant("as", []),
            }[name]
        return {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", self._app_id),
            "Title": GLib.Variant("s", NAME),
            "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("i", 0),
            "IconName": GLib.Variant("s", "" if self._file else self._app_id),
            "IconThemePath": GLib.Variant("s", ""),
            "IconPixmap": GLib.Variant("a(iiay)", pixels(self._file) if self._file else []),
            "OverlayIconName": GLib.Variant("s", ""),
            "AttentionIconName": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], NAME, "Runs in the background")),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", MENU_PATH),
        }[name]

    def _properties(self, number: int) -> dict:
        if number == 0:
            return {"children-display": GLib.Variant("s", "submenu")}
        if 0 < number <= len(self._choices):
            return {"label": GLib.Variant("s", self._choices[number - 1][0]), "enabled": GLib.Variant("b", True), "visible": GLib.Variant("b", True)}
        return {}

    def _on_call(self, _bus: Any, _sender: str, _path: str, interface: str, method: str, args: GLib.Variant, call: Any) -> None:
        given, answer = args.unpack(), None
        if interface == ITEM:
            if method == "ProvideXdgActivationToken":
                self._token = given[0]
            elif method in ("Activate", "SecondaryActivate"):
                self._choose(1)
        elif method == "GetLayout":
            lines = [GLib.Variant("(ia{sv}av)", (n, self._properties(n), [])) for n in range(1, len(self._choices) + 1)] if given[0] == 0 else []
            answer = GLib.Variant("(u(ia{sv}av))", (1, (given[0], self._properties(given[0]), lines)))
        elif method == "GetGroupProperties":
            numbers = given[0] or range(len(self._choices) + 1)
            answer = GLib.Variant("(a(ia{sv}))", ([(n, self._properties(n)) for n in numbers],))
        elif method == "GetProperty":
            answer = GLib.Variant("(v)", (self._properties(given[0]).get(given[1], GLib.Variant("s", "")),))
        elif method == "AboutToShow":
            answer = GLib.Variant("(b)", (False,))
        elif method == "AboutToShowGroup":
            answer = GLib.Variant("(aiai)", ([], []))
        elif method == "EventGroup":
            for number, kind, _data, _time in given[0]:
                self._event(number, kind)
            answer = GLib.Variant("(ai)", ([],))
        elif method == "Event":
            self._event(given[0], given[1])
        call.return_value(answer)

    def _event(self, number: int, kind: str) -> None:
        if kind == "clicked" and 0 < number <= len(self._choices):
            self._choose(number)

    def _choose(self, number: int) -> None:
        token, self._token = self._token, ""
        GLib.idle_add(lambda: (self._choices[number - 1][1](token), False)[1])  # after the answer, as this may end the launcher


class WindowsIcon:
    def __init__(self, choices: List[Choice]) -> None:
        self._choices = choices
        self._tray: Any = None

    def show(self) -> None:
        if self._tray is None:
            from .windows_tray import Tray

            try:
                self._tray = Tray(lambda: self._choose(0), [text for text, _do in self._choices], self._choose, "PiMcLauncherIcon")
            except OSError:
                return
        self._tray.stay()

    def _choose(self, number: int) -> None:
        GLib.idle_add(lambda: (self._choices[number][1](""), False)[1])

    def hide(self) -> None:
        if self._tray:
            self._tray.hide()

    def close(self) -> None:
        if self._tray:
            self._tray.close()
            self._tray = None


def make(app_id: str, file: str, choices: List[Choice]) -> Any:
    """The first choice is also a click on the icon itself."""
    return WindowsIcon(choices) if sys.platform == "win32" else LinuxIcon(app_id, file, choices)
