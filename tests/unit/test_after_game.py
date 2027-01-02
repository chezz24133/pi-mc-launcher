"""The player's own scripts around a game, and copies of worlds on another drive."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from pi_mc_launcher.game import after_game  # noqa: E402
from pi_mc_launcher.social.discord_status import alive  # noqa: E402
from pi_mc_launcher.core.config import LauncherConfig, LauncherPaths, Profile, load_config, save_config  # noqa: E402

WINDOWS = sys.platform == "win32"
RCLONE = """#!{python}
import shutil, sys
from pathlib import Path
base = Path({base!r})
args = [a for a in sys.argv[1:] if not a.startswith("--") and a != "1"]
at = lambda text: base / text.split(":", 1)[1]
if args[0] == "copyto":
    at(args[2]).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(args[1], at(args[2]))
elif args[0] == "lsf":
    if not args[1].startswith("cloud:"):
        sys.exit("didn't find section in config file")
    print("\\n".join(p.name for p in at(args[1]).glob("*")))
elif args[0] == "deletefile":
    at(args[1]).unlink()
"""


class AfterGameTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.paths = LauncherPaths(self.base / "launcher")
        self.paths.ensure()
        self.profile = Profile(id="survival", name="Survival", mc_version="26.3")
        self.cfg = LauncherConfig(profiles=[self.profile])
        self.log: list = []
        self.drive = self.base / "drive"

    def world(self, name: str, changed: float = 0) -> Path:
        world = self.paths.game_dir(self.profile) / "saves" / name
        world.mkdir(parents=True)
        (world / "level.dat").write_text(name)
        (world / "session.lock").write_text("")
        when = time.time() + changed
        os.utime(world / "level.dat", (when, when))
        return world

    def script(self, folder: Path, name: str, lines: str) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (name + (".cmd" if WINDOWS else ".sh"))
        path.write_text(("@echo off\r\n" if WINDOWS else "#!/bin/sh\n") + lines + "\n")
        path.chmod(0o755)
        return path

    def told(self) -> str:
        return "\n".join(self.log)

    def test_scripts_run_in_order_and_know_the_game(self) -> None:
        hooks = after_game.prepare_hooks(self.paths, self.profile)
        say = "echo {} %PIMC_PROFILE% %PIMC_EXIT_CODE%" if WINDOWS else "echo {} $PIMC_PROFILE $PIMC_EXIT_CODE"
        self.script(hooks, "stop-2", say.format("second"))
        self.script(hooks, "stop-1", say.format("first"))
        self.script(hooks / "survival", "stop", say.format("own"))
        self.script(hooks / "other", "stop", say.format("wrong"))
        self.script(hooks, "stopwatch", say.format("wrong"))
        self.script(hooks, "start", say.format("wrong"))
        after_game.run_hooks(self.paths, self.profile, "stop", self.log.append, 3)
        self.assertEqual([line.strip() for line in self.log if line.startswith("  ")], ["first survival 3", "second survival 3", "own survival 3"])

    def test_a_broken_script_is_only_noted(self) -> None:
        hooks = after_game.prepare_hooks(self.paths, self.profile)
        self.script(hooks, "start-1", "exit 4")
        (hooks / "start-2.sh").write_text("no program")
        self.script(hooks, "start-3", "ping -n 30 127.0.0.1 >nul" if WINDOWS else "sleep 30 &\necho $!\nwait")
        with mock.patch.object(after_game, "START_TIMEOUT", 1):
            after_game.run_hooks(self.paths, self.profile, "start", self.log.append)
        self.assertIn("ended with code 4", self.told())
        self.assertIn("start-2.sh is skipped", self.told())
        self.assertIn("took longer", self.told())
        if not WINDOWS:  # there, the folder could not be deleted if something still ran in it
            child = int(next(line for line in self.log if line.strip().isdigit()))
            end = time.monotonic() + 5
            while alive(child) and time.monotonic() < end:
                time.sleep(0.05)
            self.assertFalse(alive(child), "what the script started is stopped too")

    def test_files_of_a_modpack_are_never_run(self) -> None:
        self.script(self.paths.game_dir(self.profile) / "hooks", "start", "echo bad")
        self.assertEqual(after_game.find_hooks(self.paths, self.profile, "start"), [])

    def test_only_worlds_that_were_played_are_copied(self) -> None:
        self.drive.mkdir()
        self.world("Old World", -5000)
        self.world("Played")
        self.cfg.backup_to = str(self.drive)
        self.assertEqual(after_game.finish(self.paths, self.cfg, self.profile, time.time() - 60, self.log.append), [])
        (made,) = (self.drive / "survival").iterdir()
        self.assertRegex(made.name, r"^world-Played-\d{8}-\d{6}\.zip$")
        with zipfile.ZipFile(made) as zf:
            self.assertEqual(zf.namelist(), ["Played/level.dat"])

    def test_too_many_copies_go_but_never_of_other_worlds(self) -> None:
        folder = self.drive / "survival"
        folder.mkdir(parents=True)
        keep = ["world-A-B-20200101-000000.zip", "holiday.zip", "world-A-20260103-000000.zip"]
        for name in [*keep, "world-A-20260101-000000.zip", "world-A-20260102-000000.zip"]:
            (folder / name).write_text("")
        new = after_game.copy_world(self.world("A"), str(self.drive), "survival", 2)
        self.assertEqual({p.name for p in folder.iterdir()}, {*keep, new})

    def test_without_the_drive_nothing_is_made(self) -> None:
        self.world("Played")
        self.cfg.backup_to = str(self.drive)
        (problem,) = after_game.finish(self.paths, self.cfg, self.profile, time.time() - 60, self.log.append)
        self.assertIn("plugged in", problem)
        self.assertFalse(self.drive.exists())

    def test_which_places_are_for_rclone(self) -> None:
        for place in ("nas:backups/pi", "my drive:"):
            self.assertTrue(after_game.is_remote(place), place)
        for place in ("C:\\Backups", "/media/usb", "/media/a:b", "backups"):
            self.assertFalse(after_game.is_remote(place), place)

    @unittest.skipIf(WINDOWS, "the stand-in for rclone is a script")
    def test_rclone(self) -> None:
        program = self.base / "rclone"
        program.write_text(RCLONE.format(python=sys.executable, base=str(self.drive)))
        program.chmod(0o755)
        old = self.drive / "pi" / "survival"
        old.mkdir(parents=True)
        (old / "world-A-20260101-000000.zip").write_text("")
        world = self.world("A")
        with mock.patch.object(after_game.shutil, "which", return_value=str(program)):
            new = after_game.copy_world(world, "cloud:pi", "survival", 1)
            self.assertEqual([p.name for p in old.iterdir()], [new])
            with self.assertRaisesRegex(after_game.BackupError, "section"):
                after_game.copy_world(world, "nowhere:pi", "survival", 1)

    def test_the_settings_are_kept(self) -> None:
        self.cfg.backup_to, self.cfg.backup_keep = "nas:x", 9
        save_config(self.paths, self.cfg)
        again = load_config(self.paths)
        self.assertEqual((again.backup_to, again.backup_keep), ("nas:x", 9))

    def test_it_goes_on_without_the_launcher(self) -> None:
        self.drive.mkdir()
        self.cfg.backup_to = str(self.drive)
        save_config(self.paths, self.cfg)
        self.world("Played")
        game = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(2)"])
        helper = after_game.start_helper([sys.executable, str(ROOT / "launcher.py")], game.pid, self.profile, time.time() - 60, self.paths.root)
        time.sleep(1)
        self.assertFalse((self.drive / "survival").exists(), "the game still runs")
        game.wait()
        self.assertEqual(helper.wait(40), 0)
        self.assertEqual(len(list((self.drive / "survival").iterdir())), 1)
        self.assertIn("is copied", after_game.log_file(self.paths, self.profile).read_text())


if __name__ == "__main__":
    unittest.main()
