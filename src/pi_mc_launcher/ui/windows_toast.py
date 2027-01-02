"""The notifications of Windows 10 and 11, with buttons and a place in the notification center.

They belong to the Windows Runtime. Its objects are called through ctypes here, each by the place of the method in its table, so that
no more packages are needed.
"""

from __future__ import annotations

import ctypes
import hashlib
import sys
import uuid
from ctypes import wintypes as w
from typing import Any, Callable, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape, quoteattr

GROUP = "launcher"
# What each interface is called by Windows, and the places of its methods. The first six are the same everywhere
MANAGER = "50AC103F-D235-4598-BBEF-98FE4D1A3AD4"
FACTORY = "04124B20-82C6-4229-B109-FD9ED4662B53"
TAGGED = "9DFB9FD1-143A-490E-90BF-B9FBA7132DE7"
XML_IO = "6CD0E74E-EE65-4489-9EBF-CA43E87BA637"
ACTIVATED = "E3BF92F3-C197-436F-8265-0625824F8DAC"
UNKNOWN = "00000000-0000-0000-C000-000000000046"
AGILE = "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90"
ON_ACTIVATED = "AB54DE2D-97D9-5528-B6AD-105AFE156530"
ON_DISMISSED = "61C2402F-0ED0-5A18-AB69-59F4AA99A368"
QUERY, RELEASE = 0, 2
CREATE_NOTIFIER, CREATE_TOAST, LOAD_XML, GET_ARGUMENTS = 7, 6, 6, 6
SHOW, HIDE, SETTING = 6, 7, 8
ADD_DISMISSED, ADD_ACTIVATED = 9, 11
PUT_TAG, PUT_GROUP = 6, 8
NO_INTERFACE = -2147467262
SOUNDS = {"message-new-instant": "IM", "complete": "Default"}  # the names of Linux


def content(title: str, body: str, buttons: Tuple[Tuple[str, str], ...], sound: str, urgent: bool) -> str:
    """`urgent` stays on the screen until it is answered. The launcher rings by itself, so that one is silent."""
    actions = "".join(f"<action content={quoteattr(text)} arguments={quoteattr(name)}/>" for name, text in buttons)
    if urgent and not buttons:
        actions = '<action content="Open" arguments="default"/>'  # without a button Windows doesn't keep it there
    name = SOUNDS.get(sound, "Default")
    audio = f'<audio src="ms-winsoundevent:Notification.{name}"/>' if sound and not urgent else '<audio silent="true"/>'
    return (
        f'<toast launch="default"{" scenario=" + quoteattr("reminder") if urgent else ""}><visual><binding template="ToastGeneric">'
        f"<text>{escape(_clean(title))}</text><text>{escape(_clean(body))}</text></binding></visual>"
        f"{'<actions>' + actions + '</actions>' if actions else ''}{audio}</toast>"
    )


def _clean(text: str) -> str:
    """XML can't have control characters. A player could have put one into a message."""
    return "".join(c for c in text if c in "\n\t" or (c >= " " and not "\ud800" <= c <= "\udfff" and c not in "\ufffe\uffff"))


def tag(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:16]  # older versions of Windows don't take more


