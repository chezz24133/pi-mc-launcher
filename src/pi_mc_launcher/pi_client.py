"""Pi Client: our own Fabric mod, added to the game at startup without touching the mods folder."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import List

from .config import LauncherPaths, Profile

BUILT_JAR = Path(__file__).with_name("pi-client.jar")
MENU_HELP = "HUD, zoom and performance switches. Open it with Right Shift or from the pause menu."
_ADD_MODS = "-Dfabric.addMods="


def unavailable_reason(loader: str, mc_version: str) -> str:
    """Why Pi Client can't be used with this loader and Minecraft version, or '' if it can."""
    if loader != "fabric" or not re.fullmatch(r"26\.[34](\.\d+)?", mc_version):
        return "Needs Fabric and Minecraft 26.3 or 26.4."
    if not BUILT_JAR.is_file():
        return "Not included in this copy. Run packaging/build_client.py to build it."
    return ""


def add_to_command(paths: LauncherPaths, profile: Profile, jvm_args: List[str]) -> None:
    """Make Fabric load Pi Client if the profile has it switched on and can use it."""
    if not profile.pi_client or unavailable_reason(profile.loader, profile.mc_version):
        return
    jar = _install(paths)
    for idx, arg in enumerate(jvm_args):
        if arg.startswith(_ADD_MODS):  # the player already adds mods this way
            jvm_args[idx] = f"{arg}{os.pathsep}{jar}"
            return
    jvm_args.append(f"{_ADD_MODS}{jar}")


def _install(paths: LauncherPaths) -> Path:
    """Copy the jar to the data folder: the AppImage's own files vanish when the launcher closes, the game stays."""
    dest = paths.root / "pi-client" / "pi-client.jar"
    data = BUILT_JAR.read_bytes()
    if not dest.is_file() or dest.read_bytes() != data:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=dest.parent)
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        os.replace(temp, dest)  # a game that is still running keeps the old file
    return dest
