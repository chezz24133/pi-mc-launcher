"""yt-dlp finds the video in a page like YouTube. The launcher fetches the official program when it is first needed.

YouTube changes often, so a copy that is a few days old is replaced. A yt-dlp that the player installed is only the fallback.

It is the version for any Python, run by our own. The yt-dlp.exe for Windows unpacks itself into the temporary folder each time,
which fails when the disk is full, and leaves everything there when it is stopped.
"""

from __future__ import annotations

import errno
import hashlib
import http.client
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List

from .. import USER_AGENT
from ..core.bundle import child_env
from ..core.config import default_data_dir
from ..core.system import IS_WINDOWS, NO_WINDOW, replace_file

SOURCE = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/"
PROGRAM = "yt-dlp"
KEEP = 4 * 24 * 3600  # seconds
MOST = 80 << 20
# Pictures and sound in one file where possible, and what computers without a video chip can still unpack
WANTED = "/".join(
    (
        "best[height<=480][vcodec^=avc1][acodec!=none]",
        "bestvideo[height<=360][ext=webm][vcodec^=vp]+bestaudio[ext=webm]",  # GStreamer can't jump in the MP4 ones
        "bestvideo[height<=360][vcodec^=avc1]+bestaudio[acodec^=mp4a]",
        "best[height<=480][acodec!=none][vcodec!=none]",
        "best[acodec!=none][vcodec!=none]",
        "best",
        "bestaudio",
    )
)


class NoVideo(Exception):
    """Shown to the player."""


