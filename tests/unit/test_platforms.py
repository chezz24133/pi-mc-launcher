"""Windows and x86_64 support. Some of these only run on Windows."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from pi_mc_launcher.core import config, system, updates  # noqa: E402
from pi_mc_launcher.content import extras, mods  # noqa: E402
from pi_mc_launcher.game import mojang, runner  # noqa: E402

on_windows = unittest.skipUnless(system.IS_WINDOWS, "Windows only")


def _native(name: str) -> dict:
    return {"name": name, "rules": [{"action": "allow", "os": {"name": "windows"}}],
            "downloads": {"artifact": {"url": "https://x/a.jar", "path": "a.jar"}}}  # fmt: skip


class PlatformTests(unittest.TestCase):
    def test_windows_natives_are_only_for_this_processor(self) -> None:
        for classifier, wanted in (("natives-windows", True), ("natives-windows-x86", False), ("natives-windows-arm64", False)):
            targets = mojang._resolve_library_targets(_native(f"org.lwjgl:lwjgl:3.3.3:{classifier}"), "windows", "x86_64", None)
            self.assertEqual(targets != (None, None), wanted, classifier)
        self.assertEqual(
            mojang._resolve_library_targets(_native("org.lwjgl:lwjgl:3.3.3:natives-windows"), "linux", "x86_64", None),
            (None, None),
        )

    def test_native_files_for_other_processors_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jar, out = Path(tmp) / "n.jar", Path(tmp) / "out"
            out.mkdir()
            with zipfile.ZipFile(jar, "w") as zf:
                for arch in ("x64", "x86", "arm64"):
                    zf.writestr(f"windows/{arch}/org/lwjgl/lwjgl.dll", arch)
            mojang._extract_native_jar(jar, out, "x86_64")
            self.assertEqual((out / "lwjgl.dll").read_text(), "x64")

    def test_files_stay_in_their_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve() / "game"
            self.assertEqual(extras._safe_extract_path(base, "mods/a.jar"), base / "mods" / "a.jar")
            bad = ["../game2/a", "/etc/a"] + (["..\\a", "C:\\a", "D:a"] if system.IS_WINDOWS else [])
            for name in bad:
                with self.assertRaises(ValueError, msg=name):
                    extras._safe_extract_path(base, name)
        with mock.patch.object(mods, "IS_WINDOWS", True), self.assertRaises(ValueError):
            mods.safe_filename("C:evil.jar")

    def test_windows_version_rule(self) -> None:
        rule = [{"action": "allow", "os": {"name": "windows", "version": "^10\\."}}]
        with mock.patch("platform.version", return_value="10.0.26100"):
            self.assertTrue(mojang.rules_allow(rule, "windows", "x86_64"))

    def test_updates_match_the_processor(self) -> None:
        names = ("a-aarch64.AppImage", "a-x86_64.AppImage", "a_all.deb", "a-windows-x86_64.zip", "a-windows-x86_64-setup.exe")
        assets = [{"name": n} for n in names]
        for arch, kind, wanted in (
            ("arm64", "appimage", names[0]), ("x86_64", "appimage", names[1]), ("x86_64", "deb", names[2]),
            ("x86_64", "windows", names[4]),
        ):  # fmt: skip
            with mock.patch.object(updates, "detect_arch", return_value=("linux", arch, None)):
                self.assertEqual(updates._pick_asset(assets, kind), {"name": wanted})
        self.assertIsNone(updates._pick_asset(assets, "portable"))

    def test_windows_update_runs_the_installer(self) -> None:
        update = updates.Update("9.0", "", "", file_name="x-setup.exe")
        self.assertEqual(
            updates.restart_command(update, "windows", Path("cache"), Path("launcher.py")),
            [str(Path("cache") / "x-setup.exe"), "/SILENT", "/update=yes"],
        )

    def test_windows_paths_in_options(self) -> None:
        with mock.patch.object(runner, "IS_WINDOWS", True):
            self.assertEqual(runner._split_shell(r'-Da=C:\x "-Db=C:\y z"', "Flags"), [r"-Da=C:\x", r"-Db=C:\y z"])
        with mock.patch.object(runner, "IS_WINDOWS", False):
            self.assertEqual(runner._split_shell(r'a\ b "c d" #e', "Flags"), ["a b", "c d", "#e"])

    def test_links_blocked_by_windows_are_explained(self) -> None:
        error = OSError("no")
        error.winerror = 1314  # type: ignore[attr-defined]
        with mock.patch.object(Path, "symlink_to", side_effect=error):
            with self.assertRaisesRegex(PermissionError, "Developer Mode"):
                system.link(Path("a"), Path("b"))

    @on_windows
    def test_hardware(self) -> None:
        self.assertGreater(config.detect_total_ram_mb(), 1000)
        self.assertEqual(config.detect_arch(), ("windows", "x86_64", None))
        for server in system.nameservers():
            self.assertRegex(server, r"^[\d.]+$")

    @on_windows
    def test_shortcut(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile = config.Profile(id="a b", name='My "best": world?', mc_version="1.21.11")
            link = extras.create_desktop_shortcut(profile, Path("launcher.py"), Path(tmp))
            self.assertTrue(link.is_file())
            self.assertIn("--launch".encode("utf-16-le"), link.read_bytes())

    @on_windows
    def test_replace_waits_for_other_programs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            new, old = Path(tmp) / "new", Path(tmp) / "old"
            new.write_text("new")
            old.write_text("old")
            code = "import sys,time; f=open(sys.argv[1]); print('open',flush=True); time.sleep(.4)"
            reader = subprocess.Popen([sys.executable, "-c", code, str(old)], stdout=subprocess.PIPE)
            assert reader.stdout is not None
            reader.stdout.readline()
            system.replace_file(new, old)
            self.assertEqual(old.read_text(), "new")
            reader.communicate()

    @on_windows
    def test_default_folder(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("PI_MC_DIR", None)
            self.assertEqual(config.default_data_dir().parent, Path(os.environ["LOCALAPPDATA"]))


if __name__ == "__main__":
    unittest.main()
