"""Notifications of the desktop: the standard service on Linux, the ones with buttons on Windows.

Gio.Notification is not used, because GNOME drops it for apps without an installed menu entry (the AppImage), and
it does nothing on Windows.
"""

from __future__ import annotations

import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

from gi.repository import Gio, GLib

KINDS = {  # the ones the player can switch off, with the texts of the settings
    "messages": ("Messages", "Friends and your party write to you"),
    "requests": ("Requests", "Friend requests and party invitations"),
    "calls": ("Calls", "Someone calls you. The launcher rings either way"),
    "online": ("Friends Coming Online", "A friend opens the launcher or the game"),
    "downloads": ("Finished Downloads", "Games, mods and Java"),
}
NAME = "org.freedesktop.Notifications"
PATH = "/org/freedesktop/Notifications"
Click = Callable[[str, str], None]  # the button ("default" for the notification itself), and a token to come to the front with


class Notifier:
    """For the window's thread only. A notification replaces the one with the same key."""

    def __init__(self, app_id: str, icon: str = "", bus: Optional[Gio.DBusConnection] = None) -> None:
        self._app_id, self._icon, self._bus = app_id, icon, bus
        self._shown: Dict[str, _Shown] = {}
        self._tokens: Dict[int, str] = {}
        self._markup = False
        self._signals = 0
        self._tray: Any = None  # for a Windows without the newer ones
        self._toasts: Any = None
        self._tried = False

    def _connect(self) -> bool:
        if self._tried:
            return bool(self._bus or self._tray or self._toasts)
        self._tried = True
        if sys.platform == "win32":
            from .windows_toast import Toasts, register
            from .windows_tray import Tray

            try:
                register(self._app_id, self._icon)
                self._toasts = Toasts(self._app_id, self._toast_clicked, self._toast_gone)
                return True
            except (OSError, AttributeError):
                pass
            try:
                self._tray = Tray(self._tray_clicked)
            except OSError:
                pass
            return self._tray is not None
        try:
            self._bus = self._bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            self._bus = None
            return False
        sender = NAME if self._bus.get_unique_name() else None  # the tests have no bus in between
        self._signals = self._bus.signal_subscribe(sender, NAME, None, PATH, None, Gio.DBusSignalFlags.NONE, self._on_signal)
        self._call("GetCapabilities", None, "(as)", self._on_capabilities)
        return True

    def _call(self, method: str, args: Optional[GLib.Variant], reply: Optional[str], done: Callable[[Any], None]) -> None:
        def _finish(bus: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
            try:
                value = bus.call_finish(result)
            except GLib.Error:
                done(None)  # no notification service on this desktop
            else:
                done(value.unpack())

        kind = GLib.VariantType(reply) if reply else None
        self._bus.call(NAME, PATH, NAME, method, args, kind, Gio.DBusCallFlags.NONE, 5000, None, _finish)

    def _on_capabilities(self, reply: Optional[Tuple[List[str]]]) -> None:
        self._markup = bool(reply) and "body-markup" in reply[0]

    def show(
        self,
        key: str,
        title: str,
        body: str = "",
        click: Optional[Click] = None,
        buttons: Tuple[Tuple[str, str], ...] = (),
        sound: str = "",
        urgent: bool = False,
        brief: bool = False,
    ) -> None:
        """`urgent` stays until it is answered; `brief` doesn't stay in the desktop's list."""
        if not self._connect():
            return
        if self._toasts:
            self._shown[key] = _Shown(click)
            try:
                self._toasts.show(key, title, body, buttons, sound, urgent)
            except OSError:
                del self._shown[key]
            return
        if self._tray:
            self._shown = {key: _Shown(click)}  # there is room for one
            self._tray.show(title, body)
            return
        old = self._shown.get(key)
        new = self._shown[key] = _Shown(click)
        new.title, new.body, new.buttons = title, body, buttons
        new.hints = {
            "desktop-entry": GLib.Variant("s", self._app_id),
            "urgency": GLib.Variant("y", 2 if urgent else 1),
            "transient": GLib.Variant("b", brief),
        }
        if sound:
            new.hints["sound-name"] = GLib.Variant("s", sound)
        if old and old.sending:
            new.sending = True  # the answer to the old one brings the number to replace
            return
        new.number = old.number if old else 0
        self._send(key, new)

    def _send(self, key: str, shown: "_Shown") -> None:
        shown.sending = True
        actions = ["default", "Open"] + [text for button in shown.buttons for text in button]
        body = GLib.markup_escape_text(shown.body) if self._markup else shown.body
        args = ("PiMC Launcher", shown.number, self._icon or self._app_id, shown.title, body, actions, shown.hints, -1)

        def _sent(reply: Optional[Tuple[int]]) -> None:
            now = self._shown.get(key)
            if now is None:  # withdrawn meanwhile
                if reply:
                    self._close(reply[0])
                return
            now.sending = False
            now.number = reply[0] if reply else 0
            if now is not shown and reply:
                self._send(key, now)

        self._call("Notify", GLib.Variant("(susssasa{sv}i)", args), "(u)", _sent)

    def withdraw(self, key: str) -> None:
        shown = self._shown.pop(key, None)
        if shown and self._toasts:
            self._toasts.hide(key)
        elif shown and self._tray:
            self._tray.hide()
        elif shown and shown.number and not shown.sending:
            self._close(shown.number)

    def _close(self, number: int) -> None:
        self._call("CloseNotification", GLib.Variant("(u)", (number,)), None, lambda _reply: None)

    def close(self) -> None:
        """The launcher ends: nobody could react to a click any more."""
        for key in list(self._shown):
            self.withdraw(key)
        if self._tray:
            self._tray.close()
        elif self._bus and self._signals:
            self._bus.signal_unsubscribe(self._signals)
            try:
                self._bus.flush_sync(None)
            except GLib.Error:
                pass
        self._tried, self._bus, self._tray, self._toasts, self._signals = True, None, None, None, 0

    def _on_signal(self, _bus: Any, _sender: str, _path: str, _interface: str, name: str, args: GLib.Variant) -> None:
        number, *rest = args.unpack()
        key = next((k for k, shown in self._shown.items() if shown.number == number), None)
        if key is None:
            return  # of another program
        if name == "ActivationToken":
            self._tokens[number] = rest[0]
        elif name == "ActionInvoked":
            click = self._shown[key].click
            self.withdraw(key)
            if click:
                click(rest[0], self._tokens.pop(number, ""))
        elif name == "NotificationClosed":
            self._tokens.pop(number, None)
            if self._shown[key].sending:
                self._shown[key].number = 0
            else:
                del self._shown[key]

    def _toast_clicked(self, key: str, button: str) -> None:
        def _click() -> bool:
            shown = self._shown.get(key)
            self.withdraw(key)
            if shown and shown.click:
                shown.click(button, "")
            return False

        GLib.idle_add(_click)

    def _toast_gone(self, _key: str) -> None:
        """Only from the screen: it can still be clicked in the notification center."""

    def _tray_clicked(self) -> None:
        shown, self._shown = self._shown, {}
        for one in shown.values():
            if one.click:
                one.click("default", "")


class _Shown:
    def __init__(self, click: Optional[Click]) -> None:
        self.click = click
        self.number = 0  # the desktop's name for it
        self.sending = False
        self.title = self.body = ""
        self.buttons: Tuple[Tuple[str, str], ...] = ()
        self.hints: Dict[str, GLib.Variant] = {}
