"""Check GitHub Releases for a newer launcher and install it."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import USER_AGENT, __version__
from .bundle import child_env, launch_command
from .config import detect_arch
from ..game.mojang import fetch_json
from .system import IS_WINDOWS

REPO = "chezz24133/pi-mc-launcher"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
DEB_LAUNCHER = Path("/usr/share/pimc-launcher/launcher.py")

ProgressCallback = Callable[[int, int, str], None]


class UpdateCancelled(RuntimeError):
    """The password window was closed."""


@dataclass(frozen=True)
class Update:
    version: str
    notes: str
    page_url: str
    file_name: str = ""  # empty when this copy can't be updated automatically
    file_url: str = ""
    size: int = 0
    sha256: str = ""


def version_key(text: str) -> Optional[Tuple[Tuple[int, ...], int]]:
    """'v1.2.0-15' -> ((1, 2), 15), so 1.2.0 < 1.2.0-15 < 1.3.0. None if it isn't a version."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)(?:-(\d+))?", text.strip())
    if not m:
        return None
    parts = [int(n) for n in m.group(1).split(".")]
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts), int(m.group(2) or 0)


def is_newer(candidate: str, current: str = __version__) -> bool:
    new, old = version_key(candidate), version_key(current)
    return new is not None and old is not None and new > old


def install_kind(launcher_py: Path) -> str:
    """How this copy was installed: "appimage", "deb", "windows" (with the installer), "portable" (the .zip) or "source"."""
    program = Path(launch_command(launcher_py)[0])
    if IS_WINDOWS and program.name == "PiMC-Launcher.exe":
        return "windows" if (program.parents[1] / "unins000.exe").is_file() else "portable"
    if program != Path("python3"):
        return "appimage"
    return "deb" if launcher_py == DEB_LAUNCHER else "source"


def _pick_asset(assets: List[Dict[str, Any]], kind: str) -> Optional[Dict[str, Any]]:
    machine = "x86_64" if detect_arch()[1] == "x86_64" else "aarch64"
    suffix = {
        "appimage": f"-{machine}.AppImage",
        "deb": "_all.deb",
        "windows": "-windows-x86_64-setup.exe",
    }.get(kind)
    return next((a for a in assets if suffix and str(a.get("name", "")).endswith(suffix)), None)


def check_for_update(kind: str, current: str = __version__) -> Optional[Update]:
    """Return the newest release if it is newer than this version, else None."""
    data = fetch_json(LATEST_API, timeout=15)
    version = str(data.get("tag_name") or "").removeprefix("v")
    if not is_newer(version, current):
        return None
    notes, page = str(data.get("body") or ""), str(data.get("html_url") or RELEASES_URL)
    asset = _pick_asset(data.get("assets") or [], kind)
    digest = str((asset or {}).get("digest") or "")
    if asset is None or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        return Update(version, notes, page)
    return Update(
        version,
        notes,
        page,
        file_name=Path(str(asset["name"])).name,
        file_url=str(asset["browser_download_url"]),
        size=int(asset.get("size") or 0),
        sha256=digest.removeprefix("sha256:"),
    )


def _download(update: Update, dest: Path, on_progress: Optional[ProgressCallback]) -> None:
    """Download to dest, which only exists afterwards if its checksum is right."""
    part = dest.with_name(dest.name + ".part")
    digest, done = hashlib.sha256(), 0
    try:
        req = urllib.request.Request(update.file_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp, part.open("wb") as out:
            while chunk := resp.read(262144):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, max(update.size, done), f"Downloading PiMC Launcher {update.version}…")
        if digest.hexdigest() != update.sha256:
            raise OSError("The downloaded update is damaged, so it was not installed. Please try again.")
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)


def install_update(
    update: Update, kind: str, cache_dir: Path, on_progress: Optional[ProgressCallback] = None
) -> None:
    """Download and install an update. The running copy keeps working until it is restarted."""
    if not update.file_url:
        raise ValueError("This copy can't update itself. Get the new version from the Releases page.")
    if kind == "appimage":
        _install_appimage(update, Path(os.environ["APPIMAGE"]), on_progress)
    elif kind == "deb":
        _install_deb(update, cache_dir, on_progress)
    elif kind == "windows":
        # Windows can't change a program that is open, so restart_command() runs the installer
        cache_dir.mkdir(parents=True, exist_ok=True)
        for old in cache_dir.glob("*-setup.exe"):
            old.unlink(missing_ok=True)
        _download(update, cache_dir / update.file_name, on_progress)
    else:
        raise ValueError(f"Can't update a '{kind}' install.")


def restart_command(update: Update, kind: str, cache_dir: Path, launcher_py: Path) -> List[str]:
    """The command that opens the new version once this one has closed."""
    if kind == "windows":
        return [str(cache_dir / update.file_name), "/SILENT", "/update=yes"]
    return launch_command(launcher_py)


def _install_appimage(update: Update, current: Path, on_progress: Optional[ProgressCallback]) -> None:
    current = current.resolve()
    if not os.access(current.parent, os.W_OK):
        raise PermissionError(f"Can't update: no permission to change files in {current.parent}.")
    new = current.with_name(f".{current.name}.new")
    try:
        _download(update, new, on_progress)
        new.chmod(0o755)
        # Make sure it starts here before giving up the version that works
        proc = subprocess.run([str(new), "--version"], capture_output=True, text=True, timeout=60, env=child_env())
        if proc.returncode != 0 or update.version not in proc.stdout:
            raise OSError("The new version doesn't start on this system, so the current one was kept.")
        new.replace(current)
    finally:
        new.unlink(missing_ok=True)


def _install_deb(update: Update, cache_dir: Path, on_progress: Optional[ProgressCallback]) -> None:
    if not shutil.which("pkexec") or not shutil.which("apt-get"):
        raise FileNotFoundError("Installing needs pkexec and apt. Get the .deb from the Releases page instead.")
    cache_dir.mkdir(parents=True, exist_ok=True)
    deb = (cache_dir / update.file_name).resolve()
    try:
        _download(update, deb, on_progress)
        if on_progress:
            on_progress(1, 1, "Installing the update. Enter your password if asked…")
        proc = subprocess.run(
            ["pkexec", "apt-get", "-y", "-o", "DPkg::Lock::Timeout=60", "install", str(deb)],
            capture_output=True,
            text=True,
            errors="replace",
            env=child_env(),
        )
    finally:
        deb.unlink(missing_ok=True)
    if proc.returncode in (126, 127):
        raise UpdateCancelled("Update cancelled.")
    if proc.returncode != 0:
        errors = [line for line in (proc.stderr or proc.stdout).splitlines() if line.startswith("E:")]
        raise RuntimeError(f"The update could not be installed. {' '.join(errors[:2])}".strip())
