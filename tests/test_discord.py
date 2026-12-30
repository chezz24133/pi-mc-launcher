"""The Discord status, with a stand-in for Discord."""

import json
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pi_mc_launcher import discord_status as ds  # noqa: E402

PARTY = {"id": "p", "members": 2, "most": 4, "link": "https://friends.example/party/abcdefghijkl"}


class FakeDiscord:
    def __init__(self, folder: str, number: int = 0) -> None:
        self.shown: list = []
        self.hello: dict = {}
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(f"{folder}/discord-ipc-{number}")
        self.server.listen()
        self.line = None
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                self.line, _ = self.server.accept()
                file = self.line.makefile("rb")
                while head := file.read(8):
                    kind, size = struct.unpack("<ii", head)
                    message = json.loads(file.read(size))
                    if kind == 0:
                        self.hello = message
                        self._say(3, {"ping": 1})
                        self._say(1, {"cmd": "DISPATCH", "evt": "READY", "data": {}})
                    elif kind == 1:
                        self.shown.append(message["args"].get("activity"))
                        self._say(1, {"evt": "SOMETHING_ELSE"})
                        self._say(1, {"cmd": message["cmd"], "nonce": message["nonce"], "data": None})
            except OSError:
                if self.server.fileno() < 0:
                    return

    def _say(self, kind: int, message: dict) -> None:
        body = json.dumps(message).encode()
        self.line.sendall(struct.pack("<ii", kind, len(body)) + body)

    def close(self) -> None:
        self.server.close()
        if self.line:
            self.line.shutdown(socket.SHUT_RDWR)
            self.line.close()


def wait(check, seconds: float = 5) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "too late"
        time.sleep(0.01)


class DiscordTest(unittest.TestCase):
    def test_texts(self) -> None:
        def text(*args, **more):
            shown = ds.activity(1000.7, *args, **more)
            self.assertEqual(shown["timestamps"], {"start": 1000})
            return shown["details"], shown["state"]

        self.assertEqual(text(), ("In Launcher", "idling..."))
        self.assertEqual(text(busy=True), ("In Launcher", "doing stuff"))
        self.assertEqual(text("26.3"), ("In Minecraft 26.3", "in the main menu"))
        self.assertEqual(text("26.3", "a server"), ("In Minecraft 26.3", "in a server"))
        self.assertEqual(text("26.3", "a world", party=PARTY), ("In Minecraft 26.3", "in a public party"))
        shown = ds.activity(0, party=PARTY)
        self.assertEqual(shown["party"]["size"], [2, 4])
        self.assertEqual(shown["buttons"], [{"label": "Ask to Join", "url": PARTY["link"]}])
        self.assertNotIn("buttons", ds.activity(0, party={**PARTY, "members": 4}))

    def test_place(self) -> None:
        place = ds.Place()
        for line, now in (
            ("[Server thread/INFO]: Starting integrated minecraft server version 1.20.4", "a world"),
            ("[Server thread/INFO]: Stopping singleplayer server as player logged out", "the main menu"),
            ("[Render thread/INFO]: Connecting to play.example.com, 25565", "a server"),
            ("[Render thread/INFO]: [CHAT] The player is in a world", "a server"),
            ("[Render thread/INFO]: (Pi Client) The player is in the main menu\n", "the main menu"),
            ("[Render thread/INFO]: Connecting to play.example.com, 25565", "the main menu"),  # Pi Client knows better
        ):
            place.feed(line)
            self.assertEqual(place.now, now, line)

    def test_minecraft_is_not_found(self) -> None:
        args = ["-Xmx1G", "-DFabricMcEmu= net.minecraft.client.main.Main "]
        self.assertEqual(ds.hide_game(args, "net.fabricmc.loader.impl.launch.knot.KnotClient"), "net.fabricmc.loader.impl.launch.knot.KnotClient")
        self.assertEqual(args, ["-Xmx1G"])
        self.assertEqual(ds.hide_game(args, ds.MAIN_CLASS), "net/minecraft/client/main/Main")

    def test_links(self) -> None:
        self.assertEqual(ds.party_link("wss://friends.example", "abcdefghijkl"), PARTY["link"])
        self.assertEqual(ds.link_order("pimc://party/abc_efgh-jkl"), {"do": "party", "code": "abc_efgh-jkl"})
        for bad in ("", "--quit", "pimc://party/closed", "pimc://party/abcdefghijkl/x", "https://party/abcdefghijkl"):
            self.assertEqual(ds.link_order(bad), {}, bad)

    def test_a_game_on_its_own(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            log, told, lives = Path(folder) / "log", [], [True, True, False]
            log.write_text("The player is in a wor")

            def tell(place: str) -> None:
                told.append(place)
                with log.open("a") as out:
                    out.write("ld\n")

            with mock.patch.object(ds.time, "sleep"):
                ds.follow(1, log, lambda _pid: lives.pop(0), tell)
            self.assertEqual(told, ["the main menu", "a world"])

    @unittest.skipIf(sys.platform == "win32", "Windows has pipes instead")
    def test_talks_to_every_discord(self) -> None:
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, XDG_RUNTIME_DIR=folder), mock.patch.object(ds, "AGAIN", 0.1):
            os.mkdir(f"{folder}/snap.discord")
            one, two = FakeDiscord(folder), FakeDiscord(f"{folder}/snap.discord", 1)
            status = ds.DiscordStatus(slowest=0.01)
            try:
                status.show(ds.activity(5))
                wait(lambda: one.shown and two.shown)
                self.assertEqual(one.hello, {"v": 1, "client_id": "1467575385255448630"})
                self.assertEqual(one.shown[0], ds.activity(5))
                one.close()
                os.unlink(f"{folder}/discord-ipc-0")
                one = FakeDiscord(folder)  # it started again
                wait(lambda: one.shown)
                status.show(None)
                wait(lambda: one.shown[-1] is None and two.shown[-1] is None)
            finally:
                status.close()
                one.close()
                two.close()


if __name__ == "__main__":
    unittest.main()
