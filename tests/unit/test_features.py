"""Tests for recovery, worlds, snapshots, sharing and launch options. No network access."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from pi_mc_launcher.core import config, updates
from pi_mc_launcher.game import diagnostics, loaders, mojang, runner, pi_client, servers
from pi_mc_launcher.content import extras, mods, snapshots
from pi_mc_launcher.core.accounts import make_offline_account


class TempDataCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.paths = config.LauncherPaths(self.tmp / "data")
        self.cfg = config.load_config(self.paths)
        self.profile = self.cfg.profiles[0]
        self.game = self.paths.game_dir(self.profile)
        self.game.mkdir(parents=True, exist_ok=True)

    def make_world(self, name: str = "World") -> Path:
        world = self.game / "saves" / name
        (world / "region").mkdir(parents=True)
        (world / "level.dat").write_bytes(b"level-1")
        (world / "region" / "r.0.0.mca").write_bytes(b"chunk-1")
        return world


class TestConfigRecovery(TempDataCase):
    def test_damaged_config_falls_back_to_backup(self) -> None:
        self.profile.name = "Keep Me"
        config.save_config(self.paths, self.cfg)
        config.save_config(self.paths, self.cfg)  # the second save makes a backup of the first
        self.paths.config_file.write_text('{"profiles": [', encoding="utf-8")
        self.assertEqual(config.load_config(self.paths).profiles[0].name, "Keep Me")
        self.assertTrue(list(self.paths.config_file.parent.glob("config.corrupt-*.json")))

    @unittest.skipIf(sys.platform == "win32", "Windows protects the user folder instead")
    def test_config_is_private(self) -> None:
        config.save_config(self.paths, self.cfg)
        self.assertEqual(self.paths.config_file.stat().st_mode & 0o777, 0o600)

    def test_new_profile_does_not_adopt_existing_folder(self) -> None:
        first = config.unique_profile_id(self.paths, self.cfg, "My Pack")
        self.paths.instance_path(first).mkdir(parents=True)
        self.assertNotEqual(config.unique_profile_id(self.paths, self.cfg, "My Pack"), first)


class TestWorlds(TempDataCase):
    def test_backup_then_import_never_overwrites(self) -> None:
        world = self.make_world()
        backup = extras.backup_world(world, self.tmp / "backups")
        (world / "level.dat").write_bytes(b"level-2")
        restored = extras.import_world(backup, self.game)
        self.assertNotEqual(restored, world)
        self.assertEqual((restored / "level.dat").read_bytes(), b"level-1")
        self.assertEqual((world / "level.dat").read_bytes(), b"level-2")

    def test_import_rejects_non_worlds_and_path_traversal(self) -> None:
        plain = self.tmp / "plain.zip"
        with zipfile.ZipFile(plain, "w") as zf:
            zf.writestr("readme.txt", "hi")
        with self.assertRaises(ValueError):
            extras.import_world(plain, self.game)

        evil = self.tmp / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("W/level.dat", "x")
            zf.writestr("W/../../../escaped.txt", "x")
        try:
            extras.import_world(evil, self.game)
        except ValueError:
            pass
        self.assertFalse(list(self.tmp.rglob("escaped.txt")))
        self.assertFalse(list((self.game / "saves").glob(".importing-*")))


class TestSnapshots(TempDataCase):
    def test_rollback_removes_newer_chunks_and_keeps_other_worlds(self) -> None:
        world = self.make_world()
        snap = snapshots.create_snapshot(self.paths, self.profile)
        (world / "level.dat").write_bytes(b"level-2")
        (world / "region" / "r.1.0.mca").write_bytes(b"new chunk")
        other = self.make_world("Other")

        snapshots.restore_snapshot(self.paths, self.profile, snap.manifest_path)
        self.assertEqual((world / "level.dat").read_bytes(), b"level-1")
        self.assertFalse((world / "region" / "r.1.0.mca").exists())
        self.assertTrue((other / "level.dat").is_file())

        undo = next(s for s in snapshots.list_snapshots(self.paths, self.profile) if s.label == "pre-rollback")
        snapshots.restore_snapshot(self.paths, self.profile, undo.manifest_path)
        self.assertEqual((world / "region" / "r.1.0.mca").read_bytes(), b"new chunk")

    def test_incomplete_snapshot_changes_nothing(self) -> None:
        world = self.make_world()
        snap = snapshots.create_snapshot(self.paths, self.profile)
        (world / "level.dat").write_bytes(b"level-2")
        for obj in (self.paths.root / "snapshots" / "objects").rglob("*"):
            if obj.is_file() and obj.read_bytes() == b"chunk-1":
                obj.unlink()
        with self.assertRaises(RuntimeError):
            snapshots.restore_snapshot(self.paths, self.profile, snap.manifest_path)
        self.assertEqual((world / "level.dat").read_bytes(), b"level-2")

    def test_prune_keeps_manual_and_newest_automatic(self) -> None:
        world = self.make_world()
        label = sorted(snapshots.AUTO_LABELS)[0]
        manual = snapshots.create_snapshot(self.paths, self.profile)
        for i in range(4):
            (world / "level.dat").write_bytes(b"auto-%d" % i)
            snapshots.create_snapshot(self.paths, self.profile, label)
        deleted, freed = snapshots.prune_auto_snapshots(self.paths, 2, self.profile)
        left = snapshots.list_snapshots(self.paths, self.profile)
        self.assertEqual((deleted, len(left)), (2, 3))
        self.assertGreater(freed, 0)
        self.assertIn(manual.manifest_path, [s.manifest_path for s in left])
        snapshots.restore_snapshot(self.paths, self.profile, manual.manifest_path)
        self.assertEqual((world / "level.dat").read_bytes(), b"level-1")


class TestSharing(TempDataCase):
    def test_mrpack_roundtrip_without_network(self) -> None:
        (self.game / "mods").mkdir(exist_ok=True)
        (self.game / "mods" / "mine.jar").write_bytes(b"jar")
        (self.game / "config").mkdir(exist_ok=True)
        (self.game / "config" / "a.toml").write_text("x=1", encoding="utf-8")
        self.profile.loader, self.profile.loader_version = "fabric", "0.16.10"
        out = self.tmp / "pack.mrpack"
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            extras.export_mrpack(self.paths, self.profile, out)
        with zipfile.ZipFile(out) as zf:
            index = json.loads(zf.read("modrinth.index.json"))
            self.assertIn("overrides/mods/mine.jar", zf.namelist())
        self.assertEqual(index["dependencies"]["minecraft"], self.profile.mc_version)
        copy = extras.import_mrpack(out, self.paths, self.cfg)
        self.assertEqual((self.paths.game_dir(copy) / "config" / "a.toml").read_text(encoding="utf-8"), "x=1")

    @unittest.skipIf(sys.platform == "win32", "Windows has .lnk files instead")
    def test_desktop_shortcut_escapes_names(self) -> None:
        self.profile.name = "Evil\nExec=rm -rf"
        entry = extras.create_desktop_shortcut(self.profile, Path("/opt/a b/launcher.py"), self.tmp).read_text()
        execs = [line for line in entry.splitlines() if line.startswith("Exec=")]
        self.assertEqual(execs, [f'Exec=python3 "/opt/a b/launcher.py" --launch "{self.profile.id}"'])


class TestLaunchOptions(TempDataCase):
    def command(self, mc: str, **kwargs: str) -> tuple[list[str], dict[str, str]]:
        self.profile.mc_version, self.profile.java_path = mc, sys.executable
        jar = self.tmp / "client.jar"
        jar.write_bytes(b"")
        version = {"id": mc, "mainClass": "Main"}
        if runner.supports_quick_play(mc):
            quick = {"action": "allow", "features": {"is_quick_play_multiplayer": True}}
            value = ["--quickPlayMultiplayer", "${quickPlayMultiplayer}"]
            version["arguments"] = {"jvm": [], "game": [{"rules": [quick], "value": value}]}
        else:
            version["minecraftArguments"] = "--username ${auth_player_name}"
        prepared = mojang.PreparedLaunch(
            version_id=mc,
            resolved_json=version,
            client_jar=jar,
            classpath=[jar],
            natives_dir=self.tmp,
            assets_dir=self.tmp,
            asset_index_id=mc,
            java_major_required=8,
        )
        with mock.patch.object(runner, "java_major_of", return_value=21, create=True):
            return runner.build_launch_command(self.paths, self.profile, make_offline_account("Steve"), prepared, **kwargs)

    def test_old_versions_join_servers_with_legacy_flags(self) -> None:
        cmd, _ = self.command("1.16.5", quick_play_server="play.example.net:25570")
        self.assertEqual(cmd[cmd.index("--server") + 1], "play.example.net")
        self.assertEqual(cmd[cmd.index("--port") + 1], "25570")
        self.assertNotIn("--quickPlayMultiplayer", cmd)
        cmd, _ = self.command("1.21.4", quick_play_server="play.example.net:25570")
        self.assertEqual(cmd[cmd.index("--quickPlayMultiplayer") + 1], "play.example.net:25570")
        cmd, _ = self.command("1.21.4")
        self.assertNotIn("--quickPlayMultiplayer", cmd)

    def test_env_wrapper_and_fullscreen(self) -> None:
        self.profile.env_vars = 'FOO=1 BAR="two words"'
        self.profile.wrapper_command = "env -u NOTHING"
        self.profile.fullscreen = True
        cmd, env = self.command("1.21.4")
        self.assertEqual(cmd[:3], ["env", "-u", "NOTHING"])
        self.assertEqual((env["FOO"], env["BAR"]), ("1", "two words"))
        self.assertIn("--fullscreen", cmd)

    def test_bad_env_vars_are_explained(self) -> None:
        for bad in ("FOO", "1A=2", 'A="open'):
            with self.assertRaises(ValueError):
                runner.parse_env_vars(bad)


class TestVersionRules(unittest.TestCase):
    def test_minecraft_version_ranges(self) -> None:
        for mc, rule, ok in (
            ("1.21.1", "[1.21,1.21.1)", False),
            ("1.21", "[1.21,1.21.1)", True),
            ("1.21.4", ">=1.21.2 <1.21.5", True),
            ("1.21.5", ">=1.21.2 <1.21.5", False),
            ("1.20.4", "~1.20.1", True),
            ("1.21.1", "~1.20.1", False),
            ("1.21.4", "1.21.x", True),
            ("1.21.4", "*", True),
        ):
            with self.subTest(mc=mc, rule=rule):
                self.assertEqual(diagnostics._check_mc_mismatch(mc, rule) is None, ok)

    def test_lwjgl_without_arm_natives_is_raised(self) -> None:
        self.assertEqual(mojang._arm_lwjgl_version("3.2.2"), "3.2.3")
        self.assertEqual(mojang._arm_lwjgl_version("3.3.3"), "3.3.3")


class TestLoaderFiles(TempDataCase):
    """Forge/NeoForge installers build jars that the version JSON does not list."""

    JAR = "net/neoforged/neoforge/21.1.268/neoforge-21.1.268-client.jar"
    VID = "neoforge-21.1.268"

    def setUp(self) -> None:
        super().setUp()
        installer = self.tmp / "installer.jar"
        with zipfile.ZipFile(installer, "w") as zf:
            data = {"PATCHED": {"client": "[net.neoforged:neoforge:21.1.268:client]"}, "SHA": {"client": "'abc'"}}
            zf.writestr("install_profile.json", json.dumps({"data": data, "libraries": []}))
        vdir = self.paths.versions_dir / self.VID
        vdir.mkdir(parents=True)
        (vdir / f"{self.VID}.json").write_text("{}", encoding="utf-8")
        self.jar = self.paths.libraries_dir / self.JAR

        def fake_download(_url: str, dest: Path, *_a: object, **_k: object) -> None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(installer.read_bytes())

        def fake_run(*_a: object, **_k: object) -> mock.Mock:
            self.jar.parent.mkdir(parents=True, exist_ok=True)
            self.jar.write_bytes(b"patched")
            return mock.Mock(stdout=iter([]), wait=lambda: 0)

        for target, repl in (("download_file", fake_download), ("pick_best_java", lambda _m: "java")):
            patcher = mock.patch.object(loaders, target, repl)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(loaders.subprocess, "Popen", side_effect=fake_run)
        self.popen = patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_files_are_rebuilt_once(self) -> None:
        self.assertFalse(loaders.is_loader_installed(self.paths, self.VID))
        loaders._install_neoforge(self.paths, "21.1.268")
        self.assertTrue(self.jar.is_file())
        loaders._install_neoforge(self.paths, "21.1.268")
        self.assertEqual(self.popen.call_count, 1)
        self.jar.unlink()
        loaders._install_neoforge(self.paths, "21.1.268")
        self.assertEqual(self.popen.call_count, 2)

    def test_repair_notices_same_size_damage(self) -> None:
        loaders._install_neoforge(self.paths, "21.1.268")
        self.jar.write_bytes(b"PATCHED")
        self.assertTrue(loaders.is_loader_installed(self.paths, self.VID))
        loaders._install_neoforge(self.paths, "21.1.268", repair=True)
        self.assertEqual(self.jar.read_bytes(), b"patched")


class TestModScanner(TempDataCase):
    def add_mod(self, name: str, toml: str, wrap: bool = False) -> None:
        folder = self.game / "mods"
        folder.mkdir(exist_ok=True)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("META-INF/neoforge.mods.toml", toml)
        if wrap:  # a jar that only carries another mod
            inner, buf = buf.getvalue(), io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("META-INF/jarjar/inner-1.0.jar", inner)
        (folder / name).write_bytes(buf.getvalue())

    def test_wrapped_dependency_and_neoforge_1_21_rule(self) -> None:
        dep = '[[dependencies.a]]\nmodId="{}"\ntype="required"\nversionRange="{}"\n'
        self.add_mod("a.jar", '[[mods]]\nmodId="a"\n' + dep.format("lib_b", "[1,)") + dep.format("minecraft", "[1.21,1.21.1)"))
        report = diagnostics.scan_mods_folder(self.game / "mods", "1.21.1", "neoforge")
        self.assertIn("lib_b", report.missing_deps)
        self.add_mod("wrapper.jar", '[[mods]]\nmodId="lib_b"\n', wrap=True)
        report = diagnostics.scan_mods_folder(self.game / "mods", "1.21.1", "neoforge")
        self.assertEqual((report.missing_deps, report.version_mismatches), ({}, []))
        self.assertIsNotNone(diagnostics._check_mc_mismatch("1.21.1", "[1.21,1.21.1)", "forge"))


class TestPiClient(TempDataCase):
    def setUp(self) -> None:
        super().setUp()
        built = self.tmp / "built"
        built.mkdir()
        self.jar = built / "pi-client-mc26.jar"
        self.jar.write_bytes(b"v1")
        (built / "pi-client-mc1.21.11.jar").write_bytes(b"old minecraft")
        patcher = mock.patch.object(pi_client, "JAR_FOLDER", built)
        patcher.start()
        self.addCleanup(patcher.stop)

    def args(self, *before: str, **profile: object) -> list[str]:
        values = {"loader": "fabric", "mc_version": "26.4", "pi_client": True, **profile}
        jvm = list(before)
        pi_client.add_to_command(self.paths, config.Profile(id="p", name="P", **values), jvm)
        helpers = ["player", "music", "emote-sound", "clip", "webcam"] if sys.platform == "linux" else ["player", "music", "emote-sound", "clip"]
        player = [arg for arg in jvm if arg.startswith("-Dpiclient.")]
        style = f"-Dpiclient.loading={self.paths.root / 'pi-client' / 'loading.txt'}"
        self.assertEqual(player.count(style), 1 if jvm else 0)
        jvm = [arg for arg in jvm if arg != style]
        player = [arg for arg in player if arg != style]
        counts = dict(arg[len("-Dpiclient."):].split("=") for arg in player if re.match(r"-Dpiclient\.[\w-]+=", arg))
        self.assertEqual(sorted(counts), sorted(helpers) if jvm else [])
        self.assertEqual(len(player), sum(int(count) + 1 for count in counts.values()))
        return [arg for arg in jvm if arg not in player]

    def test_added_only_when_it_can_work(self) -> None:
        dest = self.paths.root / "pi-client" / "pi-client-mc26.jar"
        self.assertEqual(self.args(), [f"-Dfabric.addMods={dest}"])
        self.assertEqual(dest.read_bytes(), b"v1")
        self.assertEqual(self.args("-Dfabric.addMods=/x.jar"), [f"-Dfabric.addMods=/x.jar{os.pathsep}{dest}"])
        for change in ({"pi_client": False}, {"loader": "vanilla"}, {"loader": "neoforge"}, {"mc_version": "1.21.1"}, {"mc_version": "26.2"}):
            self.assertEqual(self.args(**change), [], change)
        self.assertEqual(len(self.args(mc_version="26.4.1")), 1)
        self.jar.unlink()
        self.assertEqual(self.args(), [])

    def test_each_minecraft_gets_its_own_jar(self) -> None:
        dest = self.paths.root / "pi-client" / "pi-client-mc1.21.11.jar"
        self.assertEqual(self.args(mc_version="1.21.11"), [f"-Dfabric.addMods={dest}"])
        self.assertEqual(dest.read_bytes(), b"old minecraft")

    def test_new_version_replaces_the_old_copy(self) -> None:
        self.args()
        (self.paths.root / "pi-client" / "pi-client.jar").write_bytes(b"from launcher 1.4")
        self.jar.write_bytes(b"v2")
        self.args()
        self.assertEqual([p.read_bytes() for p in (self.paths.root / "pi-client").iterdir()], [b"v2"])

    def test_switch_is_saved(self) -> None:
        cfg = config.load_config(self.paths)
        self.assertFalse(cfg.active_profile().pi_client)
        cfg.active_profile().pi_client = True
        config.save_config(self.paths, cfg)
        self.assertTrue(config.load_config(self.paths).active_profile().pi_client)


class TestRunning(TempDataCase):
    def test_a_second_start_reaches_the_first(self) -> None:
        import queue

        from pi_mc_launcher.core.running import FILE, Doorbell, ask

        folder, orders = self.tmp, queue.Queue()
        self.assertFalse(ask(folder, {"do": "show"}))
        first = Doorbell(folder, orders.put)
        if os.name != "nt":
            self.assertEqual((folder / FILE).stat().st_mode & 0o777, 0o600)
        self.assertTrue(ask(folder, {"do": "launch", "profile": "ä"}))
        self.assertEqual(orders.get(timeout=3), {"do": "launch", "profile": "ä"})
        there = json.loads((folder / FILE).read_text())
        (folder / FILE).write_text(json.dumps({**there, "word": "wrong"}))
        self.assertFalse(ask(folder, {"do": "quit"}))
        (folder / FILE).write_text(json.dumps(there))
        first.close()
        self.assertFalse((folder / FILE).exists())
        (folder / FILE).write_text(json.dumps(there))  # it crashed
        self.assertFalse(ask(folder, {"do": "show"}))
        self.assertTrue(orders.empty())

    @unittest.skipIf(os.name == "nt", "Linux only")
    def test_start_at_login(self) -> None:
        from pi_mc_launcher.core import running

        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.tmp)}):
            self.assertFalse(running.starts_at_login())
            running.start_at_login(True, Path("/opt/my launcher/launcher.py"))
            self.assertTrue(running.starts_at_login())
            text = running.login_file().read_text()
            self.assertIn('Exec=python3 "/opt/my launcher/launcher.py" --background\n', text)
            running.start_at_login(False, Path("x"))
            self.assertFalse(running.starts_at_login())

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_start_at_login_on_windows(self) -> None:
        from pi_mc_launcher.core import running

        with mock.patch.dict(os.environ, {"APPDATA": str(self.tmp)}):
            running.start_at_login(True, Path("C:/launcher.py"))
            self.assertTrue(running.starts_at_login())
            self.assertIn("--background".encode("utf-16-le"), running.login_file().read_bytes())
            running.start_at_login(False, Path("x"))
            self.assertFalse(running.starts_at_login())


class TestLauncherUpdates(TempDataCase):
    def release(self, tag: str, payload: bytes = b"new", digest: str = "") -> dict:
        digest = digest or "sha256:" + hashlib.sha256(payload).hexdigest()
        names = [f"PiMC-Launcher-{tag}-{arch}.AppImage" for arch in ("aarch64", "x86_64")]
        names += [f"pimc-launcher_{tag}_all.deb", "SHA256SUMS"]
        assets = [{"name": n, "browser_download_url": f"https://x.invalid/{n}", "size": 3, "digest": digest} for n in names]
        return {"tag_name": f"v{tag}", "body": "", "html_url": "https://x.invalid", "assets": assets}

    def check(self, tag: str, kind: str, current: str = "1.2.0", **kwargs: object) -> updates.Update | None:
        with mock.patch.object(updates, "fetch_json", return_value=self.release(tag, **kwargs)):
            return updates.check_for_update(kind, current)

    def install(self, update: updates.Update, kind: str, run: mock.Mock, payload: bytes = b"new") -> None:
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(payload)):
            with mock.patch.object(updates.subprocess, "run", run), mock.patch.object(updates.shutil, "which", return_value="x"):
                updates.install_update(update, kind, self.tmp)

    def test_version_order(self) -> None:
        for new, old, want in (
            ("1.2.0-3", "1.2.0", True),
            ("1.2.0-10", "1.2.0-9", True),
            ("1.10.0", "1.9.0-50", True),
            ("1.2.0", "1.2.0-3", False),
            ("1.2", "1.2.0", False),
            ("nightly", "1.2.0", False),
        ):
            self.assertEqual(updates.is_newer(new, old), want, (new, old))

    def test_picks_the_matching_file(self) -> None:
        self.assertIsNone(self.check("1.2.0", "deb"))
        self.assertTrue(self.check("1.3.0", "deb").file_name.endswith(".deb"))
        self.assertTrue(self.check("1.3.0", "appimage").file_name.endswith(".AppImage"))
        self.assertEqual(self.check("1.3.0", "source").file_url, "")
        self.assertEqual(self.check("1.3.0", "deb", digest="none").file_url, "")  # no checksum, no install

    def test_appimage_is_replaced_only_by_a_working_one(self) -> None:
        app = self.tmp / "PiMC.AppImage"
        app.write_bytes(b"old")
        update = self.check("1.3.0", "appimage")
        with mock.patch.dict(os.environ, {"APPIMAGE": str(app)}):
            with self.assertRaises(OSError):
                self.install(update, "appimage", mock.Mock(), payload=b"bad")
            with self.assertRaises(OSError):
                self.install(update, "appimage", mock.Mock(return_value=mock.Mock(returncode=1, stdout="")))
            self.assertEqual(app.read_bytes(), b"old")
            ok = mock.Mock(return_value=mock.Mock(returncode=0, stdout="PiMC Launcher 1.3.0"))
            self.install(update, "appimage", ok)
        self.assertEqual(app.read_bytes(), b"new")
        self.assertTrue(os.access(app, os.X_OK))
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.is_file()], ["PiMC.AppImage"])

    def test_deb_install_and_cancel(self) -> None:
        update = self.check("1.3.0", "deb")
        run = mock.Mock(return_value=mock.Mock(returncode=0, stdout="", stderr=""))
        self.install(update, "deb", run)
        self.assertEqual(run.call_args.args[0][:2], ["pkexec", "apt-get"])
        with self.assertRaises(updates.UpdateCancelled):
            self.install(update, "deb", mock.Mock(return_value=mock.Mock(returncode=126, stdout="", stderr="")))
        self.assertFalse(list(self.tmp.glob("*.deb*")))


class TestServerAddresses(unittest.TestCase):
    def test_parse_address(self) -> None:
        for text, want in (
            ("mc.example.net", ("mc.example.net", 25565)),
            ("mc.example.net:1234", ("mc.example.net", 1234)),
            ("[2001:db8::1]:1234", ("2001:db8::1", 1234)),
            ("2001:db8::1", ("2001:db8::1", 25565)),
        ):
            self.assertEqual(servers.parse_server_address(text), want)

    def test_srv_response(self) -> None:
        def name(host: str) -> bytes:
            return b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\0"

        rdata = struct.pack("!HHH", 0, 5, 25599) + name("real.example.net")
        packet = (
            struct.pack("!6H", 7, 0x8180, 1, 1, 0, 0)
            + name("_minecraft._tcp.example.net")
            + struct.pack("!HH", 33, 1)
            + b"\xc0\x0c"
            + struct.pack("!HHIH", 33, 1, 60, len(rdata))
            + rdata
        )
        self.assertEqual(servers._parse_srv_response(packet, 7), ("real.example.net", 25599))
        self.assertIsNone(servers._parse_srv_response(packet, 8))
        loop = packet[:12] + b"\xc0\x0c" + packet[12:]
        try:  # a name that points at itself must not hang
            servers._parse_srv_response(loop, 7)
        except ValueError:
            pass


class TestDownloads(TempDataCase):
    def test_failed_download_keeps_the_old_file(self) -> None:
        dest = self.tmp / "file.bin"
        dest.write_bytes(b"good")
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")), mock.patch("time.sleep"):
            with self.assertRaises(OSError):
                mojang.download_file("https://example.invalid/x", dest, "0" * 40)
        self.assertEqual(dest.read_bytes(), b"good")
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.is_file()], ["file.bin"])

    def test_unsafe_mod_filenames(self) -> None:
        for bad in ("../../evil.jar", "/etc/evil.jar"):
            try:
                self.assertNotIn(os.sep, mods.safe_filename(bad))
            except ValueError:
                pass


if __name__ == "__main__":
    unittest.main()
