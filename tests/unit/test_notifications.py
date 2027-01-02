"""What the launcher tells the player about, and how it reaches the desktop."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests/helpers")]

from pi_mc_launcher.social.friends import News  # noqa: E402

try:
    from gi.repository import GLib  # noqa: F401
except ImportError:
    GLib = None


def state(*friends: str, **more: list) -> dict:
    """"Ann" is online, "-Bob" is offline."""
    people = [{"id": n.strip("-"), "name": n.strip("-"), "status": "offline" if n[0] == "-" else "launcher"} for n in friends]
    return {"friends": people, **{kind: [{"id": n, "name": n} for n in names] for kind, names in more.items()}}


class NewsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.news = News()

    def said(self, now: float, *friends: str, **more: list) -> list[tuple[str, str]]:
        return [(kind, p["name"]) for kind, p in self.news.update(state(*friends, **more), now)]

    def test_friends_come_online(self) -> None:
        self.assertEqual(self.said(1000, "Ann", "-Bob"), [])  # Ann was here first
        self.assertEqual(self.said(1001, "Ann", "Bob"), [("online", "Bob")])
        self.assertEqual(self.said(1002, "Ann", "Bob"), [])

    def test_a_restart_is_not_news(self) -> None:
        self.said(1000, "Ann")
        self.said(5000, "-Ann")
        self.assertEqual(self.said(5060, "Ann"), [])
        self.said(6000, "-Ann")
        self.assertEqual(self.said(6000 + News.AWAY, "Ann"), [("online", "Ann")])

    def test_a_lost_connection_is_not_news(self) -> None:
        self.said(1000, "Ann", "Bob", "-Cat")
        self.news.lost(2000)
        self.news.lost(2005)  # "Connecting…", "Not connected", …
        self.assertEqual(self.said(2010, "Ann", "-Bob", "Cat"), [])
        self.assertEqual(self.said(2020, "Ann", "Bob", "Cat"), [])  # the server had restarted, everyone returns

    def test_a_new_friend_does_not_come_online(self) -> None:
        self.said(1000, "Ann")
        self.assertEqual(self.said(1001, "Ann", "Bob"), [])

    def test_requests(self) -> None:
        self.assertEqual(self.said(1000, requests=["Old"]), [])
        self.assertEqual(self.said(1001, requests=["Old", "Eve"], invites=["Ann"]), [("requests", "Eve"), ("invites", "Ann")])
        self.news.lost(1002)
        self.assertEqual(self.said(1003, requests=["Old", "Eve", "Max"]), [("requests", "Max")])
        self.said(1004)
        self.assertEqual(self.said(1005, requests=["Eve"]), [("requests", "Eve")])  # asks again


@unittest.skipIf(GLib is None or sys.platform == "win32", "needs GLib and D-Bus")
class DesktopTest(unittest.TestCase):
    def setUp(self) -> None:
        from fake_desktop import Desktop, settle
        from pi_mc_launcher.ui.notifications import Notifier

        self.desktop, self.settle = Desktop(), settle
        self.notifier = Notifier("dev.test", bus=self.desktop.bus)
        self.clicks: list[tuple[str, str]] = []

    def show(self, key: str, title: str, body: str = "", **more: object) -> None:
        self.notifier.show(key, title, body, lambda *click: self.clicks.append(click), **more)

    def test_shown_replaced_and_clicked(self) -> None:
        self.show("first", "Starts")
        self.settle()
        self.show("chat-a", "Ann", "<b>1</b> & 2")
        self.settle()
        self.assertEqual(self.desktop.shown[2]["body"], "&lt;b&gt;1&lt;/b&gt; &amp; 2")
        self.show("chat-a", "Ann", "3")
        self.settle()
        self.assertEqual((len(self.desktop.shown), self.desktop.shown[2]["body"]), (2, "3"))
        self.desktop.click("Ann")
        self.settle()
        self.assertEqual(self.clicks, [("default", "token-2")])
        self.assertEqual(self.desktop.titles(), ["Starts"])

    def test_many_at_once_become_one(self) -> None:
        for i in range(30):  # messages that waited on the server
            self.show("chat-a", "Ann", str(i))
        self.settle()
        self.assertEqual((self.desktop.sent, [n["body"] for n in self.desktop.shown.values()]), (2, ["29"]))

    def test_buttons_and_urgency(self) -> None:
        self.show("call-a", "Ann is calling", buttons=(("yes", "Answer"), ("no", "Decline")), urgent=True)
        self.settle()
        self.assertEqual(self.desktop.shown[1]["buttons"], ["default", "yes", "no"])
        self.assertEqual(self.desktop.shown[1]["hints"]["urgency"], 2)
        self.desktop.click("Ann is calling", "no")
        self.settle()
        self.assertEqual(self.clicks, [("no", "token-1")])

    def test_withdrawn_before_the_desktop_answered(self) -> None:
        self.show("call-a", "Ann is calling")
        self.notifier.withdraw("call-a")
        self.settle()
        self.assertEqual((self.desktop.log, self.desktop.titles()), (["Ann is calling"], []))

    def test_nothing_is_left_when_the_launcher_ends(self) -> None:
        self.show("a", "One")
        self.show("b", "Two")
        self.settle()
        self.notifier.close()
        self.settle()
        self.assertEqual(self.desktop.titles(), [])
        self.show("c", "Three")
        self.settle()
        self.assertEqual(self.desktop.titles(), [])


WATCHER = """<node><interface name="org.kde.StatusNotifierWatcher"><method name="RegisterStatusNotifierItem">
<arg type="s" direction="in"/></method></interface></node>"""


@unittest.skipIf(GLib is None or sys.platform == "win32", "needs GLib and D-Bus")
class StatusIconTest(unittest.TestCase):
    def test_in_the_bar_with_a_menu(self) -> None:
        from fake_desktop import peers, settle
        from gi.repository import Gio
        from pi_mc_launcher.ui import status_icon

        came: list[str] = []
        done: list[tuple[str, str]] = []

        def _serve(end: Gio.DBusConnection) -> None:
            about = Gio.DBusNodeInfo.new_for_xml(WATCHER).interfaces[0]
            end.register_object("/StatusNotifierWatcher", about, lambda *a: (came.append(a[5].unpack()[0]), a[6].return_value(None)), None, None)

        ours, desktop, self.server = peers(_serve)
        file = str(ROOT / "packaging/dev.local.PiMcLauncher.svg")
        choices = [("Open", lambda token: done.append(("open", token))), ("Quit", lambda token: done.append(("quit", token)))]
        icon = status_icon.LinuxIcon("dev.test", file, choices, ours)

        def _ask(path: str, interface: str, method: str, args: object = None) -> object:
            answers: list[object] = []
            desktop.call(None, path, interface, method, args, None, Gio.DBusCallFlags.NONE, 3000, None,
                         lambda bus, result: answers.append(bus.call_finish(result).unpack()))  # fmt: skip
            for _ in range(20):
                settle(100)
                if answers:
                    return answers[0]
            raise AssertionError(f"no answer from {method}")

        icon.show()
        settle()
        self.assertEqual(came, ["/StatusNotifierItem"])
        facts = _ask(came[0], "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (status_icon.ITEM,)))[0]
        self.assertEqual((facts["Status"], facts["Title"], facts["Menu"]), ("Active", "PiMC Launcher", status_icon.MENU_PATH))
        self.assertEqual([(w, h, len(raw)) for w, h, raw in facts["IconPixmap"]], [(s, s, s * s * 4) for s in status_icon.SIZES])
        _version, (_number, _facts, lines) = _ask(facts["Menu"], status_icon.MENU, "GetLayout", GLib.Variant("(iias)", (0, -1, [])))
        self.assertEqual([(line[0], line[1]["label"]) for line in lines], [(1, "Open"), (2, "Quit")])
        _ask(came[0], status_icon.ITEM, "ProvideXdgActivationToken", GLib.Variant("(s)", ("word",)))
        _ask(came[0], status_icon.ITEM, "Activate", GLib.Variant("(ii)", (0, 0)))
        _ask(facts["Menu"], status_icon.MENU, "Event", GLib.Variant("(isvu)", (2, "clicked", GLib.Variant("s", ""), 0)))
        self.assertEqual(done, [("open", "word"), ("quit", "")])
        icon.close()


class ToastTest(unittest.TestCase):
    def test_what_players_write_can_not_break_it(self) -> None:
        import xml.dom.minidom

        from pi_mc_launcher.ui.windows_toast import content

        text = content('Ann "<b>"', "a & b\x00\x1b\ud800 </text>", (("yes", "Answer & go"),), "", True)
        toast = xml.dom.minidom.parseString(text)
        self.assertEqual([t.firstChild.data for t in toast.getElementsByTagName("text")], ['Ann "<b>"', "a & b </text>"])
        self.assertEqual(toast.getElementsByTagName("action")[0].getAttribute("content"), "Answer & go")
        self.assertEqual(toast.documentElement.getAttribute("scenario"), "reminder")


PICTURES = os.environ.get("TOAST_PICTURES", "")  # a folder. Then the tests also use the mouse and the keyboard


def picture(name: str) -> None:
    take = (
        "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; $b = [Windows.Forms.Screen]::PrimaryScreen.Bounds;"
        "$p = New-Object Drawing.Bitmap $b.Width, $b.Height; $g = [Drawing.Graphics]::FromImage($p);"
        f"$g.CopyFromScreen(0, 0, 0, 0, $p.Size); $p.Save('{PICTURES}\\{name}.png')"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", take], check=False)


def press(x: int, y: int) -> None:
    user = ctypes.windll.user32
    user.SetCursorPos(x, y)
    time.sleep(0.3)
    user.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.1)
    user.mouse_event(4, 0, 0, 0, 0)


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsTest(unittest.TestCase):
    def test_the_icon_and_its_clicks(self) -> None:
        from pi_mc_launcher.ui import windows_tray

        self.assertEqual(ctypes.sizeof(windows_tray.IconData), 976 if sys.maxsize > 2**32 else 956)
        self.assertEqual(windows_tray.fit("x" * 300, 256), "x" * 254 + "…")
        self.assertEqual(windows_tray.fit("Ann", 64), "Ann")
        clicks: list[int] = []
        tray = windows_tray.Tray(lambda: clicks.append(1))
        print("Windows shows the notification:", tray.show("Ann is online", "In the game"))
        send = tray._user.SendMessageW
        send.argtypes = tray._user.DefWindowProcW.argtypes
        send(tray._window, windows_tray.MESSAGE, 1, windows_tray.TIMEOUT)
        self.assertEqual(clicks, [])
        send(tray._window, windows_tray.MESSAGE, 1, windows_tray.CLICKED)
        self.assertEqual(clicks, [1])
        tray.close()

    def test_the_icon_that_stays(self) -> None:
        from fake_desktop import settle
        from pi_mc_launcher.ui import status_icon, windows_tray

        done: list[str] = []
        icon = status_icon.WindowsIcon([("Open", lambda _t: done.append("open")), ("Quit", lambda _t: done.append("quit"))])
        icon.show()
        tray = icon._tray
        self.assertTrue(tray._there)
        send = tray._user.SendMessageW
        send.argtypes = tray._user.DefWindowProcW.argtypes
        send(tray._window, windows_tray.MESSAGE, 1, windows_tray.RELEASED)
        send(tray._window, tray._bar_is_new, 0, 0)  # Explorer started again
        tray._chosen(1)
        settle()
        self.assertEqual((done, tray._there), (["open", "quit"], True))
        if PICTURES:
            import threading

            def _hand() -> None:
                time.sleep(1.5)
                picture("menu")
                for key in (0x28, 0x28, 0x0D):  # down, down, enter
                    ctypes.windll.user32.keybd_event(key, 0, 0, 0)
                    ctypes.windll.user32.keybd_event(key, 0, 2, 0)
                    time.sleep(0.3)

            done.clear()
            ctypes.windll.user32.SetCursorPos(700, 500)
            hand = threading.Thread(target=_hand)
            hand.start()
            send(tray._window, windows_tray.MESSAGE, 1, windows_tray.RIGHT_RELEASED)
            hand.join()
            settle()
            self.assertEqual(done, ["quit"])
        icon.hide()
        self.assertFalse(tray._there)
        icon.close()

    def test_real_notifications(self) -> None:
        from fake_desktop import settle
        from pi_mc_launcher.ui.notifications import Notifier

        clicks: list[tuple[str, str]] = []
        icon = ROOT / "tests/toast.png"
        notifier = Notifier("dev.local.PiMcLauncher.Test", str(icon) if icon.is_file() else "")
        self.addCleanup(notifier.close)
        notifier.show("call", "Ann is calling", "", lambda *click: clicks.append(click), (("yes", "Answer"), ("no", "Decline")), urgent=True)
        self.assertIsNotNone(notifier._toasts, "only the old kind works")
        self.assertIn("call", notifier._shown)
        settle(2500)
        if PICTURES:  # only where nobody sits in front of it
            picture("toast")
            press(741, 675)  # Answer
            settle(1500)
            self.assertEqual(clicks, [("yes", "")])
            clicks.clear()
        notifier.show("call", "Ann is calling", "Again", lambda *click: clicks.append(click), (("yes", "Answer"),), "message-new-instant")
        settle(500)
        # Windows calls us with an object of its own, so without a hand on the mouse only the way from there on can be tried
        listener = notifier._toasts._shown["call"][1][0]
        listener._told(0)
        time.sleep(0.1)
        settle()
        self.assertEqual(clicks, [("default", "")])
        self.assertNotIn("call", notifier._shown)


if __name__ == "__main__":
    unittest.main()
