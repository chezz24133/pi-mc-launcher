"""Command construction and subprocess execution for Minecraft."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .. import __version__
from ..social import discord_status
from . import pi_client
from ..core.accounts import OfflineAccount
from ..core.bundle import child_env
from .diagnostics import without_old_advice
from ..core.config import (
    LauncherPaths,
    Profile,
    detect_arch,
    is_x86_64_elf,
    java_major_of,
    pick_best_java,
    pick_best_x86_java,
    resolve_x86_wrapper,
)
from .mojang import PreparedLaunch, rules_allow
from ..core.system import IS_WINDOWS, NO_WINDOW, link
from ..core.windows_power import choose_gpu


BOX64_JVM_FLAGS = (
    "-Dorg.lwjgl.system.allocator=system",
    "-XX:+UnlockDiagnosticVMOptions",
    "-XX:-TieredCompilation",
    "-XX:-UseOnStackReplacement",
    "-XX:UseAVX=0",
    "-XX:UseSSE=2",
    "-XX:-UseSHA",
    "-XX:-UseAESIntrinsics",
    "-XX:-UseCompressedOops",
)


def _expand_args(
    items: List[object],
    variables: Dict[str, str],
    os_name: str,
    arch: str,
    features: Dict[str, bool],
) -> List[str]:
    """Expand Mojang argument entries (strings or rule-guarded objects)."""
    result: List[str] = []
    for item in items:
        if isinstance(item, str):
            val = item
            for k, v in variables.items():
                val = val.replace(f"${{{k}}}", v)
            result.append(val)
        elif isinstance(item, dict):
            if not rules_allow(item.get("rules"), os_name, arch, features=features):  # type: ignore[arg-type]
                continue
            raw_val = item.get("value")
            vals = raw_val if isinstance(raw_val, list) else [raw_val]
            for raw in vals:
                if not isinstance(raw, str):
                    continue
                val = raw
                for k, v in variables.items():
                    val = val.replace(f"${{{k}}}", v)
                result.append(val)
    return result


def _split_shell(text: str, what: str) -> List[str]:
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=False)
        lexer.whitespace_split = True
        lexer.commenters = ""
        if IS_WINDOWS:
            lexer.escape = ""  # so that paths like C:\\Games keep their backslashes
        return list(lexer)
    except ValueError as exc:
        raise ValueError(f"{what} has a problem ({exc}). Check for an unclosed quote.") from exc


def parse_env_vars(text: str) -> Dict[str, str]:
    """Parse 'KEY=value OTHER="two words"' into a dict."""
    result: Dict[str, str] = {}
    for item in _split_shell(text, "Environment variables"):
        key, sep, value = item.partition("=")
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"Environment variable '{item}' must look like NAME=value.")
        result[key] = value
    return result


def supports_quick_play(mc_version: str, arguments: object = None) -> bool:
    """Quick Play (--quickPlay*) arrived in Minecraft 1.20; older versions ignore the flags."""
    if arguments and "quickPlayMultiplayer" in json.dumps(arguments):
        return True
    m = re.match(r"^1\.(\d+)", mc_version.strip())
    return not (m and int(m.group(1)) < 20)


def build_launch_command(
    paths: LauncherPaths,
    profile: Profile,
    account: OfflineAccount,
    prepared: PreparedLaunch,
    quick_play_server: str = "",
    quick_play_world: str = "",
    extra_jvm: Sequence[str] = (),
    hide_game: bool = False,
    x11: bool = False,
) -> Tuple[List[str], Dict[str, str]]:
    """Construct (argv, env) for launching Minecraft with this profile. `hide_game`: Discord shows the launcher's status, not another one.
    `x11`: the game's window has to be one of X11, also on Wayland."""
    os_name, arch, _ = detect_arch()
    wrapper_kind: Optional[str] = None
    wrapper_bin: Optional[str] = None
    use_x86 = (profile.x86_wrapper or "off").strip().lower() != "off"

    if use_x86:
        wrapper_kind, wrapper_bin = resolve_x86_wrapper(profile.x86_wrapper)
        if not wrapper_bin:
            raise FileNotFoundError(
                f"x86_64 wrapper '{profile.x86_wrapper}' requested, but neither Box64 nor FEX-Emu was found in PATH. "
                "Install Box64 (`sudo apt install box64`) or FEX-Emu, or switch the wrapper back to Off."
            )
        arch = "x86_64"
        custom_java = profile.java_path.strip()
        if custom_java and is_x86_64_elf(Path(custom_java)):
            java_bin: Optional[str] = custom_java
        else:
            java_bin = pick_best_x86_java(
                prepared.java_major_required,
                extra_roots=[paths.root / "x86_jdk"],
            )
        if not java_bin:
            raise FileNotFoundError(
                f"No x86_64 Java runtime found for {wrapper_kind.upper()}. "
                f"Extract an x86_64 Linux OpenJDK {prepared.java_major_required} tarball into "
                f"'{paths.root / 'x86_jdk'}' or select an x86_64 java binary in Java Runtime."
            )
    else:
        java_bin = profile.java_path.strip()
        if java_bin and not shutil.which(java_bin):
            raise FileNotFoundError(
                f"The Java selected for this profile no longer exists: {java_bin}. Choose another Java Runtime."
            )
        if not java_bin:
            java_bin = pick_best_java(prepared.java_major_required)
            found = java_major_of(java_bin) if java_bin else None
            if found is not None and found < prepared.java_major_required:
                raise FileNotFoundError(
                    f"This version needs Java {prepared.java_major_required}, but the newest installed is Java {found}. "
                    "Use Install Java in the profile settings to get it."
                )
        if not java_bin:
            raise FileNotFoundError(
                f"No Java runtime found. This version needs Java {prepared.java_major_required}. "
                "Use Install Java in the profile settings to get it."
            )

    game_dir = paths.game_dir(profile)
    classpath_str = os.pathsep.join(str(p) for p in prepared.classpath)
    natives_str = str(prepared.natives_dir)

    quick_play_ok = supports_quick_play(profile.mc_version, prepared.resolved_json.get("arguments"))
    server_addr = quick_play_server.strip()
    qp_addr = server_addr if quick_play_ok else ""
    qp_world = quick_play_world if quick_play_ok and not server_addr else ""
    has_custom_res = profile.width > 0 and profile.height > 0
    features: Dict[str, bool] = {
        "has_custom_resolution": has_custom_res,
        "is_demo_user": False,
        "has_quick_plays_support": False,
        "is_quick_play_singleplayer": bool(qp_world),
        "is_quick_play_multiplayer": bool(qp_addr),
        "is_quick_play_realms": False,
    }

    variables: Dict[str, str] = {
        "auth_player_name": account.username,
        "version_name": prepared.version_id,
        "game_directory": str(game_dir),
        "assets_root": str(paths.assets_dir),
        "assets_index_name": prepared.asset_index_id,
        "auth_uuid": account.uuid_str,
        "auth_access_token": account.access_token,
        "clientid": "0",
        "auth_xuid": "0",
        "user_type": account.user_type,
        "version_type": str(prepared.resolved_json.get("type", "release")),
        "natives_directory": natives_str,
        "launcher_name": "pi-mc-launcher",
        "launcher_version": __version__,
        "classpath": classpath_str,
        "classpath_separator": os.pathsep,
        "library_directory": str(paths.libraries_dir),
        "resolution_width": str(profile.width),
        "resolution_height": str(profile.height),
        "user_properties": "{}",
        "quickPlayMultiplayer": qp_addr,
        "quickPlaySingleplayer": qp_world,
        "auth_session": f"token:{account.access_token}:{account.uuid_str.replace('-', '')}",
        "game_assets": str(prepared.legacy_assets_dir or paths.assets_dir),
    }

    resolved = prepared.resolved_json
    arguments = resolved.get("arguments")

    jvm_args: List[str] = [
        # GC flags come and go between Java versions; an unknown one shouldn't stop the game
        "-XX:+IgnoreUnrecognizedVMOptions",
        f"-Xms{min(512, profile.ram_mb)}M",
        f"-Xmx{profile.ram_mb}M",
        f"-Dorg.lwjgl.librarypath={natives_str}",
    ]
    if wrapper_kind == "box64":
        # Prevent HotSpot C1->C2 make_not_entrant code-patching (+0x20 SIGSEGV), AVX/SSE4.2/SHA
        # intrinsics, and LWJGL's bundled libjemalloc.so crash under Box64 DynaRec on ARM64 Linux.
        for flag in BOX64_JVM_FLAGS:
            if flag not in jvm_args:
                jvm_args.append(flag)
    elif wrapper_kind == "fex":
        if "-Dorg.lwjgl.system.allocator=system" not in jvm_args:
            jvm_args.append("-Dorg.lwjgl.system.allocator=system")
    if profile.jvm_args.strip():
        for flag in _split_shell(without_old_advice(profile.jvm_args), "Extra JVM Flags"):
            if flag not in jvm_args:
                jvm_args.append(flag)
        # A profile once used with Box64 may still have all of its workarounds. They only slow a native Java down.
        # The one that unlocks other flags costs nothing, and the player's own flags may need it
        if not wrapper_kind and all(flag in jvm_args for flag in BOX64_JVM_FLAGS):
            drop = set(BOX64_JVM_FLAGS) - {"-XX:+UnlockDiagnosticVMOptions"}
            jvm_args = [flag for flag in jvm_args if flag not in drop]

    if isinstance(arguments, dict):
        jvm_args.extend(_expand_args(arguments.get("jvm", []), variables, os_name, arch, features))
        game_args = _expand_args(arguments.get("game", []), variables, os_name, arch, features)
        if qp_addr and "--quickPlayMultiplayer" not in game_args:
            game_args.extend(["--quickPlayMultiplayer", qp_addr])
        if qp_world and "--quickPlaySingleplayer" not in game_args:
            game_args.extend(["--quickPlaySingleplayer", qp_world])
    else:
        jvm_args.extend([f"-Djava.library.path={natives_str}", "-cp", classpath_str])
        raw_legacy = str(resolved.get("minecraftArguments", "")).split()
        game_args = _expand_args(list(raw_legacy), variables, os_name, arch, features)
        if has_custom_res:
            game_args.extend(["--width", str(profile.width), "--height", str(profile.height)])

    if server_addr and not quick_play_ok:
        from .servers import resolve_server_address

        s_host, s_port = resolve_server_address(server_addr)
        game_args.extend(["--server", s_host, "--port", str(s_port)])
    if profile.fullscreen and "--fullscreen" not in game_args:
        game_args.append("--fullscreen")

    pi_client.add_to_command(paths, profile, jvm_args)
    if x11:
        jvm_args.append("-Dpiclient.overlay=true")  # Fullscreen.java
    jvm_args.extend(extra_jvm)
    pi_client.join_flags(jvm_args)
    if "-cp" not in jvm_args and "-classpath" not in jvm_args:
        jvm_args.extend(["-cp", classpath_str])

    # Ensure BootstrapLauncher ignoreList also ignores the vanilla client jar filename (e.g. 1.21.1.jar)
    client_jar_name = prepared.client_jar.name
    for idx, arg in enumerate(jvm_args):
        if arg.startswith("-DignoreList="):
            items = [s for s in arg[len("-DignoreList=") :].split(",") if s]
            if client_jar_name and client_jar_name not in items:
                items.append(client_jar_name)
                jvm_args[idx] = "-DignoreList=" + ",".join(items)

    main_class = str(resolved.get("mainClass") or "net.minecraft.client.main.Main")
    if hide_game:
        main_class = discord_status.hide_game(jvm_args, main_class)
    argv = [java_bin, *jvm_args, main_class, *game_args]
    if wrapper_bin:
        argv = [wrapper_bin, *argv]
    prefix = _split_shell(profile.wrapper_command, "Wrapper command")
    if prefix:
        if not shutil.which(prefix[0]):
            raise FileNotFoundError(f"Wrapper command '{prefix[0]}' was not found. Install it or clear the field.")
        argv = [*prefix, *argv]

    if IS_WINDOWS:
        try:
            choose_gpu(java_bin, profile.fast_gpu)
        except OSError:
            pass  # the game runs without it
    env = child_env()
    if x11:
        discord_status.show_window_to_x11(env)
    if profile.mesa_gl_override and not IS_WINDOWS:
        env.setdefault("MESA_GL_VERSION_OVERRIDE", "4.5")
        env.setdefault("MESA_GLSL_VERSION_OVERRIDE", "450")
    if wrapper_kind == "box64":
        # JIT-in-JIT stability settings for HotSpot C1/C2 running inside Box64 DynaRec
        env.setdefault("BOX64_JVM", "1")
        env.setdefault("BOX64_DYNAREC", "1")
        env.setdefault("BOX64_DYNAREC_BIGBLOCK", "0")
        env.setdefault("BOX64_DYNAREC_STRONGMEM", "2")
        env.setdefault("BOX64_DYNAREC_SAFEFLAGS", "2")
        env.setdefault("BOX64_DYNAREC_CALLRET", "0")
        env.setdefault("BOX64_DYNAREC_DIRTY", "0")
        env.setdefault("BOX64_SSE42", "0")
        env.setdefault("BOX64_AVX", "0")
        env.setdefault("BOX64_NOBANNER", "1")

    env.update(parse_env_vars(profile.env_vars))
    return argv, env


