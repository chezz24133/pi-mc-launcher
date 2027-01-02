"""Signing in on the website with Discord, over real connections. Discord is played by a stand-in."""

import http.client
import json
import sys
import threading
import unittest
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_friends as base  # noqa: E402
import website  # noqa: E402
from pi_mc_launcher.social.friends import is_web_page  # noqa: E402
from pi_mc_launcher.core.websocket import TEXT, Closed, WebSocketClient  # noqa: E402


class Discord(BaseHTTPRequestHandler):
    """The code is the name of the account that agreed."""

    asked: list = []

    def do_GET(self) -> None:  # noqa: N802
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/oauth2/authorize":  # only for the browser test: agrees at once
            query = dict(urllib.parse.parse_qsl(url.query))
            back = urllib.parse.urlencode({"code": getattr(self.server, "who", "ann"), "state": query["state"]})
            self.send_response(302)
            self.send_header("Location", f"{query['redirect_uri']}?{back}")
            self.end_headers()
            return
        name = self.headers["Authorization"].removeprefix("Bearer token-")
        self._json({"id": str(int.from_bytes(name.encode()[:7], "big")), "username": name})

    def do_POST(self) -> None:  # noqa: N802
        form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self.asked.append(form)
        if form["code"] == "bad":
            return self.send_error(400)
        self._json({"access_token": "token-" + form["code"]})

    def _json(self, what: dict) -> None:
        body = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        pass


class Browser:
    """Keeps cookies for each host, and follows nothing by itself."""

    def __init__(self, port: int) -> None:
        self.port, self.jars = port, {}

    def get(self, url: str) -> tuple:
        parts = urllib.parse.urlsplit(url)
        host = parts.netloc or f"127.0.0.1:{self.port}"
        jar = self.jars.setdefault(host, {})
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        path = parts.path + ("?" + parts.query if parts.query else "")
        connection.request("GET", path, headers={"Host": host, "Cookie": "; ".join(f"{k}={v}" for k, v in jar.items())})
        answer = connection.getresponse()
        for line in answer.headers.get_all("Set-Cookie") or []:
            assert "HttpOnly" in line and "SameSite=Lax" in line
            jar.update({k: v.value for k, v in SimpleCookie(line).items()})
        body = answer.read().decode()
        connection.close()
        return answer.status, answer.headers.get("Location", ""), body

    def cookie(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.jars[f"127.0.0.1:{self.port}"].items())


class Page(base.Player):
    def __init__(self, port: int, browser: Browser, name: str, origin: str = "") -> None:
        self.name, self.id, self.port, self.seen = name, base.uuid(name), port, []
        headers = {"Origin": origin or f"http://127.0.0.1:{port}", "Cookie": browser.cookie()}
        self.ws = open_socket(port, headers)


def open_socket(port: int, headers: dict) -> WebSocketClient:
    return WebSocketClient(f"ws://127.0.0.1:{port}/web", "test", headers=headers)


