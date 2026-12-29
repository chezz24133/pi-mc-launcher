"""yt-dlp finds the video in a page like YouTube. The launcher fetches the official program when it is first needed.

YouTube changes often, so a copy that is a few days old is replaced. A yt-dlp that the player installed is only the fallback.
"""

from __future__ import annotations

import hashlib
import http.client
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Callable, List

from . import USER_AGENT
from .bundle import child_env
from .config import default_data_dir
from .system import IS_WINDOWS, NO_WINDOW

SOURCE = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/"
PROGRAM = "yt-dlp.exe" if IS_WINDOWS else "yt-dlp"  # the second one runs with any Python, also ours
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
        os.replace(part, to)
    finally:
        part.unlink(missing_ok=True)


def _python() -> List[str]:
    """How this program was started, without its own part. In the AppImage, Python only runs through the loader next to it."""
    if os.environ.get("PIMC_BUNDLE"):
        parts = Path("/proc/self/cmdline").read_bytes().decode(errors="surrogateescape").split("\0")
        for i, part in enumerate(parts):
            if part.endswith("launcher.py"):
                return parts[:i]
    return [sys.executable]


def command(note: Callable[[str], None]) -> List[str]:
    mine = default_data_dir() / "tools" / PROGRAM
    try:
        old = time.time() - mine.stat().st_mtime > KEEP
    except OSError:
        old = True
    if old:
        if not mine.is_file():
            note("Getting yt-dlp, which finds videos in web pages…")
        try:
            fetch(mine)
        except (OSError, http.client.HTTPException):
            pass  # an old one is better than none
    if mine.is_file():
        return [str(mine)] if IS_WINDOWS else [*_python(), str(mine)]
    program = shutil.which("yt-dlp")
    if program is None:
        raise NoVideo("That is a web page. The program that finds the video in it (yt-dlp) could not be downloaded")
    return [program]


def find(address: str, note: Callable[[str], None]) -> List[str]:
    """One address with everything, or one for the pictures and one for the sound."""
    program = command(note)
    note("Looking for the video…")
    runtimes = [part for name in ("deno", "node", "bun", "quickjs") if shutil.which(name) for part in ("--js-runtimes", name)]
    options = ["--ignore-config", "--no-playlist", "--no-warnings", "--no-cache-dir", *runtimes, "-f", WANTED, "-g", "--", address]
    # Run by our own Python it needs our own settings; an installed one must not see them
    env = os.environ.copy() if len(program) > 1 else child_env()
    try:
        done = subprocess.run([*program, *options], capture_output=True, text=True, errors="replace", timeout=90, env=env,
                              stdin=subprocess.DEVNULL, **NO_WINDOW)  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        raise NoVideo("Looking for the video took too long. Try again") from None
    lines = [line for line in done.stdout.splitlines() if line.startswith("http")]
    if not lines:
        reason = next((line for line in reversed(done.stderr.splitlines()) if line.startswith("ERROR")), "")
        reason = re.sub(r"^ERROR:\s*(\[[^]]*\]\s*)?", "", reason).split("; please report")[0]
        raise NoVideo(f"No video found in that page. {reason}".strip()[:200])
    return lines[:2]
