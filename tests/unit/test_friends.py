"""The friends server, talked to over real connections. Only Mojang is played by a stand-in."""

import asyncio
import hashlib
import json
import queue
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "server")]
import dev_menu  # noqa: E402
import friends_server  # noqa: E402
from pi_mc_launcher.social import calls, friends, secret  # noqa: E402
from pi_mc_launcher.core.accounts import Account, make_offline_account  # noqa: E402
from pi_mc_launcher.core.config import (  # noqa: E402
    FRIENDS_SERVER,
    LauncherConfig,
    LauncherPaths,
    Profile,
    load_config,
    save_config,
)
from pi_mc_launcher.core.websocket import BINARY, TEXT, Closed, WebSocketClient, apply_mask, encode  # noqa: E402


def uuid(name: str) -> str:
    return hashlib.md5(name.lower().encode()).hexdigest()


friends_server.GROUP_SECONDS = 0.02


class Mojang(BaseHTTPRequestHandler):
    joined: set = set()

    def do_GET(self) -> None:  # noqa: N802
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
        known = (query["username"], query["serverId"]) in self.joined
        self.send_response(200 if known else 204)
        self.end_headers()
        if known:
            self.wfile.write(json.dumps({"id": uuid(query["username"]), "name": query["username"]}).encode())

    def log_message(self, *_args: object) -> None:
        pass


class Player:
    def __init__(self, port: int, name: str, kind: str = "launcher", honest: bool = True) -> None:
        self.name, self.id, self.port = name, uuid(name), port
        self.ws = WebSocketClient(f"ws://127.0.0.1:{port}/ws", "test")
        self.seen: list = []
        try:
            self.sign_in(name, kind, honest)
        except BaseException:
            self.ws.close()
            raise

    def sign_in(self, name: str, kind: str, honest: bool) -> None:
        # "phone" is a launcher that knows calls. Those before 1.13 don't.
        self.do("hello", name=name, kind="launcher" if kind == "phone" else kind, calls=kind == "phone", v=1)
        proof = json.loads(self.ws.receive(5)[1])["id"]
        assert proof.startswith("pimc-")
        if honest:
            Mojang.joined.add((name, proof))
        self.do("proved")
        self.wait("welcome")

    def do(self, kind: str, /, **data: object) -> None:
        self.ws.send(TEXT, json.dumps({"t": kind, **data}).encode())

    def wait(self, kind: str, check=lambda m: True, seconds: float = 5) -> dict:
        end = time.monotonic() + seconds
        while True:
            for message in list(self.seen):
                self.seen.remove(message)
                if message["t"] == kind and check(message):
                    return message
            self.seen.append(json.loads(self.ws.receive(max(0.05, end - time.monotonic()))[1]))

    def state(self, check) -> dict:
        return self.wait("state", check)


class Reader:
    """A whole launcher without its window, with a key of its own."""

    def __init__(self, port: int, name: str, folder: Path) -> None:
        self.id, self.seen, self.last = uuid(name), [], {"friends": []}
        self.client = friends.FriendsClient(
            f"ws://127.0.0.1:{port}", lambda: Account(name, self.id, "msa", access_token="secret"), self.hear, lambda _s: None, folder
        )

    def hear(self, message: dict) -> None:
        if message["t"] == "state":
            self.last = message
        self.seen.append(message)

    def stop(self) -> None:
        self.client.stop()

    def until(self, check) -> None:
        end = time.monotonic() + 10
        while not check():
            assert time.monotonic() < end, self.seen
            time.sleep(0.02)

    def wait(self, kind: str, check=lambda m: True) -> dict:
        found: list = []

        def look() -> bool:
            found[:] = [m for m in self.seen if m["t"] == kind and check(m)][:1]
            return bool(found)

        self.until(look)
        del self.seen[: self.seen.index(found[0]) + 1]
        return found[0]


class FriendsServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.mojang = ThreadingHTTPServer(("127.0.0.1", 0), Mojang)
        threading.Thread(target=self.mojang.serve_forever, args=(0.02,), daemon=True).start()
        self.folder = tempfile.TemporaryDirectory()
        self.loop = asyncio.new_event_loop()
        self.looping = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.looping.start()
        self.players: list = []
        self.start()

    def start(self) -> None:
        async def go() -> int:
            url = f"http://127.0.0.1:{self.mojang.server_port}/hasJoined"
            self.server = friends_server.FriendsServer(Path(self.folder.name), url)
            self.listening = await self.server.serve(0)
            return self.listening.sockets[0].getsockname()[1]

        self.port = asyncio.run_coroutine_threadsafe(go(), self.loop).result(5)

    def stop(self) -> None:
        for player in self.players:
            player.ws.close()
        time.sleep(0.2)

        async def go() -> None:
            self.listening.close()
            tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.server.store.db.close()

        asyncio.run_coroutine_threadsafe(go(), self.loop).result(5)

    def tearDown(self) -> None:
        self.stop()
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.looping.join(5)
        self.loop.close()
        self.mojang.shutdown()
        self.mojang.server_close()
        self.folder.cleanup()

    def count(self, sql: str) -> int:
        async def go() -> int:  # the database belongs to the server's thread
            return self.server.store.count(sql)

        return asyncio.run_coroutine_threadsafe(go(), self.loop).result(5)

    def join(self, name: str, kind: str = "launcher") -> Player:
        player = Player(self.port, name, kind)
        self.players.append(player)
        return player

    def befriend(self, a: Player, b: Player) -> None:
        a.do("add", name=b.name)
        b.state(lambda s: any(r["id"] == a.id for r in s["requests"]))
        b.do("accept", id=a.id)
        for one, other in ((a, b), (b, a)):
            one.state(lambda s: any(f["id"] == other.id for f in s["friends"]))

    def test_only_real_accounts(self) -> None:
        with self.assertRaises(Closed) as no:
            Player(self.port, "Faker", honest=False)
        self.assertIn("Microsoft account", str(no.exception))

    def test_friends_and_chat(self) -> None:
        ann, bob = self.join("Ann"), self.join("Bob")
        ann.do("say", to=bob.id, text="hi")
        self.assertIn("only write to friends", ann.wait("error")["text"])
        ann.do("add", name="Nobody")
        self.assertIn("never turned on", ann.wait("error")["text"])
        self.befriend(ann, bob)
        ann.do("say", to=bob.id, text="h\u00a7ci\n\u202ethere")
        self.assertEqual(bob.wait("say")["text"], "h ci  there")
        self.assertEqual(ann.wait("say")["from"], ann.id)  # shown in her other windows as well

        bob.ws.close()
        ann.state(lambda s: s["friends"][0]["status"] == "offline")
        ann.do("say", to=bob.id, text="read this later")
        ann.wait("say")
        bob = self.join("Bob", "game")
        self.assertEqual(bob.wait("say")["text"], "read this later")
        self.assertEqual(self.count("SELECT count(*) FROM waiting"), 0)
        ann.state(lambda s: s["friends"][0]["status"] == "game")

    def developer(self, name: str, key: str = "", code: str = "") -> Player:
        """A developer's menu. key: the password it has inside."""
        menu = Player.__new__(Player)
        menu.name, menu.id, menu.port, menu.seen = name, uuid(name), self.port, []
        menu.ws = WebSocketClient(f"ws://127.0.0.1:{self.port}/dev", "test")
        self.players.append(menu)
        menu.do("hello", name=name)
        proof = json.loads(menu.ws.receive(5)[1])["id"]
        Mojang.joined.add((name, proof))
        menu.do("proved", code=code or dev_menu.answer(key, proof, menu.id))
        menu.wait("welcome")
        return menu

    def dev_key(self, owner: str) -> str:
        dev_menu.make_key(Path(self.folder.name), uuid(owner))
        return json.loads((Path(self.folder.name) / dev_menu.FILE).read_text())["key"]

    def test_nobody_else_gets_into_the_dev_menu(self) -> None:
        def refused(*args: str) -> None:
            with self.assertRaises(Closed) as no:
                self.developer(*args)
            self.assertIn("not for you", str(no.exception))

        refused("Ann", "")  # not set up
        key = self.dev_key("Ann")
        if sys.platform != "win32":  # which has no such thing. The server runs on Linux
            self.assertEqual((Path(self.folder.name) / dev_menu.FILE).stat().st_mode & 0o777, 0o600)
        self.assertGreater(len(key), 200)
        refused("Bob", key)  # a stolen menu
        refused("Ann", "x" * 256)  # a menu someone made, on her account
        refused("Ann", "", "0" * 64)
        refused("Ann", "", "\u00e9")
        refused("Ann", "", dev_menu.answer(key, "pimc-" + "0" * 32, uuid("Ann")))  # an answer from before
        self.developer("Ann", key)
        self.dev_key("Ann")
        refused("Ann", key)  # replaced
        player = self.join("Ann", "game")
        for kind in ("look", "ban", "unfriend", "message"):  # not for a normal connection
            player.do(kind, id=uuid("Bob"), other=uuid("Ann"), text="x")
        player.do("add", name="Nobody")
        self.assertIn("never turned on", player.wait("error")["text"])

    def test_dev_menu(self) -> None:
        ann, bob, cat = self.join("Ann", "game"), self.join("Bob", "game"), self.join("Cat", "game")
        self.befriend(bob, cat)
        menu = self.developer("Ann", self.dev_key("Ann"))
        cat.do("say", to=bob.id, text="a secret")
        bob.wait("say")

        def look(**more: str) -> dict:
            menu.do("look", **more)
            return menu.wait("people")

        def done(kind: str, **more: str) -> str:
            menu.do(kind, **more)
            return menu.wait("done")["text"]

        def refused(kind: str, **more: str) -> str:
            menu.do(kind, **more)
            return menu.wait("error")["text"]

        seen = look(id=bob.id)
        self.assertEqual([p["name"] for p in seen["people"]], ["Ann", "Bob", "Cat"])
        self.assertEqual([p["friends"] for p in seen["people"]], [0, 1, 1])
        self.assertEqual([f["name"] for f in seen["one"]["friends"]], ["Cat"])
        self.assertNotIn("secret", json.dumps(seen))
        self.assertEqual([p["name"] for p in look(find="CA")["people"]], ["Cat"])
        self.assertEqual(seen["online"], 3)  # the menu itself is nobody

        menu.do("call", id=bob.id)  # a stranger
        self.assertEqual(bob.wait("ring")["name"], "Ann")
        self.assertEqual(look(id=bob.id)["one"]["call"], [])  # only ringing, until Bob wants it
        bob.do("answer", id=ann.id)
        ann.wait("call", lambda m: len(m["members"]) == 2)
        self.assertEqual(len(look(id=bob.id)["one"]["call"]), 2)
        self.assertIn("out of the call", done("endcall", id=bob.id))

        self.assertIn("are friends now", done("befriend", id=ann.id, other=bob.id))
        ann.state(lambda s: any(f["id"] == bob.id for f in s["friends"]))
        self.assertIn("already", refused("befriend", id=ann.id, other=bob.id))
        done("unfriend", id=bob.id, other=cat.id)
        cat.state(lambda s: not s["friends"])
        cat.do("block", id=ann.id)
        cat.state(lambda s: s["blocked"])
        self.assertIn("blocked", refused("befriend", id=ann.id, other=cat.id))
        self.assertIn("blocked", refused("call", id=cat.id))

        done("message", id=bob.id, text="hi\nBob")
        bob.wait("note", lambda m: m["text"] == "Message from the developer: hi Bob")
        self.assertIn("(3)", done("message", id="everyone", text="hello"))
        cat.wait("note", lambda m: m["text"].endswith("hello"))

        self.assertIn("yourself", refused("ban", id=ann.id))
        done("ban", id=cat.id)
        with self.assertRaises(Closed):
            cat.wait("never")
        with self.assertRaises(Closed):
            self.join("Cat")
        self.assertTrue(next(p for p in look()["people"] if p["name"] == "Cat")["banned"])
        done("unban", id=cat.id)
        self.join("Cat")
        for kind in ("ban", "order", "nonsense", "call", ""):
            refused(kind, id="nobody")

    def test_friends_survive_a_restart(self) -> None:
        self.befriend(self.join("Ann"), self.join("Bob"))
        self.stop()
        self.start()
        self.join("Ann").state(lambda s: s["friends"][0]["name"] == "Bob")

    def test_blocking(self) -> None:
        ann, bob = self.join("Ann", "game"), self.join("Bob")
        self.befriend(ann, bob)
        ann.do("host", title="Mine", version="26.4.1", public=True)
        bob.state(lambda s: s["worlds"])
        ann.do("block", id=bob.id)
        bob.state(lambda s: not s["friends"] and not s["worlds"])
        bob.do("visit", id=ann.id)
        self.assertIn("not open", bob.wait("error")["text"])
        bob.do("add", name="Ann")
        self.assertEqual(bob.wait("note")["text"], "Asked Ann")  # he can't tell
        self.assertEqual(self.count("SELECT count(*) FROM requests"), 0)

    def test_party(self) -> None:
        ann, bob, cat = self.join("Ann", "game"), self.join("Bob"), self.join("Cat")
        self.befriend(ann, bob)
        self.befriend(bob, cat)
        ann.do("invite", id=cat.id)
        self.assertIn("only invite friends", ann.wait("error")["text"])
        cat.do("enter", id=ann.id)
        self.assertIn("no longer valid", cat.wait("error")["text"])
        ann.do("invite", id=bob.id)
        bob.state(lambda s: s["invites"] == [{"id": ann.id, "name": "Ann"}])
        bob.do("enter", id=ann.id)
        bob.state(lambda s: len(s["party"]) == 2)
        bob.do("invite", id=cat.id)
        cat.state(lambda s: s["invites"])
        cat.do("enter", id=ann.id)
        cat.state(lambda s: len(s["party"]) == 3)
        cat.do("say", to="party", text="hello all")
        for player in (ann, bob, cat):
            self.assertEqual(player.wait("say")["to"], "party")
        ann.do("host", title="Party world", version="26.4.1")  # Cat isn't Ann's friend, only in her party
        cat.state(lambda s: s["worlds"] and s["worlds"][0]["title"] == "Party world")
        cat.do("kick", id=bob.id)
        self.assertIn("Only the leader", cat.wait("error")["text"])
        ann.do("kick", id=cat.id)
        cat.state(lambda s: not s["party"] and not s["worlds"])
        bob.do("leave")
        ann.state(lambda s: not s["party"])
        self.assertEqual(self.server.parties, {})

    def test_public_party(self) -> None:
        ann, bob, cat = self.join("Ann", "game"), self.join("Bob"), self.join("Cat", "game")
        ann.do("party", public=False)
        ann.do("party", public=True, most=3)
        party = bob.state(lambda s: s["parties"])["parties"][0]
        self.assertEqual((party["name"], party["members"], party["most"]), ("Ann", 1, 3))
        bob.do("join", code="wrong-code-1")
        self.assertIn("not open", bob.wait("error")["text"])
        bob.do("join", code=party["code"])
        self.assertEqual(bob.state(lambda s: len(s["party"]) == 2)["group"], {"code": party["code"], "public": True, "most": 3, "voice": []})
        bob.do("party", public=False)
        self.assertIn("Only the leader", bob.wait("error")["text"])
        cat.do("join", code=party["code"])
        cat.state(lambda s: len(s["party"]) == 3)
        dan = self.join("Dan")
        dan.do("join", code=party["code"])
        self.assertIn("full", dan.wait("error")["text"])
        ann.do("kick", id=cat.id)
        cat.state(lambda s: not s["party"] and not s["parties"])
        cat.do("join", code=party["code"])
        self.assertIn("not open", cat.wait("error")["text"])
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/party/{party['code']}", timeout=5) as page:
            self.assertIn(f"pimc://party/{party['code']}", page.read().decode())
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/party/%3Cscript%3E", timeout=5) as page:
            text = page.read().decode()
            self.assertIn("is over", text)
            self.assertNotIn("script", text)
        ann.do("party", public=False)
        dan.state(lambda s: not s["parties"])
        dan.do("join", code=party["code"])
        self.assertIn("not open", dan.wait("error")["text"])

    def test_the_leader_blocks_someone_in_the_party(self) -> None:
        ann, bob = self.join("Ann"), self.join("Bob")
        ann.do("party", public=True, most=4)
        code = bob.state(lambda s: s["parties"])["parties"][0]["code"]
        bob.do("join", code=code)
        ann.state(lambda s: len(s["party"]) == 2)
        ann.do("block", id=bob.id)
        bob.state(lambda s: not s["party"] and not s["parties"])
        self.assertEqual([p["id"] for p in ann.state(lambda s: len(s["party"]) == 1)["party"]], [ann.id])

    def test_the_party_goes_where_its_leader_goes(self) -> None:
        ann, bob, cat = self.join("Ann", "game"), self.join("Bob", "game"), self.join("Cat", "game")
        ann.do("party", public=True, most=8)
        code = bob.state(lambda s: s["parties"])["parties"][0]["code"]
        bob.do("join", code=code)
        bob.state(lambda s: s["party"])
        ann.do("at", address="play.example.com", version="26.4.1")
        way = bob.wait("follow")
        self.assertEqual((way["name"], way["address"], way["version"], way["host"]), ("Ann", "play.example.com", "26.4.1", ""))
        cat.do("join", code=code)
        self.assertEqual(cat.wait("follow")["address"], "play.example.com")  # who comes later, too
        bob.do("at", address="evil.example.com", version="26.4.1")  # not the leader
        ann.do("at", address="192.168.1.5:25565", version="26.4.1")
        self.assertIn("own network", ann.wait("note", lambda m: "network" in m["text"])["text"])
        ann.do("host", title="Hers", version="26.4.1")
        ann.do("at", host=ann.id)
        way = bob.wait("follow")
        self.assertEqual((way["host"], way["address"]), (ann.id, ""))
        self.assertEqual([m for m in cat.seen if "evil" in str(m)], [])
        # Strangers from a public party can't ring, and only see the leader's world
        cat.do("host", title="Cat's", version="26.4.1")
        cat.do("call", id=bob.id)
        self.assertIn("only call friends", cat.wait("error")["text"])
        self.assertEqual([w["host"] for w in bob.state(lambda s: s["worlds"])["worlds"]], [ann.id])
        bob.do("visit", id=cat.id, ref="1")
        self.assertIn("not open", bob.wait("error")["text"])
        ann.do("leave")
        self.assertEqual(bob.state(lambda s: s["party"] and s["party"][0]["id"] == bob.id)["group"]["public"], True)
        bob.do("at", address="next.example.com:25570", version="26.4.1")
        self.assertEqual(cat.wait("follow", lambda m: not m["host"])["address"], "next.example.com:25570")

    def test_addresses_to_follow_to(self) -> None:
        check, home = friends_server.server_address, friends_server.at_home
        for bad in (None, "", "localhost", "a.localhost:1", "127.0.0.1:25565", "[::1]", "0.0.0.0", "a b", "a/b", "a:99999", "169.254.1.1", "[::ffff:127.0.0.1]"):
            self.assertEqual(check(bad), "", bad)
        for good in ("play.example.com", "1.1.1.1:25565", "[2606:4700::1111]:25565", "192.168.0.4"):
            self.assertEqual(check(good), good)
        self.assertEqual([home(a) for a in ("10.0.0.2", "nas", "pi.local:25565", "[fd00::1]", "play.example.com:1", "1.1.1.1")], [True] * 4 + [False] * 2)

    def test_worlds_are_private_until_made_public(self) -> None:
        ann, cat = self.join("Ann", "game"), self.join("Cat")
        ann.do("host", title="Home", version="26.4.1", players=1, most=8)
        ann.state(lambda s: s["worlds"])
        cat.do("visit", id=ann.id)
        self.assertIn("not open", cat.wait("error")["text"])
        ann.do("host", title="Home", version="26.4.1", public=True)
        self.assertEqual(cat.state(lambda s: s["worlds"])["worlds"][0]["title"], "Home")
        ann.do("host", title="Home", version="26.4.1", public=False)
        cat.state(lambda s: not s["worlds"])
        ann.do("host", title="Home", version="26.4.1", public=True)
        cat.state(lambda s: s["worlds"])
        ann.ws.close()
        cat.state(lambda s: not s["worlds"])

    def test_the_mods_of_a_world(self) -> None:
        ann, bob, eve = self.join("Ann", "game"), self.join("Bob"), self.join("Eve")
        self.befriend(ann, bob)
        ann.do("host", title="W", version="26.4.1")
        bob.state(lambda s: s["worlds"])
        bob.do("wants", id=uuid("Ann"))
        self.assertIsNone(bob.wait("mods")["mods"])  # her game didn't tell yet
        mod = {"id": "blocks", "name": "Blocks\u202e", "version": "1", "sha1": "a" * 40, "adds": True, "needs": ["lib", "../x"], "url": "https://example.org"}
        ann.do("mods", mods=[mod, {"id": "../bad"}, 5], first=True, last=False)
        ann.do("mods", mods=[{"id": "lib", "sha1": "nonsense"}], first=False, last=True)
        ann.do("wants", id=uuid("Ann"))
        ann.wait("error")  # the server has read it all
        bob.do("wants", id=uuid("Ann"))
        self.assertEqual(
            bob.wait("mods", lambda m: m["mods"])["mods"],
            [
                {"id": "blocks", "name": "Blocks", "version": "1", "sha1": "a" * 40, "adds": True, "needs": ["lib"]},
                {"id": "lib", "name": "lib", "version": "", "sha1": "", "adds": False, "needs": []},
            ],
        )
        eve.do("wants", id=uuid("Ann"))  # a stranger, and the world is not public
        eve.wait("error")
        bob.do("mods", mods=[mod], first=True, last=True)  # not a host
        for _ in range(12):
            bob.do("wants", id=uuid("Ann"))
        bob.wait("error", lambda m: "Slow" in m["text"])

    def test_tunnel(self) -> None:
        ann, bob = self.join("Ann", "game"), self.join("Bob", "game")
        self.befriend(ann, bob)
        ann.do("host", title="Home", version="26.4.1")
        bob.state(lambda s: s["worlds"])
        bob.do("visit", id=ann.id, ref="7")
        host, guest = ann.wait("tunnel"), bob.wait("tunnel")
        self.assertEqual((host["side"], host["name"], guest["side"], guest["id"]), ("host", "Bob", "guest", "7"))
        self.assertNotEqual(host["ticket"], guest["ticket"])
        ends = [WebSocketClient(f"ws://127.0.0.1:{self.port}/tunnel", "test") for _ in range(2)]
        for end, side in zip(ends, (guest, host)):
            end.send(TEXT, side["ticket"].encode())
        big = bytes(range(256)) * 256
        ends[0].send(BINARY, big)
        self.assertEqual(ends[1].receive(5), (BINARY, big))
        ends[1].send(BINARY, b"back")
        self.assertEqual(ends[0].receive(5), (BINARY, b"back"))
        again = WebSocketClient(f"ws://127.0.0.1:{self.port}/tunnel", "test")
        again.send(TEXT, guest["ticket"].encode())
        with self.assertRaises(Closed):
            again.receive(5)
        ann.do("unhost")
        for end in ends:
            with self.assertRaises(OSError):
                end.receive(5)
            end.close()
        again.close()
        time.sleep(0.1)
        self.assertEqual(self.server.tickets, {})

    def test_launcher_sends_the_running_game(self) -> None:
        launcher = self.join("Bob")
        launcher.do("go", id=uuid("Ann"))
        self.assertIn("not running", launcher.wait("error")["text"])
        game = self.join("Bob", "game")
        launcher.do("go", id=uuid("Ann"))
        self.assertEqual(game.wait("go")["id"], uuid("Ann"))

    def test_who_is_here_and_emotes(self) -> None:
        a, b, c = (self.join(n, "game") for n in ("Ann", "Bob", "Cat"))
        a.do("near", ids=[b.id, c.id])
        b.do("near", ids=[a.id])
        self.assertEqual(a.wait("here")["ids"], [b.id])  # Cat doesn't say she is there, so nobody learns she is online
        self.assertEqual(b.wait("here")["ids"], [a.id])
        a.do("emote", id="wave")
        got = b.wait("emote")
        self.assertEqual((got["from"], got["id"]), (a.id, "wave"))
        self.assertLess(got["age"], 1000)
        a.do("emote", id="../x")
        a.wait("error")
        # Someone who comes later sees what is still going on
        c.do("near", ids=[a.id, b.id])
        self.assertEqual(c.wait("here")["ids"], [a.id])
        self.assertEqual(c.wait("emote")["id"], "wave")
        a.do("emote", id="")
        self.assertEqual((b.wait("emote")["id"], c.wait("emote")["id"]), ("", ""))
        self.assertEqual(sorted(a.wait("here")["ids"]), sorted([b.id, c.id]))
        a.do("block", id=c.id)
        self.assertEqual(c.wait("here")["ids"], [])
        self.assertEqual(a.wait("here")["ids"], [b.id])
        b.ws.close()
        self.assertEqual(a.wait("here")["ids"], [])

    def test_screens_are_shared(self) -> None:
        a, b, c = (self.join(n, "game") for n in ("Ann", "Bob", "Cat"))
        a.do("near", ids=[b.id])
        b.do("near", ids=[a.id])
        a.wait("here")
        place = {"in": "minecraft:overworld", "x": 1.5, "y": 70, "z": -3.25, "yaw": 90, "pitch": 0}
        video = {"url": "https://example.org/a.mp4", "number": 7, "at": 5000}
        a.do("props", screens=[{**place, "shows": "video"}], camera={**place, "live": True}, video=video)
        got = b.wait("props")
        self.assertEqual((got["from"], got["screens"], got["video"]), (a.id, [{**place, "shows": "video"}], video))
        self.assertEqual(got["camera"], {**place, "live": True})
        for bad in (
            {"screens": [place] * 17},
            {"screens": [{**place, "x": "1"}]},
            {"screens": [{**place, "x": float("nan")}]},
            {"screens": [{**place, "in": "a\nb"}]},
            {"screens": [], "video": {**video, "url": "file:///etc/passwd"}},
            {"screens": [], "video": {**video, "at": 1.5}},
            {"screens": None},
        ):
            a.do("props", **bad)
            a.wait("error")
        time.sleep(0.3)
        c.do("near", ids=[a.id])
        a.do("near", ids=[b.id, c.id])
        late = c.wait("props")  # someone who comes later knows how far the video is
        self.assertGreater(late["age"], 250)
        self.assertEqual(late["video"], video)
        a.do("props", screens=[], camera=None, video=None)
        self.assertEqual((b.wait("props")["screens"], c.wait("props")["video"]), ([], None))

    def media(self, player: Player) -> WebSocketClient:
        """The connection for sound and pictures that a player gets for a call."""
        socket = WebSocketClient(f"ws://127.0.0.1:{self.port}/media", "test")
        self.addCleanup(socket.close)
        socket.send(TEXT, player.wait("media")["ticket"].encode())
        return socket

    def party_of(self, a: Player, *others: Player) -> None:
        for b in others:
            self.befriend(a, b)
            a.do("invite", id=b.id)
            b.state(lambda s: s["invites"])
            b.do("enter", id=a.id)
            a.state(lambda s: any(p["id"] == b.id for p in s["party"]))

    def test_marks_in_the_world(self) -> None:
        a, b, c = self.join("Ann", "game"), self.join("Bob", "game"), self.join("Cat", "game")
        self.party_of(a, b)
        everyone = [a.id, b.id, c.id]
        spot = {"in": "minecraft:overworld", "x": 1.5, "y": 64, "z": -3.5}
        a.do("ping", kind="chest", **spot)  # not on the same server yet
        for p in (a, b, c):
            p.do("near", ids=everyone)
        b.wait("here", lambda m: a.id in m["ids"])
        a.wait("here", lambda m: b.id in m["ids"])
        a.do("ping", kind="danger", **spot)
        got = b.wait("ping")
        self.assertEqual({k: got[k] for k in ("kind", "name", "from", *spot)}, {"kind": "danger", "name": "Ann", "from": a.id, **spot})
        a.do("ping", kind="bomb", **spot)
        a.wait("error")
        a.do("ping", kind="look", **{**spot, "x": 1e99})
        a.wait("error")
        c.do("add", name="Nobody")
        c.wait("error")
        self.assertFalse([m for m in c.seen if m["t"] == "ping"])  # she isn't in the party

    def test_songs(self) -> None:
        a, b, c = self.join("Ann", "game"), self.join("Bob", "game"), self.join("Cat", "game")
        self.befriend(b, c)
        self.party_of(a, b)
        a.do("song", title="A §cSong\n", artist="Someone")
        b.state(lambda s: any((p.get("song") or {}).get("title") == "A  cSong" or (p.get("song") or {}).get("title", "").startswith("A ") for p in s["party"]))
        self.assertFalse([m for m in c.seen if "Someone" in str(m)])  # a friend, but not in the party
        b.do("queue", to=a.id, title="Wish", artist="")  # not on the same server yet
        b.wait("error")
        for p in (a, b, c):
            p.do("near", ids=[a.id, b.id, c.id])
        a.wait("here", lambda m: b.id in m["ids"])
        b.wait("here", lambda m: a.id in m["ids"])
        b.do("queue", to=a.id, title="Wish", artist="Other")
        got = a.wait("queue")
        self.assertEqual((got["from"], got["name"], got["title"], got["artist"]), (b.id, "Bob", "Wish", "Other"))
        c.do("queue", to=a.id, title="Stranger", artist="")
        c.wait("error")
        b.do("queue", to=a.id, title=" ", artist="")
        b.wait("error")
        a.do("song", title="")
        b.state(lambda s: len(s["party"]) == 2 and not any(p.get("song") for p in s["party"]))

    def gift_file(self, secret: str, file: bytes = b"") -> bytes:
        line = WebSocketClient(f"ws://127.0.0.1:{self.port}/gift", "test")
        try:
            line.send(TEXT, secret.encode())
            for at in range(0, len(file), 30000):
                line.send(BINARY, file[at : at + 30000])
            if file:
                line.receive(5)
                return b""
            size, got = int(line.receive(5)[1]), b""
            while len(got) < size:
                got += line.receive(5)[1]
            return got
        except (EOFError, OSError, ValueError):
            return b""
        finally:
            line.close()

    def test_showing_something_to_the_party(self) -> None:
        a, b, c = self.join("Ann", "game"), self.join("Bob", "game"), self.join("Cat", "game")
        a.do("gift", what="picture", name="x", size=5)
        self.assertIn("nobody else", a.wait("error")["text"])
        self.party_of(a, b)
        file = bytes(range(256)) * 300
        a.do("gift", what="picture", name="Our house\n", size=len(file))
        self.gift_file(a.wait("gift_want")["ticket"], file)
        told = b.wait("gift")
        self.assertEqual((told["what"], told["name"], told["owner"], told["from"]), ("picture", "Our house", "Ann", a.id))
        self.assertEqual(a.wait("gift")["id"], told["id"])
        b.do("gift_get", id=told["id"])
        ticket = b.wait("gift_file")["ticket"]
        self.assertEqual(self.gift_file(ticket), file)
        self.assertEqual(self.gift_file(ticket), b"")  # only once
        c.do("gift_get", id=told["id"])  # she was not in the party
        self.assertIn("not there", c.wait("error")["text"])
        self.assertFalse([m for m in c.seen if m["t"].startswith("gift")])
        for bad in ({"what": "program", "size": 5}, {"what": "place", "size": 5 << 20}, {"what": "place", "size": True}):
            a.do("gift", name="x", **bad)
            a.wait("error")
        self.server.gifts[told["id"]].until = 0
        b.do("gift_get", id=told["id"])
        self.assertIn("not there", b.wait("error")["text"])

    def page(self, path: str, **headers: str) -> tuple:
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status, answer.read(), answer.headers
        except urllib.error.HTTPError as no:
            return no.code, no.read(), no.headers

    def test_clips_by_link(self) -> None:
        a, b = self.join("Ann", "game"), self.join("Bob", "game")
        clip = b"\x1a\x45\xdf\xa3" + bytes(range(256)) * 300

        def share(file: bytes, **more: object) -> dict:
            a.do("gift", **{"what": "clip", "name": "clip-1.webm", "size": len(file), "link": True, **more})
            self.gift_file(a.wait("gift_want")["ticket"], file)
            return a.wait("shared_link")

        link = share(clip)
        self.assertEqual((link["name"], link["party"]), ("clip-1.webm", False))
        status, page, headers = self.page(f"/clip/{link['id']}")
        self.assertEqual(status, 200)
        self.assertIn(f'<video src="/clip/{link["id"]}.webm"', page.decode())
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        status, got, headers = self.page(f"/clip/{link['id']}.webm")
        self.assertEqual((status, got, headers["Content-Type"], headers["X-Content-Type-Options"]), (200, clip, "video/webm", "nosniff"))
        status, got, headers = self.page(f"/clip/{link['id']}.webm", Range="bytes=100-199")
        self.assertEqual((status, got, headers["Content-Range"]), (206, clip[100:200], f"bytes 100-199/{len(clip)}"))
        self.assertEqual(self.page(f"/clip/{link['id']}.webm", Range="bytes=99999999-")[0], 416)
        self.assertEqual(self.page(f"/clip/{link['id']}.jpg")[0], 404)
        self.assertEqual(self.page("/clip/%3Cscript%3E")[0], 404)

        b.do("end_link", id=link["id"])  # not hers
        a.do("gift", what="clip", name="x", size=3000, link=True)
        self.gift_file(a.wait("gift_want")["ticket"], b"<html>" * 500)  # no video at all
        self.assertEqual(self.page(f"/clip/{link['id']}")[0], 200)
        self.assertEqual(len(self.server.links), 1)
        a.do("end_link", id=link["id"])
        for _ in range(50):
            if not self.server.links:
                break
            time.sleep(0.02)
        self.assertEqual(self.page(f"/clip/{link['id']}")[0], 404)
        for bad in ({"what": "place", "size": 5}, {"what": "clip", "size": 11 << 20}, {"what": "picture", "size": 5 << 20}):
            a.do("gift", name="x", link=True, **bad)
            a.wait("error")

    def test_clips_end(self) -> None:
        a, b = self.join("Ann", "game"), self.join("Bob", "game")
        self.party_of(a, b)
        picture = b"\xff\xd8\xff" + b"x" * 50
        ids = []
        for _ in range(friends_server.LINKS + 1):
            for c in self.server.online[a.id]:
                c.gifts.left = 4
            a.do("gift", what="picture", name="p", size=len(picture), link=True)
            self.gift_file(a.wait("gift_want")["ticket"], picture)
            ids.append(a.wait("shared_link")["id"])
        self.assertEqual(list(self.server.links), ids[1:])  # the oldest one made room
        self.assertFalse([m for m in b.seen if m["t"] == "gift"])  # only a link, not for the party
        self.server.links[ids[1]].until = 0
        self.assertEqual(self.page(f"/clip/{ids[1]}")[0], 404)
        for c in self.server.online[a.id]:
            c.gifts.left = 4
        clip = b"\x1a\x45\xdf\xa3" + b"x" * 90
        a.do("gift", what="clip", name="c", size=len(clip))
        self.gift_file(a.wait("gift_want")["ticket"], clip)
        told = b.wait("gift")
        self.assertEqual((told["what"], self.page(f"/clip/{told['id']}")[0]), ("clip", 200))

    def test_a_world_by_link(self) -> None:
        a, b, c = self.join("Ann", "game"), self.join("Bob"), self.join("Cat")
        a.do("host", title="Castle <b>", version="26.3", players=1, most=8, public=False)
        link = a.wait("hosted")["link"]
        code = link.rsplit("/", 1)[1]
        status, page, _ = self.page(f"/world/{code}")
        self.assertEqual(status, 200)
        self.assertIn(f"pimc://world/{code}", page.decode())
        self.assertNotIn("<b>", page.decode().split("Castle")[1][:20])
        self.assertEqual(self.page("/world/abcdefghijkl")[0], 404)
        self.assertIn("pimc://modpack/fabulously-optimized", self.page("/modpack/fabulously-optimized")[1].decode())
        self.assertEqual(self.page("/modpack/%22onload")[0], 404)
        b.do("knock", code="abcdefghijkl")
        self.assertIn("not open", b.wait("error")["text"])
        b.do("knock", code=code)
        self.assertEqual(b.wait("knocked")["id"], a.id)
        b.state(lambda s: [w["host"] for w in s["worlds"]] == [a.id])
        self.assertIn("Bob opened", a.wait("note")["text"])
        a.do("block", id=c.id)
        a.state(lambda s: s["blocked"])
        c.do("knock", code=code)
        self.assertIn("not open", c.wait("error")["text"])
        a.do("unhost")
        b.state(lambda s: not s["worlds"])
        self.assertEqual(self.page(f"/world/{code}")[0], 404)

    def test_calls(self) -> None:
        a, b, c, d = (self.join(n, "game") for n in ("Ann", "Bob", "Cat", "Dan"))
        self.befriend(a, b)
        self.befriend(b, c)
        a.do("call", id=c.id)
        self.assertIn("only call friends", a.wait("error")["text"])
        a.do("answer", id=b.id)
        self.assertIn("over", a.wait("error")["text"])

        a.do("call", id=b.id)
        media_a = self.media(a)
        self.assertEqual(b.wait("ring")["from"], a.id)
        c.do("answer", id=a.id)  # it isn't for them
        self.assertIn("over", c.wait("error")["text"])
        b.do("answer", id=a.id)
        b.wait("ringless")
        media_b = self.media(b)
        both = a.wait("call", lambda m: len(m["members"]) == 2)
        self.assertEqual([m["shows"] for m in both["members"]], ["", ""])  # nothing is shown before someone wants to
        a.do("show", what="webcam", mic=False)
        shown = b.wait("call", lambda m: any(p["shows"] for p in m["members"]))
        self.assertEqual({p["id"]: (p["shows"], p["mic"]) for p in shown["members"]}, {a.id: ("webcam", False), b.id: ("", True)})

        media_a.send(BINARY, b"\x07not a kind of media")
        media_a.send(BINARY, b"\x01sound")
        self.assertEqual(media_b.receive(5), (BINARY, bytes.fromhex(a.id) + b"\x01sound"))
        media_b.send(BINARY, b"\x02picture")
        self.assertEqual(media_a.receive(5), (BINARY, bytes.fromhex(b.id) + b"\x02picture"))

        c.do("block", id=a.id)
        b.do("call", id=c.id)
        c.wait("ring")
        c.do("answer", id=b.id)
        self.assertIn("blocked", c.wait("error")["text"])
        b.do("hangup")
        self.assertEqual(a.wait("call", lambda m: len(m["members"]) < 2)["members"], [])  # nobody is left alone in a call
        d.do("show", what="game", mic=True)  # without a call nothing happens
        with self.assertRaises(Exception):
            while True:
                media_a.receive(5)

    def party(self, *players: Player) -> None:
        for other in players[1:]:
            self.befriend(players[0], other)
            players[0].do("invite", id=other.id)
            other.state(lambda s: s["invites"])
            other.do("enter", id=players[0].id)
            other.state(lambda s: len(s["party"]) > 1)

    def test_party_voice(self) -> None:
        a, b, c, d = (self.join(n, "game") for n in ("Ann", "Bob", "Cat", "Dan"))
        a.do("voice", on=True)
        self.assertIn("not in a party", a.wait("error")["text"])
        self.party(a, b, c)
        self.befriend(a, d)
        a.do("voice", on=True)
        media_a = self.media(a)
        alone = a.wait("call")
        self.assertEqual(([m["id"] for m in alone["members"]], alone["party"]), ([a.id], True))  # it waits for the others
        self.assertIn("voice chat", b.wait("note", lambda m: "voice" in m["text"])["text"])
        self.assertEqual(b.state(lambda s: s["group"]["voice"])["group"]["voice"], [a.id])
        a.do("call", id=d.id)
        self.assertIn("Invite Dan", a.wait("error")["text"])
        for other in (b, c):
            other.do("voice", on=True)
        media_b, media_c = self.media(b), self.media(c)
        a.wait("call", lambda m: len(m["members"]) == 3)
        media_a.send(BINARY, b"\x01sound")
        for media in (media_b, media_c):
            self.assertEqual(media.receive(5), (BINARY, bytes.fromhex(a.id) + b"\x01sound"))
        b.do("voice", on=False)
        self.assertEqual(b.wait("call", lambda m: not m["members"])["members"], [])
        a.wait("call", lambda m: len(m["members"]) == 2)
        a.do("kick", id=c.id)  # out of the party is out of its voice chat
        c.wait("call", lambda m: not m["members"])
        self.assertEqual(len(a.wait("call", lambda m: len(m["members"]) == 1)["members"]), 1)
        b.do("block", id=a.id)
        a.wait("call", lambda m: not m["members"])  # that ended the party
        a.state(lambda s: s["group"] is None)

    def test_party_voice_and_other_calls(self) -> None:
        a, b, c = (self.join(n, "game") for n in ("Ann", "Bob", "Cat"))
        self.party(a, b)
        self.befriend(a, c)
        a.do("call", id=c.id)
        c.wait("ring")
        c.do("answer", id=a.id)
        a.wait("call", lambda m: len(m["members"]) == 2)
        a.do("voice", on=True)  # leaves the other call
        c.wait("call", lambda m: not m["members"])
        a.wait("call", lambda m: m.get("party"))
        a.do("call", id=b.id)  # brings them in
        b.wait("ring")
        b.do("answer", id=a.id)
        b.wait("call", lambda m: len(m["members"]) == 2 and m["party"])
        a.ws.close()
        b.wait("call", lambda m: not m["members"])  # a party of one is over

    def test_faces(self) -> None:
        a, b = self.join("Ann", "game"), self.join("Bob", "game")
        self.party(a, b)
        face = "1" + "." * 32 + "ee....ee" + "." * 24 + "aabbcc" * 3 + "111"
        for wrong in ("no", 5, face + "d", face + "44", face[:-1] + "9", face + "\n"):
            a.do("face", face=wrong)
            self.assertIn("not a face", a.wait("error")["text"])
        a.do("face", face=face)
        self.assertEqual(a.state(lambda s: s["face"])["face"], face)
        b.state(lambda s: any(p["id"] == a.id and p["face"] == face for p in s["party"]))
        face += "8"  # with a height for the brows
        a.do("face", face=face)
        b.state(lambda s: any(p["id"] == a.id and p["face"] == face for p in s["party"]))
        a.do("voice", on=True)
        self.assertEqual(a.wait("call")["members"][0]["face"], face)
        a.do("face", face="")
        b.state(lambda s: not any(p["face"] for p in s["party"]))

    def emote_file(self, secret: str, file: bytes = b"", size: int = 0) -> bytes:
        """Sends a file with a ticket, or gets the one that the ticket is for."""
        line = WebSocketClient(f"ws://127.0.0.1:{self.port}/emote", "test")
        got = b""
        try:
            line.send(TEXT, f"{secret} {size or len(file)}".encode() if file else secret.encode())
            for at in range(0, len(file), 30_000):
                line.send(BINARY, file[at : at + 30_000])
            length = None
            while length is None or len(got) < length:
                kind, data = line.receive(3)
                if kind == TEXT:
                    length = int(data)
                else:
                    got += data
        except (Closed, OSError):  # refused, maybe while this was still sending
            pass
        finally:
            line.close()
        return got

    def test_emotes_that_players_added(self) -> None:
        a, b, c = (self.join(n, "game") for n in ("Ann", "Bob", "Cat"))
        file = bytes(range(256)) * 500
        name = "my_" + "".join(chr(97 + (x >> 4)) + chr(97 + (x & 15)) for x in hashlib.sha256(file).digest()[:10])
        a.do("near", ids=[b.id, c.id])
        b.do("near", ids=[a.id])
        b.wait("here")
        a.do("emote", id=name)
        self.assertEqual(b.wait("emote")["id"], name)
        c.do("emote_get", id=name)  # not here, so nobody tells her anything
        b.do("emote_get", id=name)
        b.do("emote_get", id="my_../../etc/passwd")
        ticket = a.wait("emote_want")
        self.assertEqual(ticket["id"], name)
        self.emote_file(ticket["ticket"], file[:-1] + b"x")  # not what the name says
        self.assertEqual(self.server.emotes, {})
        self.server.emote_waiting.clear()
        b.do("emote_get", id=name)
        secret = a.wait("emote_want")["ticket"]
        self.emote_file(secret, file)
        got = b.wait("emote_file")
        self.assertEqual((got["id"], self.emote_file(got["ticket"])), (name, file))
        self.assertEqual(self.emote_file(got["ticket"]), b"")  # only once
        self.assertEqual(self.emote_file(secret, file), b"")
        b.do("emote_get", id=name)  # now the server has it, and Ann isn't asked again
        self.assertEqual(self.emote_file(b.wait("emote_file")["ticket"]), file)
        self.assertEqual([m for m in a.seen + c.seen if m["t"].startswith("emote_")], [])

    def test_emotes_with_a_long_sound(self) -> None:
        a, b, c = (self.join(n, "game") for n in ("Ann", "Bob", "Cat"))
        a.do("near", ids=[b.id, c.id])
        for other in (b, c):
            other.do("near", ids=[a.id])
            other.wait("here")
        for size, kept in ((2_000_000, True), (friends_server.EMOTE_KEPT + 500_000, False)):
            file = hashlib.sha256(b"x").digest() * (size // 32)
            name = friends_server.emote_name(hashlib.sha256(file).digest())
            a.do("emote", id=name)
            for other in (b, c):
                other.wait("emote")
                other.do("emote_get", id=name)
            secret = a.wait("emote_want")["ticket"]
            giver = WebSocketClient(f"ws://127.0.0.1:{self.port}/emote", "test")
            giver.send(TEXT, f"{secret} {len(file)}".encode())
            takers = []
            for other in (b, c):
                takers.append(WebSocketClient(f"ws://127.0.0.1:{self.port}/emote", "test"))
                takers[-1].send(TEXT, other.wait("emote_file")["ticket"].encode())
                self.assertEqual(takers[-1].receive(5)[1], str(len(file)).encode())
            giver.send(BINARY, file[:30_000])
            for taker in takers:  # they have the beginning before the rest was even sent
                self.assertEqual(taker.receive(5)[1], file[:30_000])
            self.assertNotIn(name, self.server.emotes)
            takers.pop().close()  # one leaves, which doesn't stop the other
            got = bytearray(file[:30_000])
            reader = threading.Thread(target=lambda: [got.extend(takers[0].receive(10)[1]) for _ in iter(lambda: len(got) < len(file), False)])
            reader.start()
            for at in range(30_000, len(file), 30_000):
                giver.send(BINARY, file[at : at + 30_000])
            reader.join(20)
            self.assertEqual(bytes(got), file)
            with self.assertRaises((Closed, OSError)):
                giver.receive(5)
            self.assertEqual(name in self.server.emotes, kept)
            until = time.monotonic() + 5  # the server says goodbye first, and counts right after that
            while self.server.emote_lines and time.monotonic() < until:
                time.sleep(0.01)
            self.assertEqual(self.server.emote_lines, 0)
            takers[0].close()
            giver.close()

    def test_a_long_sound_that_is_another_one(self) -> None:
        a, b = (self.join(n, "game") for n in ("Ann", "Bob"))
        a.do("near", ids=[b.id])
        b.do("near", ids=[a.id])
        b.wait("here")
        name = "my_" + "a" * 20
        a.do("emote", id=name)
        b.wait("emote")
        b.do("emote_get", id=name)
        secret = a.wait("emote_want")["ticket"]
        sender = threading.Thread(target=self.emote_file, args=(secret, bytes(1_000_000)))
        sender.start()
        self.emote_file(b.wait("emote_file")["ticket"])
        sender.join(10)
        self.assertEqual(self.server.emotes, {})

    def test_too_big_emotes(self) -> None:
        a, b = (self.join(n, "game") for n in ("Ann", "Bob"))
        a.do("near", ids=[b.id])
        b.do("near", ids=[a.id])
        b.wait("here")
        a.do("emote", id="my_" + "a" * 20)
        b.wait("emote")
        b.do("emote_get", id="my_" + "a" * 20)
        self.emote_file(a.wait("emote_want")["ticket"], b"x", 10**12)
        self.assertEqual(self.server.emotes, {})
        friends_server.EMOTE_FILES, before = 100, friends_server.EMOTE_FILES
        try:
            for i in range(3):
                file = bytes([i]) * 60
                name = "my_" + "".join(chr(97 + (x >> 4)) + chr(97 + (x & 15)) for x in hashlib.sha256(file).digest()[:10])
                self.server.emote_tickets["t"] = (name, True, time.monotonic() + 9)
                self.emote_file("t", file)
            self.assertEqual(list(self.server.emotes), [name])  # the oldest ones make room
        finally:
            friends_server.EMOTE_FILES = before

    def test_emotes_in_the_lobby(self) -> None:
        a, b, c = (self.join(n, "game") for n in ("Ann", "Bob", "Cat"))
        self.party(a, b)
        a.do("emote", id="wave")  # on no server together, only in the party
        self.assertEqual(b.wait("emote")["id"], "wave")
        self.befriend(a, c)
        a.do("invite", id=c.id)
        c.state(lambda s: s["invites"])
        c.do("enter", id=a.id)
        self.assertEqual(c.wait("emote")["from"], a.id)  # still dancing when they come in

    def test_calls_from_the_launcher(self) -> None:
        a, b, old = self.join("Ann", "phone"), self.join("Bob", "game"), self.join("Cat")
        b2 = Player(self.port, "Bob", "phone")
        self.players.append(b2)
        self.befriend(a, b)
        self.befriend(a, old)
        a.do("call", id=old.id)
        self.assertIn("can't be called", a.wait("error")["text"])
        old.do("call", id=a.id)
        self.assertIn("Update", old.wait("error")["text"])
        a.do("call", id=b.id)
        self.assertEqual((b.wait("ring")["from"], b2.wait("ring")["from"]), (a.id, a.id))  # it rings everywhere
        b2.do("answer", id=a.id)
        b.wait("ringless")
        media_a, media_b = self.media(a), self.media(b2)
        a.wait("call", lambda m: len(m["members"]) == 2)
        a.do("show", what="video", mic=True)
        b2.wait("call", lambda m: any(p["shows"] == "video" for p in m["members"]))
        media_a.send(BINARY, b"\x03music")
        self.assertEqual(media_b.receive(5), (BINARY, bytes.fromhex(a.id) + b"\x03music"))
        b.ws.close()  # the game closes, the call is in the launcher
        time.sleep(0.2)
        media_a.send(BINARY, b"\x01still here")
        self.assertEqual(media_b.receive(5)[1][16:], b"\x01still here")

    def test_calls_end_when_someone_disappears(self) -> None:
        a, b = self.join("Ann", "game"), self.join("Bob", "game")
        self.befriend(a, b)
        a.do("call", id=b.id)
        b.wait("ring")
        a.do("hangup")
        b.wait("ringless")
        b.do("call", id=a.id)
        a.wait("ring")
        a.do("reject", id=b.id)
        self.assertEqual(b.wait("call", lambda m: not m["ringing"])["members"], [])
        a.do("call", id=b.id)
        b.wait("ring")
        b.do("answer", id=a.id)
        a.wait("call", lambda m: len(m["members"]) == 2)
        b.ws.close()
        self.assertEqual(a.wait("call", lambda m: len(m["members"]) < 2)["members"], [])

    def test_too_much_media_is_dropped(self) -> None:
        a, b = self.join("Ann", "game"), self.join("Bob", "game")
        self.befriend(a, b)
        a.do("call", id=b.id)
        b.wait("ring")
        b.do("answer", id=a.id)
        media_a, media_b = self.media(a), self.media(b)
        time.sleep(0.2)
        for _ in range(20):
            media_a.send(BINARY, b"\x02" + bytes(50_000))
        time.sleep(1.5)
        media_a.send(BINARY, b"\x01end")
        got = 0
        while media_b.receive(5)[1][16:] != b"\x01end":
            got += 1
        self.assertTrue(1 <= got <= 12, got)

    def test_one_address_cannot_flood_mojang(self) -> None:
        def closed_with() -> str:
            with socket.create_connection(("127.0.0.1", self.port), 5) as raw:
                raw.sendall(b"GET /ws HTTP/1.1\r\nCF-Connecting-IP: 192.0.2.7\r\nSec-WebSocket-Key: x\r\n\r\n")
                raw.sendall(encode(TEXT, b"[]", masked=True))
                return b"".join(iter(lambda: raw.recv(4096), b"")).decode(errors="replace")

        answers = [closed_with() for _ in range(friends_server.SIGN_INS[0] + 1)]
        self.assertIn("Hello is missing", answers[-2])
        self.assertIn("Too many sign-ins", answers[-1])
        self.join("Bob")  # others still get in

    def test_the_launchers_client(self) -> None:
        bob = self.join("Bob")
        account = Account("Ann", uuid("Ann"), "msa", access_token="secret")
        got: queue.Queue = queue.Queue()

        def prove(who: Account, proof: str) -> None:
            Mojang.joined.add((who.username, proof))

        def wait(kind: str) -> dict:
            while True:
                message = got.get(timeout=5)
                if message.get("t") == kind:
                    return message

        with mock.patch.object(friends, "prove_login", prove):
            client = friends.FriendsClient(f"ws://127.0.0.1:{self.port}", lambda: account, got.put, lambda _s: None)
            self.addCleanup(client.stop)
            wait("welcome")
            client.do("add", name="Bob")
            bob.state(lambda s: s["requests"])
            bob.do("accept", id=uuid("Ann"))
            self.assertIn("now your friend", wait("note")["text"] + wait("note")["text"])
            self.assertTrue(client.do("say", to=uuid("Bob"), text="h\u00e9llo"))
            self.assertEqual(bob.wait("say")["text"], "h\u00e9llo")
            client.stop()
            bob.state(lambda s: s["friends"][0]["status"] == "offline")

    def test_offline_players_are_told(self) -> None:
        said: queue.Queue = queue.Queue()
        friends.FriendsClient("ws://127.0.0.1:1", lambda: make_offline_account("Steve"), said.put, said.put)
        self.assertEqual(said.get(timeout=5), "Connecting…")
        self.assertIn("needs a Microsoft account", said.get(timeout=5))

    def test_never_signs_in_to_another_server(self) -> None:
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("asked Mojang")):
            for proof in ("", "-7c9d5b0044c130109a5d7b5fb5c317c02b4e28c1", "pimc-", "None"):
                with self.assertRaises(friends.LoginRefused):
                    friends.prove_login(Account("Ann", uuid("Ann"), "msa", access_token="secret"), proof)

    def test_what_the_game_is_told(self) -> None:
        cfg = LauncherConfig(profiles=[Profile("a", "A", "26.4.1"), Profile("b", "B", "26.4.1", pi_client=True)], active_profile_id="a")
        self.assertEqual(friends.launch_flags(cfg, "0" * 32), [])
        cfg.friends = True
        self.assertEqual(friends.launch_flags(cfg)[1:], ["-Dpiclient.friends.on=true"])
        self.assertEqual(friends.launch_flags(cfg, "0" * 32)[2:], ["-Dpiclient.join=" + "0" * 32])
        self.assertEqual(len(friends.launch_flags(cfg, "x -Dbad")), 2)
        with mock.patch.object(friends, "unavailable_reason", lambda _l, _v: ""):
            self.assertEqual(friends.profile_for(cfg, "26.4.1").id, "b")
            self.assertIsNone(friends.profile_for(cfg, "26.3"))
        paths = LauncherPaths(Path(self.folder.name) / "launcher")
        for server, kept in (("wss://my.example", "wss://my.example"), ("http://bad", FRIENDS_SERVER), ("wss://a b", FRIENDS_SERVER)):
            cfg.friends_server = server
            save_config(paths, cfg)
            self.assertEqual((load_config(paths).friends, load_config(paths).friends_server), (True, kept))

    def device(self, name: str, folder: str = "") -> "Reader":
        login = mock.patch.object(friends, "prove_login", lambda who, proof: Mojang.joined.add((who.username, proof)))
        login.start()
        self.addCleanup(login.stop)
        reader = Reader(self.port, name, Path(self.folder.name) / (folder or name))
        self.addCleanup(reader.stop)
        reader.until(lambda: "t" in reader.last)
        return reader

    @unittest.skipUnless(secret.POSSIBLE, "needs the Python package cryptography")
    def test_encrypted_messages(self) -> None:
        for a, b in (("Ann", "Bob"), ("Ann", "Cat")):
            self.befriend(self.join(a), self.join(b))
        for player in self.players:
            player.ws.close()
        ann, bob = self.device("Ann"), self.device("Bob")
        ann.until(lambda: ann.client.safe(bob.id) and bob.client.safe(ann.id))
        seen: list = []
        say = self.server.do_say
        self.server.do_say = lambda me, order: (seen.append(json.dumps(order)), say(me, order))
        ann.client.do("say", to=bob.id, text="the treasure is at 12 64 -8")
        for reader in (ann, bob):
            got = reader.wait("say")
            self.assertEqual((got["text"], got["safe"]), ("the treasure is at 12 64 -8", True))
        self.assertNotIn("treasure", seen[0])
        self.assertEqual(ann.client.circle.code(bob.id), bob.client.circle.code(ann.id))
        self.assertFalse(ann.client.safe(uuid("Cat")), "she has an old version")
        ann.client.do("say", to=uuid("Cat"), text="hi Cat")
        self.assertFalse(ann.wait("say")["safe"])
        cat = self.join("Cat")
        self.assertEqual(cat.wait("say")["text"], "hi Cat")

        # While he is away: it waits for a device that can read it, and nothing readable is stored
        bob.stop()
        ann.wait("state", lambda m: any(f["id"] == bob.id and f["status"] == "offline" for f in m["friends"]))
        ann.client.do("say", to=bob.id, text="for later")
        ann.wait("say")
        self.assertEqual(self.count("SELECT count(*) FROM waiting WHERE text='' AND box NOT LIKE '%later%'"), 1)
        old = self.join("Bob")
        old.do("say", to=ann.id, text="from an old launcher")
        self.assertTrue(ann.wait("say")["odd"], "his messages are encrypted otherwise")
        other = self.device("Bob", "his other computer")
        self.assertEqual(ann.wait("device")["name"], "Bob")
        self.assertEqual(self.count("SELECT count(*) FROM waiting"), 1, "only his first computer can read it")
        bob = self.device("Bob")
        self.assertEqual(bob.wait("say")["text"], "for later")
        self.assertEqual(self.count("SELECT count(*) FROM waiting"), 0)
        ann.client.do("say", to=bob.id, text="to both")
        self.assertEqual([r.wait("say")["text"] for r in (bob, other)], ["to both"] * 2)
        self.assertIn("Update", old.wait("say", lambda m: m["from"] == ann.id)["text"])

        # A party with someone whose version is too old
        for who in (old, cat):
            ann.client.do("invite", id=who.id)
            who.wait("state", lambda m: m["invites"])
            who.do("enter", id=ann.id)
        ann.wait("state", lambda m: len(m["party"]) == 3)
        ann.until(lambda: "Cat" in ann.client.about("party"))
        ann.client.do("say", to="party", text="all of you")
        self.assertEqual(bob.wait("say", lambda m: m["to"] == "party")["text"], "all of you")
        self.assertIn("Update", cat.wait("say", lambda m: m["to"] == "party")["text"])

    @unittest.skipUnless(secret.POSSIBLE, "needs the Python package cryptography")
    def test_encrypted_calls(self) -> None:
        self.befriend(self.join("Ann"), self.join("Bob"))
        for player in self.players:
            player.ws.close()
        ann, bob = self.device("Ann"), self.device("Bob")
        ann.until(lambda: any(f["status"] != "offline" for f in ann.last["friends"]))
        ann.client.do("call", id=bob.id)
        bob.wait("ring")
        bob.client.do("answer", id=ann.id)
        sockets = [self.media_of(r.wait("media")["ticket"]) for r in (ann, bob)]
        for reader in (ann, bob):
            reader.until(lambda reader=reader: reader.client.call_keys.state == "on" and reader.client.call_keys._theirs)
            self.assertIn("encrypted", calls.safety(reader.wait("call", lambda m: m["safe"] == "on")))
        for _ in range(3):
            packet = ann.client.call_keys.lock(calls.VOICE, b"my voice")
            sockets[0].send(BINARY, packet)
            data = sockets[1].receive(5)[1]
            self.assertNotIn(b"my voice", data)
            self.assertEqual(data[:16].hex(), ann.id)
            self.assertEqual(bob.client.call_keys.unlock(ann.id, data[16], data[17:]), (calls.VOICE, b"my voice"))

    def media_of(self, ticket: str) -> WebSocketClient:
        socket = WebSocketClient(f"ws://127.0.0.1:{self.port}/media", "test")
        self.addCleanup(socket.close)
        socket.send(TEXT, ticket.encode())
        return socket

    def test_boxes_have_to_look_right(self) -> None:
        ann, bob = self.join("Ann"), self.join("Bob")
        self.befriend(ann, bob)
        key, wrapped = "B" + "A" * 86 + "=", "A" * 64
        good = {"v": 1, "p": key, "e": key, "c": "A" * 40, "k": {"0" * 16: wrapped}}
        for bad in (
            "text", {}, {**good, "v": 2}, {**good, "p": "x"}, {**good, "c": "<b>"}, {**good, "k": {}}, {**good, "k": {"x": wrapped}},
            {**good, "k": {"0" * 16: 5}}, {**good, "k": {f"{i:016x}": wrapped for i in range(80)}},
        ):  # fmt: skip
            ann.do("say", to=bob.id, box=bad)
            ann.wait("error")
        ann.do("key", key="nonsense")
        ann.wait("error")
        ann.do("say", to=bob.id, box={**good, "more": "x" * 100})
        self.assertIn("Update", bob.wait("say")["text"])
        for i in range(9):  # the newest ones count
            player = self.join("Ann") if i == 8 else Player(self.port, "Ann")
            player.do("key", key="B" + "A" * 84 + f"{i}A=")
            player.wait("keys")
            player.ws.close()
        self.assertEqual(self.count("SELECT count(*) FROM keys"), friends_server.MOST_KEYS)

    def test_nonsense_is_survived(self) -> None:
        for junk in (b"[]", b"{}", b"[" * 5000, b'{"t":"host","players":[1]}', b'{"t":"add","name":{}}', b'{"t":"_gone"}', b"\xff"):
            player = self.join("Ann", "game")
            player.ws.send(TEXT, junk)
        self.join("Bob").do("say", to=5, text=5)
        self.join("Cat")

    def test_frames(self) -> None:
        for size in (0, 1, 3, 4, 125, 126, 65535, 65536):
            data = bytes(i % 251 for i in range(size))
            self.assertEqual(apply_mask(apply_mask(data, b"abcd"), b"abcd"), data)
            self.assertEqual(encode(BINARY, data, masked=False)[-size:] if size else b"", data)


if __name__ == "__main__":
    unittest.main()
