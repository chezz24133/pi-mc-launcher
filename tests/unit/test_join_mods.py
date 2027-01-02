"""Finding the mods of a world, and the priority of the game. Modrinth and the system services are stand-ins."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

ROOT = Path(__file__).resolve().parents[2]
from pi_mc_launcher.core import hyper, priority  # noqa: E402
from pi_mc_launcher.game import pi_client  # noqa: E402
from pi_mc_launcher.content import world_mods  # noqa: E402
from pi_mc_launcher.core.config import LauncherPaths, Profile  # noqa: E402


def jar(mod_id: str, version: str, inner: str = "") -> bytes:
    with tempfile.TemporaryFile() as file:
        with zipfile.ZipFile(file, "w") as z:
            z.writestr(zipfile.ZipInfo("fabric.mod.json"), json.dumps({"schemaVersion": 1, "id": mod_id, "version": version}))
            if inner:
                z.writestr(zipfile.ZipInfo(f"META-INF/jars/{inner}.jar"), jar(inner, "1"))
        file.seek(0)
        return file.read()


class Modrinth:
    """Two sides required for `both`, like most mods that add things."""

    def __init__(self) -> None:
        self.files: dict[str, tuple] = {}

    def add(self, mod_id: str, version: str, both: bool = True, host: str = "https://cdn.modrinth.com/") -> dict:
        data = jar(mod_id, version)
        sha1 = hashlib.sha1(data).hexdigest()
        file = {"url": f"{host}{mod_id}.jar", "filename": f"{mod_id}-{version}.jar", "primary": True, "size": len(data),
                "hashes": {"sha1": sha1, "sha512": hashlib.sha512(data).hexdigest()}}  # fmt: skip
        self.files[sha1] = (mod_id, {"project_id": "P" + mod_id, "version_number": version, "version_type": "release", "files": [file]}, both, data)
        return {"id": mod_id, "name": mod_id.title(), "version": version, "sha1": sha1, "adds": False, "needs": []}

    def post(self, _url: str, body: dict) -> dict:
        return {h: self.files[h][1] for h in body["hashes"] if h in self.files}

    def get(self, url: str, timeout: int = 0) -> list:
        if "/projects?" in url:
            return [{"id": "P" + i, "title": i.title(), "slug": i, "client_side": "required", "server_side": "required" if both else "optional"}
                    for i, _v, both, _d in self.files.values()]  # fmt: skip
        found = [v for i, v, _b, _d in self.files.values() if f"/project/{i}/version" in url]
        if not found:
            raise urllib.error.HTTPError(url, 404, "no", None, None)
        return found

    def download(self, url: str, dest: Path, expected_sha1: str) -> None:
        dest.write_bytes(self.files[expected_sha1][3])


class ModsTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.paths = LauncherPaths(Path(folder.name))
        self.profile = Profile(id="p", name="P", mc_version="26.4.1")
        self.mods = self.paths.game_dir(self.profile) / "mods"
        self.web = Modrinth()
        for name, stand_in in (("_post_json", self.web.post), ("fetch_json", self.web.get), ("download_file", self.web.download)):
            patch = mock.patch.object(world_mods, name, stand_in)
            patch.start()
            self.addCleanup(patch.stop)

    def plan(self, *mods: dict) -> world_mods.Plan:
        return world_mods.plan(world_mods.installed(self.mods), list(mods), "26.4.1")

    def test_only_what_is_needed(self) -> None:
        blocks = {**self.web.add("blocks", "2"), "adds": True, "needs": ["library"]}
        library, talk = self.web.add("library", "1", both=False), self.web.add("talk", "1")
        faster, own = self.web.add("faster", "1", both=False), {"id": "own", "name": "Own Mod", "version": "1", "sha1": "", "adds": True, "needs": []}
        plan = self.plan(faster, library, blocks, talk, own)
        self.assertEqual({m.id for m in plan.get}, {"blocks", "library", "talk"})
        self.assertEqual((plan.unknown, plan.swap), (["Own Mod"], set()))
        self.assertEqual(self.plan(), world_mods.Plan())

    def test_what_you_have(self) -> None:
        blocks = {**self.web.add("blocks", "2"), "adds": True, "needs": ["library"]}
        library = self.web.add("library", "2")
        (self.mods / "library.jar").write_bytes(jar("library", "1"))  # good enough
        (self.mods / "blocks.jar").write_bytes(jar("blocks", "2"))
        self.assertEqual(self.plan(blocks, library), world_mods.Plan())
        (self.mods / "blocks.jar").write_bytes(jar("blocks", "1 old"))
        plan = self.plan(blocks, library)
        self.assertEqual(([m.version for m in plan.get], plan.swap), (["2"], {"blocks"}))
        flags = world_mods.prepare(self.paths, self.profile, plan)
        folder = Path(flags[1].removeprefix("-Dfabric.modsFolder="))
        self.assertEqual([f.name for f in folder.iterdir()], ["library.jar"])
        self.assertEqual(sorted(f.name for f in self.mods.glob("*.jar")), ["blocks.jar", "library.jar"])  # his own stay
        self.assertEqual(world_mods.prepare(self.paths, self.profile, plan), flags)  # again, over the last time

    def test_files_come_only_from_modrinth_and_are_checked(self) -> None:
        elsewhere = {**self.web.add("elsewhere", "1", host="https://example.org/"), "adds": True}
        self.assertEqual(self.plan(elsewhere).unknown, ["Elsewhere"])
        self.web.add("blocks", "3")
        unknown_file = {"id": "blocks", "name": "Blocks", "version": "3", "sha1": "0" * 40, "adds": True, "needs": []}
        plan = self.plan(unknown_file)
        self.assertFalse(plan.get[0].exact)
        world_mods.prepare(self.paths, self.profile, plan)
        for wrong in ({"id": "other"}, {"sha512": "0" * 128}):
            plan = self.plan(unknown_file)
            for file in (self.paths.root / world_mods.FOLDER).glob("*.jar"):
                file.unlink()
            for key, value in wrong.items():
                setattr(plan.get[0], key, value)
            with self.assertRaises(RuntimeError):
                world_mods.prepare(self.paths, self.profile, plan)
            self.assertEqual(list((self.paths.root / world_mods.FOLDER).glob("*.jar*")), [])
        self.assertEqual(self.plan({"id": "../../x", "adds": True, "sha1": ""}), world_mods.Plan())

    def test_one_flag_with_all_mods(self) -> None:
        flags = ["-Xmx1G", "-Dfabric.addMods=/a", "-Da=b", "-Dfabric.addMods=/b"]
        pi_client.join_flags(flags)
        self.assertEqual(flags, ["-Xmx1G", "-Da=b", f"-Dfabric.addMods=/a{os.pathsep}/b"])

    def test_reads_why_a_server_sent_you_away(self) -> None:
        log = world_mods.Listener()
        lacks = "[Render thread/ERROR] (fabric-registry-sync) Registry entry (blocks:stone_{}) is missing from local registry (minecraft:block)"
        self.assertFalse(log.feed(lacks.format(0)))  # not while connecting
        log.feed("[Render thread/INFO] (Minecraft) Connecting to play.example.org, 25565")
        self.assertEqual([log.feed(lacks.format(n)) for n in range(3)], [True, False, False])
        self.assertFalse(log.feed("[CHAT] <Eve> " + lacks.format(1).replace("blocks", "evil")))
        self.assertEqual((log.address, log.ids, log.is_friend), ("play.example.org", ["blocks"], False))
        log.feed("Connecting to 127.0.0.1, 40000")
        self.assertEqual((log.address, log.ids, log.is_friend), ("127.0.0.1:40000", [], True))
        self.web.add("blocks", "5")

    def test_mods_for_a_server(self) -> None:
        for name in ("blocks", "library", "mine"):
            self.web.add(name, "5")
        blocks = next(v for i, v, _b, _d in self.web.files.values() if i == "blocks")
        blocks["dependencies"] = [{"project_id": "P" + i, "dependency_type": "required"} for i in ("library", "mine", "blocks")]
        plan = world_mods.plan_for_server(["blocks", "nothing"], "26.4.1", {"mine": "1"})
        self.assertEqual(([(m.id, m.library) for m in plan.get], plan.unknown), ([("blocks", False), ("library", True)], ["nothing"]))
        (self.mods / "other-name.jar").write_bytes(jar("library", "1"))  # known only once the file is here
        self.assertNotIn("library", world_mods.prepare(self.paths, self.profile, plan)[0])
        self.assertEqual(world_mods.plan_for_server(["blocks"], "26.4.1", {"blocks": "5"}).unknown, ["blocks"])  # it must be another version
        self.assertEqual(world_mods.plan_for_server(["blocks"], "26.4.1", {"blocks": "4"}).swap, {"blocks"})
        world_mods.remember(self.paths, "a.example", "26.4.1", ["blocks"])
        world_mods.remember(self.paths, "a.example", "26.4.1", ["more"])
        self.assertEqual(world_mods.remembered(self.paths, "a.example", "26.4.1"), ["blocks", "more"])
        self.assertEqual(world_mods.remembered(self.paths, "a.example", "26.3"), [])


@unittest.skipUnless(sys.platform == "linux", "Linux only")
class PriorityTest(unittest.TestCase):
    def setUp(self) -> None:
        code = "import ctypes,time; ctypes.CDLL(None).prctl(15, b'Render thread', 0, 0, 0); print(flush=True); time.sleep(60)"
        self.game = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
        self.addCleanup(lambda: (self.game.kill(), self.game.wait(), self.game.stdout.close()))
        self.game.stdout.readline()
        self.calls: list[tuple] = []

    def call(self, _system: bool, _service: tuple, method: str, _signature: str, args: tuple) -> tuple:
        self.calls.append((method, args))
        return (0,)

    def booster(self, call, **more: object) -> priority.Booster:
        for name, stand_in in (("_call", call), ("_variant", lambda _s, v: v)):
            patch = mock.patch.object(priority, name, stand_in)
            patch.start()
            self.addCleanup(patch.stop)
        booster = priority.Booster(self.game.pid, **more)
        self.addCleanup(booster.stop)
        return booster

    def test_levels(self) -> None:
        booster = self.booster(self.call, level="highest", gamemode=True)
        self.assertEqual([c[0] for c in self.calls], ["RegisterGameByPID", "StartTransientUnit", "MakeThreadHighPriorityWithPID"])
        self.assertEqual(self.calls[2][1], (self.game.pid, self.game.pid, -11))
        self.assertEqual(booster.about(), "GameMode on • 20× the processor share of other apps • Drawing goes first (-11)")
        booster.set("normal")
        until = time.monotonic() + 5
        while len(self.calls) < 5 and time.monotonic() < until:
            time.sleep(0.05)
        self.assertEqual((self.calls[3][0], self.calls[3][1][2]), ("SetUnitProperties", [("CPUWeight", 100), ("MemorySwapMax", 2**64 - 1)]))
        self.assertEqual(self.calls[4][1][2], 0)

    def test_hyper_drive_without_a_password(self) -> None:
        with mock.patch.object(priority, "ROOT", ("/bin/false",)):
            booster = self.booster(self.call, level="hyper")
            until = time.monotonic() + 5
            while "waits" in booster.about() and time.monotonic() < until:
                time.sleep(0.05)
            self.assertIn("did not get your password", booster.about())
            self.assertIn("Drawing goes first (-11)", booster.about())  # the rest still works

    def test_hyper_drive_puts_everything_back(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            cpu = Path(folder) / "devices/system/cpu/cpufreq/policy0"
            cpu.mkdir(parents=True)
            (cpu / "scaling_available_governors").write_text("ondemand performance\n")
            (cpu / "scaling_governor").write_text("ondemand\n")
            nices: dict[int, int] = {}
            with mock.patch.object(os, "setpriority", lambda _w, who, nice: nices.__setitem__(who, nice)):
                drive = hyper.Hyper(self.game.pid, os.getuid(), system=folder, latency=folder + "/latency")
                self.assertEqual((drive.on()["fast"], nices), (True, {self.game.pid: -20}))
                self.assertEqual((cpu / "scaling_governor").read_text(), "performance")
                with mock.patch.object(os, "getpriority", lambda _w, who: nices[who]):
                    drive.off()
            self.assertEqual(((cpu / "scaling_governor").read_text(), nices), ("ondemand", {self.game.pid: 0}))
            self.game.send_signal(signal.SIGKILL)
            time.sleep(0.2)
            self.assertFalse(drive.alive())
        for pid, user in ((1, os.getuid()), (os.getpid(), os.getuid() + 1), (2**22 + 1, os.getuid())):
            if (pid, user) != (1, 0):
                with self.assertRaises(SystemExit):
                    hyper.Hyper(pid, user)

    def test_normal_is_like_any_other_app(self) -> None:
        self.assertEqual(self.booster(self.call).about(), "Same share as other apps")
        self.assertEqual([c[0] for c in self.calls], ["StartTransientUnit"])

    def test_stays_in_memory_where_there_is_room(self) -> None:
        def about(level: str) -> tuple:
            self.calls.clear()
            text = self.booster(self.call, level=level).about()
            return "Stays in memory" in text, dict(self.calls[0][1][2])["MemorySwapMax"]

        with mock.patch.object(priority, "_room_to_stay", return_value=True):
            self.assertEqual(about("normal"), (True, 0))
            self.assertEqual(about("low"), (False, 2**64 - 1))
        self.assertEqual(about("normal"), (False, 2**64 - 1))  # this one is no Java
        game = subprocess.Popen([sys.executable, "-c", "input()", "-Xmx2432M"], stdin=subprocess.PIPE)
        self.addCleanup(game.wait)
        self.addCleanup(game.kill)
        self.addCleanup(game.stdin.close)
        time.sleep(0.2)
        for total, swap, room in ((7930, 9000, True), (7930, 1000, False), (3800, 9000, False)):
            with mock.patch.object(priority, "_megabytes", {"MemTotal": total, "SwapFree": swap}.get):
                self.assertEqual(priority._room_to_stay(game.pid), room, (total, swap))

    def test_a_computer_without_all_that(self) -> None:
        def _no(*_args: object) -> None:
            raise OSError("not here")

        self.assertEqual(self.booster(_no, level="high", gamemode=True).about(), "")


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsPriorityTest(unittest.TestCase):
    def test_priority_class(self) -> None:
        import ctypes

        game = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: (game.kill(), game.wait()))
        booster = priority.Booster(game.pid, "highest")
        self.addCleanup(booster.stop)
        ask = ctypes.windll.kernel32.GetPriorityClass
        ask.argtypes = [ctypes.c_void_p]
        self.assertEqual((ask(int(game._handle)), booster.about()), (0x80, "Highest"))

    def test_hyper_drive_and_back(self) -> None:
        from pi_mc_launcher.core import windows_power as power

        balanced = "381b4222-f694-41f0-9685-ff5bb260df2e"
        self.addCleanup(power._set_plan, power.plan())
        self.assertTrue(power._set_plan(balanced))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = {**os.environ, "PI_MC_DIR": folder.name}
        with mock.patch.dict(os.environ, env):
            game = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            self.addCleanup(lambda: (game.kill(), game.wait()))
            booster = priority.Booster(game.pid, "hyper")
            self.assertEqual((booster.about(), power.plan()), ("Hyper Drive on, processor at full speed", power.HIGH_PERFORMANCE))
            booster.set("high")
            time.sleep(1)
            self.assertEqual((booster.about(), power.plan()), ("High", balanced))
            booster.set("hyper")
            time.sleep(1)
            self.assertEqual(power.plan(), power.HIGH_PERFORMANCE)
            game.kill()
            booster.thread.join(10)
            self.assertEqual(power.plan(), balanced)
            # A launcher that is killed
            code = f"import sys, time; sys.path.insert(0, {str(ROOT / 'src')!r}); from pi_mc_launcher.core import windows_power as p; print(p.full_speed(), flush=True); time.sleep(60)"
            other = subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE, text=True)
            self.assertEqual(other.stdout.readline().strip(), "True")
            priority.put_back()
            self.assertEqual(power.plan(), power.HIGH_PERFORMANCE)  # it still needs it
            other.kill()
            other.wait()
            other.stdout.close()
            priority.put_back()
            self.assertEqual(power.plan(), balanced)

    def test_graphics_chip(self) -> None:
        import winreg

        from pi_mc_launcher.core import windows_power as power

        def _value() -> str:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, power.GPU_KEY) as key:
                try:
                    return winreg.QueryValueEx(key, java)[0]
                except FileNotFoundError:
                    return ""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        java = str((Path(folder.name) / "java.exe").resolve())
        Path(java).touch()
        with mock.patch.dict(os.environ, PI_MC_DIR=folder.name):
            power.choose_gpu(java, False)
            power.choose_gpu(java, True)
            self.assertEqual(_value(), "GpuPreference=2;")
            power.choose_gpu(java, False)
            self.assertEqual(_value(), "")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, power.GPU_KEY) as key:
                winreg.SetValueEx(key, java, 0, winreg.REG_SZ, "Other=1;GpuPreference=1;")
                power.choose_gpu(java, False)
                self.assertEqual(_value(), "Other=1;GpuPreference=1;")  # the player's own choice
                power.choose_gpu(java, True)
                self.assertEqual(_value(), "Other=1;GpuPreference=2;")
                winreg.DeleteValue(key, java)


if __name__ == "__main__":
    unittest.main()