class WebsiteTest(base.FriendsServerTest):
    def setUp(self) -> None:
        self.discord = ThreadingHTTPServer(("127.0.0.1", 0), Discord)
        threading.Thread(target=self.discord.serve_forever, args=(0.02,), daemon=True).start()
        super().setUp()
        web = self.server.web
        web.discord = f"http://127.0.0.1:{self.discord.server_port}"
        web.site, web.auth = f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"
        web.site_host, web.auth_host = web.site[7:], web.auth[7:]
        web.secret_file.write_text("a-secret-for-the-test\n")

    def tearDown(self) -> None:
        super().tearDown()
        self.discord.shutdown()
        self.discord.server_close()

    def back(self, browser: Browser, to_discord: str, account: str) -> tuple:
        """What Discord does after someone agreed."""
        ask = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(to_discord).query))
        self.assertEqual(ask["redirect_uri"], f"{self.server.web.auth}/discord/callback")
        self.assertEqual(ask["scope"], "identify")
        return browser.get(ask["redirect_uri"] + "?" + urllib.parse.urlencode({"code": account, "state": ask["state"]}))

    def link(self, player: base.Player, account: str) -> tuple:
        browser = Browser(self.port)
        player.do("link")
        url = player.wait("link")["url"]
        self.assertTrue(url.startswith(self.server.web.auth + "/launcher?code="))
        self.assertIn(f"Are you {player.name}?", browser.get(url)[2])
        status, to_discord, _ = browser.get(url.replace("/launcher?", "/launcher/go?"))
        self.assertEqual(status, 302)
        return self.back(browser, to_discord, account)

    def log_in(self, account: str) -> tuple:
        browser = Browser(self.port)
        _, to_auth, _ = browser.get("/login")
        self.assertTrue(to_auth.startswith(self.server.web.auth + "/website?for="))
        _, to_discord, _ = browser.get(to_auth)
        _, to_site, _ = self.back(browser, to_discord, account)
        return browser, browser.get(to_site)

    def visit(self, name: str) -> Page:
        browser, answer = self.log_in(name.lower())
        self.assertEqual(answer[:2], (302, "/"))
        page = Page(self.port, browser, name)
        page.browser = browser
        self.players.append(page)
        page.wait("welcome")
        return page

    def test_link_log_in_write_and_call(self) -> None:
        ann, bob = self.join("Ann", "phone"), self.join("Bob", "phone")
        self.befriend(ann, bob)
        self.assertIn("Discord is linked", self.link(ann, "ann")[2])
        self.assertEqual(ann.state(lambda s: s["web"] and s["web"]["discord"])["web"]["discord"], "ann")
        self.assertEqual(Discord.asked[-1]["client_secret"], "a-secret-for-the-test")
        ann.ws.close()
        bob.state(lambda s: s["friends"][0]["status"] == "offline")
        page = self.visit("Ann")
        seen = bob.state(lambda s: s["friends"][0]["web"])["friends"][0]
        self.assertEqual(seen["status"], "launcher")  # what launchers before 1.21 understand
        self.assertNotIn("ann", json.dumps(seen).replace(ann.id, "").replace("Ann", ""))  # nobody else sees the Discord name
        page.do("say", to=bob.id, text="from the web")
        self.assertEqual(bob.wait("say")["text"], "from the web")
        bob.do("call", id=ann.id)
        self.assertEqual(page.wait("ring")["name"], "Bob")
        page.do("answer", id=bob.id)
        page.wait("media")
        self.assertEqual(len(bob.wait("call", lambda c: len(c["members"]) == 2)["members"]), 2)
        page.do("host", title="x", version="26.3")  # only for games
        page.do("link")
        page.do("hangup")
        page.wait("call", lambda c: not c["members"])
        self.assertEqual(self.server.worlds, {})
        self.assertFalse([m for m in page.seen if m["t"] == "link"])

    def test_home_or_dashboard(self) -> None:
        ann = self.join("Ann")
        self.link(ann, "ann")
        self.assertIn("Log in with Discord", Browser(self.port).get("/")[2])
        page = self.visit("Ann")
        self.assertIn('id="people"', page.browser.get("/")[2])
        page.do("signout")
        with self.assertRaises(Closed):
            page.wait("never")
        self.assertIn("Log in with Discord", page.browser.get("/")[2])
        elsewhere = Browser(self.port).get("http://friends.example/")
        self.assertEqual(elsewhere[:2], (302, self.server.web.site + "/"))
        self.assertEqual(Browser(self.port).get("/friends.db")[0], 404)
        self.assertEqual(Browser(self.port).get("/../friends_server.py")[0], 404)

    def test_unlinked_account_stays_out(self) -> None:
        browser, answer = self.log_in("stranger")
        self.assertIn("Link your account first", answer[2])
        self.assertEqual(self.count("SELECT count(*) FROM visits"), 0)
        with self.assertRaises(Closed):
            Page(self.port, browser, "Ann").wait("welcome")

    def test_one_account_for_one_player(self) -> None:
        ann, bob = self.join("Ann"), self.join("Bob")
        self.link(ann, "ann")
        page = self.visit("Ann")
        self.link(bob, "ann")  # the newest link counts, and the old pages close
        with self.assertRaises(Closed):
            page.wait("never")
        self.assertEqual(self.count("SELECT count(*) FROM discord"), 1)
        bob.do("unlink")
        bob.state(lambda s: s["web"]["discord"] is None)
        self.assertEqual(self.count("SELECT count(*) FROM discord"), 0)

    def test_nobody_else_can_finish_a_sign_in(self) -> None:
        ann = self.join("Ann")
        self.link(ann, "ann")
        mine, other = Browser(self.port), Browser(self.port)
        _, to_discord, _ = mine.get(mine.get("/login")[1])
        self.assertIn("another browser", self.back(other, to_discord, "ann")[2])
        self.assertIn("too old", self.back(mine, to_discord, "ann")[2])  # and it is used up
        _, to_discord, _ = mine.get(mine.get("/login")[1])
        _, to_site, _ = self.back(mine, to_discord, "ann")
        self.assertIn("another browser", other.get(to_site)[2])
        self.assertIn("too old", mine.get(to_site)[2])
        _, to_discord, _ = mine.get(mine.get("/login")[1])
        self.assertIn("Discord did not confirm", self.back(mine, to_discord, "bad")[2])

    def test_other_websites_cannot_connect(self) -> None:
        ann = self.join("Ann")
        self.link(ann, "ann")
        page = self.visit("Ann")
        with self.assertRaises(Closed):
            Page(self.port, page.browser, "Ann", origin="https://evil.example").wait("welcome")

    def test_link_works_once(self) -> None:
        ann = self.join("Ann")
        ann.do("link")
        go = ann.wait("link")["url"].replace("/launcher?", "/launcher/go?")
        self.assertEqual(Browser(self.port).get(go)[0], 302)
        self.assertIn("used already", Browser(self.port).get(go)[2])

    def test_without_a_secret(self) -> None:
        self.server.web.secret_file.unlink()
        ann = self.join("Ann")
        self.assertIsNone(ann.state(lambda s: True)["web"])
        ann.do("link")
        self.assertIn("not set up", ann.wait("error")["text"])
        self.assertIn("not set up", Browser(self.port).get("/login")[2])

    def test_banned(self) -> None:
        ann = self.join("Ann")
        self.link(ann, "ann")
        self.loop.call_soon_threadsafe(self.server.store.db.execute, "UPDATE players SET banned=1")
        self.assertIn("banned", self.log_in("ann")[1][2])

    def test_only_web_pages_are_opened(self) -> None:
        self.assertTrue(is_web_page("https://auth.chezz.party/launcher?code=ab_c-1"))
        for bad in ("file:///etc/passwd", "pimc://party/abcdefghijkl", "https://a b", "http://auth.chezz.party/", "https://x@y/"):
            self.assertFalse(is_web_page(bad), bad)

    def test_secure_cookies(self) -> None:
        self.assertTrue(website.Website._cookie("visit", website.SITE).startswith("__Host-"))


# The tests of test_friends.py run there
for name in [n for n in dir(base.FriendsServerTest) if n.startswith("test_") and n not in WebsiteTest.__dict__]:
    setattr(WebsiteTest, name, None)
del name

if __name__ == "__main__":
    unittest.main()
