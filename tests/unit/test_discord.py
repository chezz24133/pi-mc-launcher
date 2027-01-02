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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from pi_mc_launcher.social import discord_status as ds  # noqa: E402

PARTY = {"id": "p", "members": 2, "most": 4, "link": "https://friends.example/party/abcdefghijkl"}


class FakeDiscord:
    def __init__(self, folder: str, number: int = 0) -> None:
        self.shown: list = []
        self.pids: list = []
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
                        self.pids.append(message["args"]["pid"])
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

    def test_overlay(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)

            def running(pid: str, name: str, env: bytes) -> None:
                (proc / pid).mkdir(exist_ok=True)
                (proc / pid / "comm").write_text(name + "\n")
                (proc / pid / "environ").write_bytes(env)

            with mock.patch.object(ds.sys, "platform", "linux"):
                running("7", "legcord", b"DISPLAY=:0\0")
                (proc / "8").mkdir()  # just ended
                self.assertEqual(ds.overlay(proc), "")
                running("9", "discord-phoenix", b"DISPLAY=:0\0XDG_SESSION_TYPE=x11\0")
                self.assertEqual(ds.overlay(proc), "x11")
                running("9", "discord-phoenix", b"DISPLAY=:0\0WAYLAND_DISPLAY=wayland-0\0")
                self.assertEqual(ds.overlay(proc), "wayland")
            with mock.patch.object(ds.sys, "platform", "win32"):
                self.assertEqual(ds.overlay(proc), "")

        env = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland"}
        ds.show_window_to_x11(env)
        self.assertEqual(env, {"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11", "SDL_VIDEO_DRIVER": "x11", "SDL_VIDEODRIVER": "x11"})
        only_wayland = {"WAYLAND_DISPLAY": "wayland-0"}
        ds.show_window_to_x11(only_wayland)
        self.assertEqual(only_wayland, {"WAYLAND_DISPLAY": "wayland-0"})

    def test_links(self) -> None:
        self.assertEqual(ds.party_link("wss://friends.example", "abcdefghijkl"), PARTY["link"])
        self.assertEqual(ds.link_order("pimc://party/abc_efgh-jkl"), {"do": "party", "code": "abc_efgh-jkl"})
        self.assertEqual(ds.link_order("pimc://world/abc_efgh-jkl/"), {"do": "world", "code": "abc_efgh-jkl"})
        self.assertEqual(ds.link_order("pimc://modpack/fabulously-optimized"), {"do": "modpack", "project": "fabulously-optimized"})
        self.assertEqual(ds.modpack_link("wss://friends.example", "abc"), "https://friends.example/modpack/abc")
        for bad in ("", "--quit", "pimc://open", "pimc://modpack/../x", "pimc://modpack/a%2Fb", "pimc://modpack/https://x/y.mrpack", "pimc://party/closed", "pimc://party/abcdefghijkl/x", "https://party/abcdefghijkl"):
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
                self.assertEqual(one.pids[0], os.getpid())
                status.show(ds.activity(5), 4321)  # the same, but now it is the game
                wait(lambda: one.pids[-1] == 4321)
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
