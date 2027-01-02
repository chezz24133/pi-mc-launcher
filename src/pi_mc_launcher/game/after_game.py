"""What happens around a game: the player's own scripts, and copies of the worlds somewhere else once it is over."""

from __future__ import annotations

import datetime
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ..core.bundle import child_env
from ..core.config import LauncherConfig, LauncherPaths, Profile, load_config
from ..social.discord_status import alive
from ..content.extras import backup_world
from ..core.system import IS_WINDOWS, NO_WINDOW

START_TIMEOUT = 60  # seconds: the game waits for these
STOP_TIMEOUT = 600
COPY_TIMEOUT = 6 * 3600  # a big world over a slow line
Log = Callable[[str], None]

README = """Scripts in this folder run when a game starts or ends.

start*   before the game, for example start.sh. The game waits for it, at most a minute.
stop*    after the game, for example stop.sh.

Put them here for every profile, or in a folder with the profile's id for only that one.
More than one is fine (start-1.sh, start-2.sh): they run one after the other, by name.
On Linux a script must be executable: chmod +x start.sh
On Windows use .bat, .cmd, .ps1 or .exe.

They are told about the game with these environment variables:
PIMC_EVENT (start or stop), PIMC_PROFILE, PIMC_PROFILE_NAME, PIMC_VERSION, PIMC_LOADER, PIMC_GAME_DIR,
and PIMC_EXIT_CODE after the game, if the launcher knows it.

A script that fails never keeps the game from starting. What it prints is in the launcher's log.
"""


# Scripts


def hooks_dir(paths: LauncherPaths) -> Path:
    """Not inside the profile's own folder: a modpack could put files there, and nobody should run those."""
    return paths.root / "hooks"


def prepare_hooks(paths: LauncherPaths, profile: Profile) -> Path:
    folder = hooks_dir(paths)
    (folder / paths.instance_path(profile.id).name).mkdir(parents=True, exist_ok=True)
    (folder / "README.txt").write_text(README, encoding="utf-8")
    return folder


def find_hooks(paths: LauncherPaths, profile: Profile, event: str) -> List[Path]:
    found: List[Path] = []
    for folder in (hooks_dir(paths), hooks_dir(paths) / paths.instance_path(profile.id).name):
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if not re.match(rf"{event}(?![a-z])", path.name.lower()) or not path.is_file():
                continue
            if path.name.endswith(("~", ".bak", ".txt", ".md")):
                continue
            found.append(path)
    return found


def _command(script: Path) -> List[str]:
    if IS_WINDOWS and script.suffix.lower() == ".ps1":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    return [str(script)]


def run_hooks(paths: LauncherPaths, profile: Profile, event: str, log: Log, exit_code: Optional[int] = None) -> None:
    """Never raises: a broken script must not keep anyone from playing."""
    for script in find_hooks(paths, profile, event):
        if IS_WINDOWS:
            if script.suffix.lower() not in (".bat", ".cmd", ".ps1", ".exe"):
                log(f"Script {script.name} is skipped: Windows runs .bat, .cmd, .ps1 and .exe files")
                continue
        elif not os.access(script, os.X_OK):
            log(f"Script {script.name} is skipped: it is not executable (chmod +x)")
            continue
        env = child_env()
        env.update(
            PIMC_EVENT=event,
            PIMC_PROFILE=profile.id,
            PIMC_PROFILE_NAME=profile.name,
            PIMC_VERSION=profile.mc_version,
            PIMC_LOADER=profile.loader,
            PIMC_GAME_DIR=str(paths.game_dir(profile)),
        )
        if exit_code is not None:
            env["PIMC_EXIT_CODE"] = str(exit_code)
        log(f"Running the script {script.name}")
        timeout = START_TIMEOUT if event == "start" else STOP_TIMEOUT
        try:
            # To a file: something the script leaves running would keep a pipe open
            with tempfile.TemporaryFile() as out:
                try:
                    process = subprocess.Popen(
                        _command(script), cwd=str(script.parent), env=env, stdin=subprocess.DEVNULL, stdout=out,
                        stderr=subprocess.STDOUT, start_new_session=not IS_WINDOWS, **NO_WINDOW,
                    )  # fmt: skip
                    try:
                        code = process.wait(timeout)
                    except BaseException:
                        _stop_all(process)
                        raise
                finally:
                    out.seek(0)
                    for line in out.read(20_000).decode("utf-8", "replace").splitlines():
                        log(f"  {line}")
            if code:
                log(f"Script {script.name} ended with code {code}")
        except subprocess.TimeoutExpired:
            log(f"Script {script.name} was stopped: it took longer than {timeout} seconds")
        except OSError as exc:
            log(f"Script {script.name} could not run: {exc}")


def _stop_all(process: "subprocess.Popen[bytes]") -> None:
    """Also what the script started."""
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False, **NO_WINDOW)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.kill()
    process.wait()


# Copies somewhere else


class BackupError(Exception):
    """With a text for the player."""


def is_remote(place: str) -> bool:
    """rclone's way to write a place: name:folder. A Windows drive has one letter."""
    return bool(re.match(r"^[\w.+@ -]{2,}:", place)) and not Path(place).is_absolute()


