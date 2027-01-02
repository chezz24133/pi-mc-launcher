"""An icon next to the clock of Windows, with a menu. For Windows without its newer notifications also those, as long as each lasts."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w
from typing import Callable, Optional, Sequence

LRESULT = ctypes.c_ssize_t
WINDOW_PROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
MESSAGE = 0x8000 + 77  # what the icon sends to our window
ADD, CHANGE, DELETE = 0, 1, 2
WITH_MESSAGE, WITH_ICON, WITH_TIP, WITH_INFO = 1, 2, 4, 16
OWN_ICON, LARGE_ICON = 4, 32
RIGHT_RELEASED = 0x205
RELEASED, HIDDEN, TIMEOUT, CLICKED = 0x202, 0x403, 0x404, 0x405


class WindowClass(ctypes.Structure):
    _fields_ = [
        ("style", w.UINT), ("proc", WINDOW_PROC), ("class_extra", ctypes.c_int), ("window_extra", ctypes.c_int),
        ("instance", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE), ("brush", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR),
    ]  # fmt: skip


class IconData(ctypes.Structure):
    _fields_ = [
        ("size", w.DWORD), ("window", w.HWND), ("id", w.UINT), ("flags", w.UINT), ("message", w.UINT), ("icon", w.HICON),
        ("tip", w.WCHAR * 128), ("state", w.DWORD), ("state_mask", w.DWORD), ("info", w.WCHAR * 256), ("version", w.UINT),
        ("title", w.WCHAR * 64), ("info_flags", w.DWORD), ("guid", ctypes.c_byte * 16), ("info_icon", w.HICON),
    ]  # fmt: skip


def fit(text: str, most: int) -> str:
    """Windows counts in UTF-16, and the text has to leave room for the end mark."""
    raw = text.replace("\0", "").encode("utf-16-le", "replace")
    if len(raw) // 2 < most:
        return raw.decode("utf-16-le")
    return raw[: (most - 2) * 2].decode("utf-16-le", "ignore") + "…"


class Tray:
    """GTK's main loop also hands out the messages of this window, so it has to be made on GTK's thread."""

    def __init__(
        self, clicked: Callable[[], None], menu: Sequence[str] = (), chosen: Optional[Callable[[int], None]] = None, name: str = "PiMcLauncherNotifications"
    ) -> None:
        self._clicked, self._menu, self._chosen = clicked, menu, chosen
        self._stays = False
        self._user = user = ctypes.WinDLL("user32", use_last_error=True)
        self._shell = shell = ctypes.WinDLL("shell32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetModuleHandleW.argtypes, kernel.GetModuleHandleW.restype = [w.LPCWSTR], w.HMODULE
        kernel.GetModuleFileNameW.argtypes = [w.HMODULE, w.LPWSTR, w.DWORD]
        user.DefWindowProcW.argtypes, user.DefWindowProcW.restype = [w.HWND, w.UINT, w.WPARAM, w.LPARAM], LRESULT
        user.RegisterClassW.argtypes, user.RegisterClassW.restype = [ctypes.POINTER(WindowClass)], w.ATOM
        user.CreateWindowExW.argtypes = [
            w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID,
        ]  # fmt: skip
        user.CreateWindowExW.restype = w.HWND
        user.DestroyWindow.argtypes = [w.HWND]
        user.UnregisterClassW.argtypes = [w.LPCWSTR, w.HINSTANCE]
        user.CreatePopupMenu.restype = w.HMENU
        user.AppendMenuW.argtypes = [w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR]
        user.TrackPopupMenu.argtypes = [w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID]
        user.DestroyMenu.argtypes = [w.HMENU]
        user.SetForegroundWindow.argtypes = [w.HWND]
        user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user.RegisterWindowMessageW.argtypes, user.RegisterWindowMessageW.restype = [w.LPCWSTR], w.UINT
        user.LoadIconW.argtypes, user.LoadIconW.restype = [w.HINSTANCE, w.LPVOID], w.HICON
        shell.ExtractIconExW.argtypes = [w.LPCWSTR, ctypes.c_int, ctypes.POINTER(w.HICON), ctypes.POINTER(w.HICON), w.UINT]
        shell.Shell_NotifyIconW.argtypes, shell.Shell_NotifyIconW.restype = [w.DWORD, ctypes.POINTER(IconData)], w.BOOL

        self._bar_is_new = user.RegisterWindowMessageW("TaskbarCreated")
        self._here = kernel.GetModuleHandleW(None)
        self._proc = WINDOW_PROC(self._on_message)  # kept: Windows calls it as long as the window exists
        self._name = name
        kind = WindowClass(proc=self._proc, instance=self._here, name=self._name)
        if not user.RegisterClassW(ctypes.byref(kind)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._window = user.CreateWindowExW(0, self._name, "PiMC Launcher", 0, 0, 0, 0, 0, None, None, self._here, None)
        if not self._window:
            raise ctypes.WinError(ctypes.get_last_error())

        program = ctypes.create_unicode_buffer(1024)
        kernel.GetModuleFileNameW(None, program, 1024)
        large, small = w.HICON(), w.HICON()
        shell.ExtractIconExW(program.value, 0, ctypes.byref(large), ctypes.byref(small), 1)
        plain = user.LoadIconW(None, 32512)
        self._large, self._small = large.value or plain, small.value or plain
        self._there = False

    def _data(self, flags: int) -> IconData:
        return IconData(size=ctypes.sizeof(IconData), window=self._window, id=1, flags=flags)

    def stay(self) -> bool:
        """Shows the icon until `hide`."""
        self._stays = True
        self._add()
        return self._there

    def _add(self) -> None:
        if not self._there:
            icon = self._data(WITH_MESSAGE | WITH_ICON | WITH_TIP)
            icon.message, icon.icon, icon.tip = MESSAGE, self._small, "PiMC Launcher"
            self._there = bool(self._shell.Shell_NotifyIconW(ADD, ctypes.byref(icon)))

    def show(self, title: str, body: str) -> bool:
        self._add()
        note = self._data(WITH_INFO)
        note.title, note.info = fit(title, 64), fit(body, 256) or " "  # without any text it would hide the notification
        note.info_flags, note.info_icon = OWN_ICON | LARGE_ICON, self._large
        return self._there and bool(self._shell.Shell_NotifyIconW(CHANGE, ctypes.byref(note)))

    def hide(self) -> None:
        self._stays = False
        if self._there:
            self._there = False
            self._shell.Shell_NotifyIconW(DELETE, ctypes.byref(self._data(0)))

    def close(self) -> None:
        self.hide()
        self._user.DestroyWindow(self._window)
        self._user.UnregisterClassW(self._name, self._here)

    def _on_message(self, window: int, message: int, first: int, second: int) -> int:
        if message == self._bar_is_new and self._stays:  # Explorer crashed, or came later than the launcher
            self._shell.Shell_NotifyIconW(DELETE, ctypes.byref(self._data(0)))
            self._there = False
            self._add()
        if message != MESSAGE:
            return self._user.DefWindowProcW(window, message, first, second)
        if self._stays:
            if second == RELEASED:
                self._clicked()
            elif second == RIGHT_RELEASED:
                self._open_menu()
        elif second in (CLICKED, RELEASED):
            self.hide()
            self._clicked()
        elif second in (TIMEOUT, HIDDEN):
            self.hide()
        return 0

    def _open_menu(self) -> None:
        user = self._user
        menu = user.CreatePopupMenu()
        for number, text in enumerate(self._menu, start=1):
            user.AppendMenuW(menu, 0, number, text)
        at = w.POINT()
        user.GetCursorPos(ctypes.byref(at))
        user.SetForegroundWindow(self._window)  # or it would stay open after a click somewhere else
        number = user.TrackPopupMenu(menu, 0x100 | 0x2 | 0x20, at.x, at.y, 0, self._window, None)  # it returns the choice; right, bottom
        user.PostMessageW(self._window, 0, 0, 0)
        user.DestroyMenu(menu)
        if number and self._chosen:
            self._chosen(number - 1)
