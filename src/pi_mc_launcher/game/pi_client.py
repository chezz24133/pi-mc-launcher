"""Pi Client: our own Fabric mod, added to the game at startup without touching the mods folder."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import List

from ..core.bundle import launch_command
from ..core.config import LauncherPaths, Profile
from .loading_art import choice_file
from ..multimedia.media import LAUNCHER, player_flags
from ..core.system import replace_file

JAR_FOLDER = Path(__file__).resolve().parents[1]
# Minecraft versions, and the jar made for them by packaging/build_client.py
JARS = {r"26\.[34](\.\d+)?": "pi-client-mc26.jar", r"1\.21\.11": "pi-client-mc1.21.11.jar"}
MENU_HELP = "HUD, friends, emotes, saved places, themes, zoom, performance switches and FPS tuning. Open it with Right Shift or from the pause menu."
_ADD_MODS = "-Dfabric.addMods="


def _jar_name(mc_version: str) -> str:
    return next((jar for versions, jar in JARS.items() if re.fullmatch(versions, mc_version)), "")


def unavailable_reason(loader: str, mc_version: str) -> str:
    """Why Pi Client can't be used with this loader and Minecraft version, or '' if it can."""
    name = _jar_name(mc_version)
    if loader != "fabric" or not name:
        return "Needs Fabric and Minecraft 1.21.11, 26.3 or 26.4."
    if not (JAR_FOLDER / name).is_file():
        return "Not included in this copy. Run packaging/build_client.py to build it."
    return ""


def add_to_command(paths: LauncherPaths, profile: Profile, jvm_args: List[str]) -> None:
    """Make Fabric load Pi Client if the profile has it switched on and can use it."""
    if not profile.pi_client or unavailable_reason(profile.loader, profile.mc_version):
        return
    jar = _install(paths, _jar_name(profile.mc_version))
    jvm_args += player_flags(launch_command(LAUNCHER))
    jvm_args.append(f"-Dpiclient.loading={choice_file(paths.root)}")
    for idx, arg in enumerate(jvm_args):
        if arg.startswith(_ADD_MODS):  # the player already adds mods this way
            jvm_args[idx] = f"{arg}{os.pathsep}{jar}"
            return
    jvm_args.append(f"{_ADD_MODS}{jar}")


def join_flags(jvm_args: List[str]) -> None:
    """Java only keeps the last one of several flags with the same name, so make it one with all mods."""
    flags = [arg for arg in jvm_args if arg.startswith(_ADD_MODS)]
    if len(flags) > 1:
        jvm_args[:] = [arg for arg in jvm_args if arg not in flags]
        jvm_args.append(_ADD_MODS + os.pathsep.join(arg[len(_ADD_MODS) :] for arg in flags))


def _install(paths: LauncherPaths, name: str) -> Path:
    """Copy the jar to the data folder: the AppImage's own files vanish when the launcher closes, the game stays."""
    dest = paths.root / "pi-client" / name
    data = (JAR_FOLDER / name).read_bytes()
    if not dest.is_file() or dest.read_bytes() != data:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=dest.parent)
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        replace_file(Path(temp), dest)  # a game that is still running keeps the old file
    (dest.parent / "pi-client.jar").unlink(missing_ok=True)  # the copy from launcher 1.4
    return dest