def _rclone(*args: str, timeout: int = 120) -> str:
    program = shutil.which("rclone")
    if not program:
        raise BackupError("rclone is not installed. Choose a folder, or install rclone first.")
    try:
        done = subprocess.run(
            [program, *args], env=child_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, **NO_WINDOW,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise BackupError("rclone took too long") from None
    if done.returncode:
        lines = done.stderr.strip().splitlines()
        raise BackupError(f"rclone: {lines[-1] if lines else done.returncode}")
    return done.stdout


def check_place(place: str) -> None:
    """Raises BackupError with the reason if nothing can be saved there now."""
    if is_remote(place):
        if place.startswith("-"):
            raise BackupError("That is not a place for backups")
        _rclone("lsf", "--max-depth", "1", place.split(":", 1)[0] + ":")
        return
    folder = Path(place).expanduser()
    if not folder.is_absolute():
        raise BackupError("Use the whole path of the folder, or name:folder for rclone")
    # Never made here: without the drive, that would fill the SD card instead
    if not folder.is_dir():
        raise BackupError(f"{folder} is not there. Is the drive plugged in?")
    if not os.access(folder, os.W_OK):
        raise BackupError(f"{folder} can't be written to")


def changed_worlds(game_dir: Path, since: float) -> List[Path]:
    """The worlds someone played in since then."""
    worlds = []
    for world in sorted((game_dir / "saves").glob("*")):
        level = world / "level.dat"
        if level.is_file() and level.stat().st_mtime >= since - 2:  # some drives only know every second second
            worlds.append(world)
    return worlds


def _old(names: List[str], world_zip: str, keep: int) -> List[str]:
    """The copies of the same world that are too many. The time in the name sorts them."""
    start = re.match(r"(world-.+-)\d{8}-\d{6}\.zip$", world_zip)
    if not start or keep <= 0:
        return []
    same = sorted(n for n in names if re.fullmatch(re.escape(start[1]) + r"\d{8}-\d{6}\.zip", n))
    return same[:-keep]


def copy_world(world: Path, place: str, profile_folder: str, keep: int) -> str:
    """Zips a world into <place>/<profile>/. Returns the name of the zip."""
    check_place(place)
    if not is_remote(place):
        folder = Path(place).expanduser() / profile_folder
        out = backup_world(world, folder)
        for name in _old([p.name for p in folder.glob("world-*.zip")], out.name, keep):
            (folder / name).unlink(missing_ok=True)
        return out.name
    target = f"{place.rstrip('/')}{'' if place.endswith(':') else '/'}{profile_folder}"
    with tempfile.TemporaryDirectory(prefix="pimc-backup-", dir=_room_for_temp()) as temp:
        out = backup_world(world, Path(temp))
        _rclone("copyto", str(out), f"{target}/{out.name}", timeout=COPY_TIMEOUT)
    names = _rclone("lsf", "--files-only", target).splitlines()
    if out.name not in names:
        raise BackupError("rclone did not report a problem, but the copy is not there")
    for name in _old(names, out.name, keep):
        _rclone("deletefile", f"{target}/{name}")
    return out.name


def _room_for_temp() -> Optional[str]:
    """/tmp is memory on many systems, and a world can be bigger than that."""
    return "/var/tmp" if os.access("/var/tmp", os.W_OK) else None


def copy_changed(paths: LauncherPaths, cfg: LauncherConfig, profile: Profile, since: float, log: Log) -> List[str]:
    """Returns the problems, for the player."""
    if not cfg.backup_to:
        return []
    problems = []
    for world in changed_worlds(paths.game_dir(profile), since):
        try:
            name = copy_world(world, cfg.backup_to, paths.instance_path(profile.id).name, cfg.backup_keep)
            log(f"World '{world.name}' is copied to {cfg.backup_to} ({name})")
        except (BackupError, OSError) as exc:
            log(f"World '{world.name}' could not be copied: {exc}")
            problems.append(f"{world.name}: {exc}")
    return problems


# Both, when a game is over


def finish(paths: LauncherPaths, cfg: LauncherConfig, profile: Profile, since: float, log: Log, exit_code: Optional[int] = None) -> List[str]:
    """First the copies, so that a script can unmount the drive."""
    problems = copy_changed(paths, cfg, profile, since, log)
    run_hooks(paths, profile, "stop", log, exit_code)
    return problems


def wanted(paths: LauncherPaths, cfg: LauncherConfig, profile: Profile) -> bool:
    return bool(cfg.backup_to or find_hooks(paths, profile, "stop"))


def start_helper(
    launcher: List[str], pid: int, profile: Profile, since: float, root: Path, exit_code: Optional[int] = None
) -> subprocess.Popen[bytes]:
    """A process of its own: closing the launcher must not end a copy. pid: the game it waits for, 0 if that is over."""
    env: Dict[str, str] = child_env()
    env["PI_MC_DIR"] = str(root)
    return subprocess.Popen(
        [*launcher, "--after-game", f"{pid}:{int(since)}:{'' if exit_code is None else exit_code}:{profile.id}"],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, **NO_WINDOW,
    )  # fmt: skip


def log_file(paths: LauncherPaths, profile: Profile) -> Path:
    return paths.game_dir(profile) / "logs" / "after-game.log"


def look_after(order: str) -> int:
    """`launcher.py --after-game`"""
    pid, since, code, profile_id = order.split(":", 3)
    paths = LauncherPaths()
    while int(pid) and alive(int(pid)):
        time.sleep(1)
    cfg = load_config(paths)
    profile = next((p for p in cfg.profiles if p.id == profile_id), None)
    if profile is None:
        return 1
    log = log_file(paths, profile)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as out:

        def _log(text: str) -> None:
            print(f"[{datetime.datetime.now():%H:%M:%S}] {text}", file=out, flush=True)

        problems = finish(paths, cfg, profile, float(since), _log, int(code) if code else None)
    if problems and sys.platform == "linux" and shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "PiMC Launcher", "World not backed up", problems[0]], env=child_env(), timeout=20, check=False)
    return 1 if problems else 0