def _link_legacy_resources(prepared: PreparedLaunch, game_dir: Path) -> None:
    """Minecraft 1.5.2 and older read sounds from <game_dir>/resources."""
    target = game_dir / "resources"
    if prepared.map_assets_to_resources and prepared.legacy_assets_dir and not target.exists():
        if target.is_symlink():
            target.unlink()
        try:
            link(target, prepared.legacy_assets_dir)
        except PermissionError:  # Windows without Developer Mode
            shutil.copytree(prepared.legacy_assets_dir, target)


def start_game(
    paths: LauncherPaths,
    profile: Profile,
    account: OfflineAccount,
    prepared: PreparedLaunch,
    quick_play_server: str = "",
    quick_play_world: str = "",
    extra_jvm: Sequence[str] = (),
    hide_game: bool = False,
    x11: bool = False,
) -> subprocess.Popen[str]:
    """Start Minecraft with its output on a pipe, for the caller to read."""
    argv, env = build_launch_command(
        paths, profile, account, prepared, quick_play_server=quick_play_server, quick_play_world=quick_play_world, extra_jvm=extra_jvm, hide_game=hide_game, x11=x11
    )
    game_dir = paths.game_dir(profile)
    _link_legacy_resources(prepared, game_dir)
    return subprocess.Popen(
        argv,
        cwd=str(game_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",  # mods print arbitrary bytes; a decode error would lose track of the game
        bufsize=1,
        **NO_WINDOW,
    )


def launch_minecraft(
    paths: LauncherPaths,
    profile: Profile,
    account: OfflineAccount,
    prepared: PreparedLaunch,
    on_output: Optional[Callable[[str], None]] = None,
    detach: bool = False,
    quick_play_server: str = "",
    quick_play_world: str = "",
    extra_jvm: Sequence[str] = (),
    hide_game: bool = False,
    x11: bool = False,
) -> subprocess.Popen[str]:
    """Spawn the Minecraft JVM process and optionally stream output lines."""
    if not detach:
        proc = start_game(paths, profile, account, prepared, quick_play_server, quick_play_world, extra_jvm, hide_game, x11)
        if on_output and proc.stdout is not None:
            for line in proc.stdout:
                on_output(line.rstrip("\n"))
        return proc

    argv, env = build_launch_command(
        paths, profile, account, prepared, quick_play_server=quick_play_server, quick_play_world=quick_play_world, extra_jvm=extra_jvm, hide_game=hide_game, x11=x11
    )
    game_dir = paths.game_dir(profile)
    _link_legacy_resources(prepared, game_dir)
    logs_dir = game_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    with (logs_dir / "launcher-launch.log").open("w", encoding="utf-8") as log_file:
        return subprocess.Popen(
            argv,
            cwd=str(game_dir),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            close_fds=True,
            **NO_WINDOW,
        )
