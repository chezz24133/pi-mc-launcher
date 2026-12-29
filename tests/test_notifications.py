"""What the launcher tells the player about, and how it reaches the desktop."""

from __future__ import annotations

import ctypes
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from pi_mc_launcher.friends import News  # noqa: E402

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
        from pi_mc_launcher.notifications import Notifier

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


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsTest(unittest.TestCase):
    def test_the_icon_and_its_clicks(self) -> None:
        from pi_mc_launcher import windows_tray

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


if __name__ == "__main__":
    unittest.main()