def _load(name: str, most: int) -> bytes:
    request = urllib.request.Request(SOURCE + name, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as answer:
        data = answer.read(most + 1)
    if len(data) > most:
        raise OSError(f"{name} is too big")
    return data


def fetch(to: Path) -> None:
    """The newest one, only if it is what its makers published."""
    sums = _load("SHA2-256SUMS", 1 << 20).decode()
    wanted = re.search(rf"^([0-9a-f]{{64}})\s+\*?{re.escape(PROGRAM)}\s*$", sums, re.M)
    data = _load(PROGRAM, MOST)
    if not wanted or hashlib.sha256(data).hexdigest() != wanted[1]:
        raise OSError("yt-dlp arrived damaged")
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(f"{to.name}.{os.getpid()}.part")
    try:
        part.write_bytes(data)
        part.chmod(0o755)
        replace_file(part, to)
    finally:
        part.unlink(missing_ok=True)


def _python() -> List[str]:
    """How this program was started, without its own part. In the AppImage, Python only runs through the loader next to it."""
    if IS_WINDOWS:
        # PiMC-Launcher.exe always runs launcher.py
        return [sys.executable, "--yt-dlp"] if os.environ.get("PIMC_BUNDLE") else [sys.executable]
    if os.environ.get("PIMC_BUNDLE"):
        parts = Path("/proc/self/cmdline").read_bytes().decode(errors="surrogateescape").split("\0")
        for i, part in enumerate(parts):
            if part.endswith("launcher.py"):
                return parts[:i]
    return [sys.executable]


def _tool() -> Path:
    return default_data_dir() / "tools" / PROGRAM


def run(options: List[str]) -> int:
    """`PiMC-Launcher.exe --yt-dlp`"""
    sys.argv = [str(_tool()), *options]
    runpy.run_path(sys.argv[0], run_name="__main__")  # ends with SystemExit
    return 0


def command(note: Callable[[str], None]) -> List[str]:
    mine, full = _tool(), False
    try:
        old = time.time() - mine.stat().st_mtime > KEEP
    except OSError:
        old = True
    if old:
        if not mine.is_file():
            note("Getting yt-dlp, which finds videos in web pages…")
        try:
            fetch(mine)
        except (OSError, http.client.HTTPException) as exc:  # an old one is better than none
            full = getattr(exc, "errno", 0) in (errno.ENOSPC, getattr(errno, "EDQUOT", 0) or errno.ENOSPC)
    if mine.is_file():
        _forget_exe(mine.with_name("yt-dlp.exe"))
        python = _python()
        return python if python[-1] == "--yt-dlp" else [*python, str(mine)]
    program = shutil.which("yt-dlp")
    if program is None and full:
        raise NoVideo(f"There is no space left on the disk with {mine.parent}. Free some, then try again")
    if program is None:
        raise NoVideo("That is a web page. The program that finds the video in it (yt-dlp) could not be downloaded")
    return [program]


def _forget_exe(old: Path) -> None:
    """Launchers before 1.19 used it on Windows, and each time it was stopped, 30 MB stayed in the temporary folder."""
    if not IS_WINDOWS or not old.exists():
        return
    try:
        old.unlink()
    except OSError:
        return  # it still runs
    for folder in Path(tempfile.gettempdir()).glob("_MEI*"):
        if (folder / "yt_dlp_ejs").is_dir() or any(folder.glob("yt_dlp*")):  # other programs have such folders too
            trash = folder.with_name(folder.name + "-old")
            try:
                folder.rename(trash)  # Windows says no while something in it is in use
            except OSError:
                continue
            shutil.rmtree(trash, ignore_errors=True)


def _passable(env: Dict[str, str]) -> Dict[str, str]:
    """yt-dlp follows every folder of PATH and gives up at the first one that Windows won't let it follow, like a link that
    another program made ("untrusted mount point"). So those are left out for it."""

    def passable(folder: str) -> bool:
        try:
            os.path.realpath(folder)
            return True
        except OSError:
            return False

    names = [name for name in env if name.upper() == "PATH"]
    return {**env, **{name: os.pathsep.join(f for f in env[name].split(os.pathsep) if f and passable(f)) for name in names}}


SEARCH = "ytsearch1:"


def search(text: str, note: Callable[[str], None]) -> str:
    """The page of the best match on YouTube. text: with SEARCH in front."""
    words = " ".join(re.sub(r"[\x00-\x1f]", " ", text[len(SEARCH) :]).split())
    if not words:
        raise NoVideo("That song has no name")
    note("Looking for the song…")
    return _run(["--flat-playlist", "--print", "url"], SEARCH + words, note, "YouTube doesn't know that song")[0]


def find(address: str, note: Callable[[str], None]) -> List[str]:
    """One address with everything, or one for the pictures and one for the sound."""
    note("Looking for the video…")
    return _run(["-f", WANTED, "-g"], address, note)[:2]


def _run(wanted: List[str], address: str, note: Callable[[str], None], nothing: str = "No video found in that page") -> List[str]:
    """The addresses it prints."""
    program = command(note)
    runtimes = [part for name in ("deno", "node", "bun", "quickjs") if shutil.which(name) for part in ("--js-runtimes", name)]
    options = ["--ignore-config", "--no-playlist", "--no-warnings", "--no-cache-dir", *runtimes, *wanted, "--", address]
    # Run by our own Python it needs our own settings; an installed one must not see them
    env = _passable(os.environ.copy() if len(program) > 1 else child_env())
    try:
        done = subprocess.run([*program, *options], capture_output=True, text=True, errors="replace", timeout=90, env=env,
                              stdin=subprocess.DEVNULL, **NO_WINDOW)  # fmt: skip
    except subprocess.TimeoutExpired:
        raise NoVideo("Looking for the video took too long. Try again") from None
    except OSError as exc:
        raise NoVideo(f"yt-dlp could not start: {exc}"[:200]) from None
    lines = [line for line in done.stdout.splitlines() if line.startswith("http")]
    if not lines:
        reason = next((line for line in reversed(done.stderr.splitlines()) if line.startswith("ERROR")), "")
        reason = re.sub(r"^ERROR:\s*(\[[^]]*\]\s*)?", "", reason).split("; please report")[0]
        raise NoVideo(f"Can't play that page: {reason}"[:200] if reason else nothing)
    return lines