def register(app_id: str, icon: str) -> None:
    """The name and icon in the notifications. The .zip has no entry in the start menu that Windows could take them from."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{app_id}") as entry:
        winreg.SetValueEx(entry, "DisplayName", 0, winreg.REG_SZ, "PiMC Launcher")
        if icon:
            winreg.SetValueEx(entry, "IconUri", 0, winreg.REG_SZ, icon)


if sys.platform == "win32":
    HRESULT, POINTER = ctypes.c_long, ctypes.c_void_p
    QUERY_PROC = ctypes.WINFUNCTYPE(HRESULT, POINTER, POINTER, ctypes.POINTER(POINTER))
    COUNT_PROC = ctypes.WINFUNCTYPE(w.ULONG, POINTER)
    INVOKE_PROC = ctypes.WINFUNCTYPE(HRESULT, POINTER, POINTER, POINTER)


def _id(name: str) -> Any:
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(name).bytes_le)


class _Text:
    """A string of the Windows Runtime, as long as `with` lasts."""

    def __init__(self, base: Any, text: str) -> None:
        self._base, self._text, self.value = base, text, ctypes.c_void_p()

    def __enter__(self) -> ctypes.c_void_p:
        _check(self._base.WindowsCreateString(self._text, len(self._text.encode("utf-16-le")) // 2, ctypes.byref(self.value)))
        return self.value

    def __exit__(self, *_error: object) -> None:
        self._base.WindowsDeleteString(self.value)


def _check(result: int) -> None:
    if result < 0:
        raise OSError(f"Windows Runtime: 0x{result & 0xFFFFFFFF:08X}")


class _Object:
    """Holds one reference."""

    def __init__(self, address: ctypes.c_void_p) -> None:
        self.address = address

    def call(self, place: int, *args: Any) -> None:
        _check(_method(self.address, place, *args))

    def make(self, place: int, *args: Any) -> "_Object":
        made = ctypes.c_void_p()
        self.call(place, *args, ctypes.byref(made))
        return _Object(made)

    def as_(self, interface: str) -> "_Object":
        return self.make(QUERY, ctypes.byref(_id(interface)))

    def __del__(self) -> None:
        if self.address:
            _method(self.address, RELEASE)


def _method(address: ctypes.c_void_p, place: int, *args: Any) -> int:
    table = ctypes.cast(address, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    kinds = [a_kind(a) for a in args]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[place])(address, *args)


def a_kind(value: Any) -> Any:
    return type(value) if isinstance(value, ctypes._SimpleCData) else ctypes.c_void_p


class _Listener:
    """An object that Windows calls, on a thread of its own. It has to be kept for as long as Windows could do so."""

    def __init__(self, interface: str, told: Callable[[int], None]) -> None:
        self._known = {bytes(_id(name)) for name in (UNKNOWN, AGILE, interface)}
        self._told = told
        self._procs = (QUERY_PROC(self._query), COUNT_PROC(lambda _me: 2), COUNT_PROC(lambda _me: 1), INVOKE_PROC(self._invoke))
        self._table = (ctypes.c_void_p * 4)(*(ctypes.cast(proc, ctypes.c_void_p).value for proc in self._procs))
        self._me = ctypes.c_void_p(ctypes.addressof(self._table))
        self.address = ctypes.c_void_p(ctypes.addressof(self._me))

    def _query(self, _me: int, wanted: int, found: Any) -> int:
        known = ctypes.string_at(wanted, 16) in self._known
        found[0] = self.address.value if known else None
        return 0 if known else NO_INTERFACE

    def _invoke(self, _me: int, _sender: int, facts: int) -> int:
        try:
            self._told(facts)
        except Exception:  # must not get into Windows
            pass
        return 0


class Toasts:
    """`clicked` and `gone` get the key of the notification, on a thread of Windows."""

    def __init__(self, app_id: str, clicked: Callable[[str, str], None], gone: Callable[[str], None]) -> None:
        self._clicked, self._gone = clicked, gone
        self._base = base = ctypes.WinDLL("combase")
        base.WindowsCreateString.argtypes = [w.LPCWSTR, w.UINT, ctypes.POINTER(ctypes.c_void_p)]
        base.WindowsDeleteString.argtypes = [ctypes.c_void_p]
        base.WindowsGetStringRawBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.UINT)]
        base.WindowsGetStringRawBuffer.restype = w.LPCWSTR
        base.RoGetActivationFactory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        base.RoActivateInstance.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        base.RoInitialize(0)  # an error means that GTK did it already
        self._factory = self._get_factory("Windows.UI.Notifications.ToastNotification", FACTORY)
        with _Text(base, app_id) as name:
            self._notifier = self._get_factory("Windows.UI.Notifications.ToastNotificationManager", MANAGER).make(CREATE_NOTIFIER, name)
        self._shown: Dict[str, Tuple[_Object, List[_Listener]]] = {}
        self._kept: List[List[_Listener]] = []

    def _get_factory(self, name: str, interface: str) -> _Object:
        found = ctypes.c_void_p()
        with _Text(self._base, name) as text:
            _check(self._base.RoGetActivationFactory(text, ctypes.byref(_id(interface)), ctypes.byref(found)))
        return _Object(found)

    def allowed(self) -> bool:
        """False if the player switched them off in the settings of Windows."""
        setting = ctypes.c_int()
        try:
            self._notifier.call(SETTING, ctypes.byref(setting))
        except OSError:
            return True  # Windows knows nothing about us before the first one
        return setting.value == 0

    def show(
        self, key: str, title: str, body: str = "", buttons: Tuple[Tuple[str, str], ...] = (), sound: str = "", urgent: bool = False
    ) -> None:
        made = ctypes.c_void_p()
        with _Text(self._base, "Windows.Data.Xml.Dom.XmlDocument") as name:
            _check(self._base.RoActivateInstance(name, ctypes.byref(made)))
        document = _Object(made)
        with _Text(self._base, content(title, body, buttons, sound, urgent)) as text:
            document.as_(XML_IO).call(LOAD_XML, text)
        toast = self._factory.make(CREATE_TOAST, document.as_("F7F3A506-1E87-42D6-BCFB-B8C809FA5494").address)
        tagged = toast.as_(TAGGED)
        with _Text(self._base, tag(key)) as text:
            tagged.call(PUT_TAG, text)
        with _Text(self._base, GROUP) as text:
            tagged.call(PUT_GROUP, text)
        listeners = [
            _Listener(ON_ACTIVATED, lambda facts: self._clicked(key, self._arguments(facts))),
            _Listener(ON_DISMISSED, lambda _facts: self._gone(key)),
        ]
        for place, listener in zip((ADD_ACTIVATED, ADD_DISMISSED), listeners):
            token = ctypes.c_int64()
            toast.call(place, listener.address, ctypes.byref(token))
        self._kept = [*self._kept[-60:], listeners]
        self._notifier.call(SHOW, toast.address)
        self._shown[key] = toast, listeners

    def _arguments(self, facts: int) -> str:
        """Which button. A click on the notification itself is "default"."""
        found, text = ctypes.c_void_p(), ctypes.c_void_p()
        if not facts or _method(ctypes.c_void_p(facts), QUERY, ctypes.byref(_id(ACTIVATED)), ctypes.byref(found)) < 0:
            return "default"
        _Object(found).call(GET_ARGUMENTS, ctypes.byref(text))
        length = w.UINT()
        name = self._base.WindowsGetStringRawBuffer(text, ctypes.byref(length)) or ""
        self._base.WindowsDeleteString(text)
        return name or "default"

    def hide(self, key: str) -> None:
        """Also takes it out of the notification center."""
        shown: Optional[Tuple[_Object, List[_Listener]]] = self._shown.pop(key, None)
        if shown:
            try:
                self._notifier.call(HIDE, shown[0].address)
            except OSError:
                pass  # it was gone already
