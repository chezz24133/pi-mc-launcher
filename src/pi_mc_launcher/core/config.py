"""Configuration, hardware detection, and profile persistence."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import struct
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .bundle import child_env
from .system import IS_WINDOWS, JAVA_EXE, NO_WINDOW, java_roots, replace_file, windows_ram_mb

X86_WRAPPERS = ("off", "auto", "box64", "fex")
DEFAULT_JVM_ARGS = "-XX:+UseG1GC -XX:+UnlockExperimentalVMOptions -XX:G1NewSizePercent=20"

_SAVE_LOCK = threading.Lock()


def write_text_atomic(path: Path, text: str, mode: Optional[int] = None) -> None:
    """Write text so readers only ever see the old or the new file, never a partial one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode if mode is not None else 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        replace_file(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def default_data_dir() -> Path:
    """Return the root launcher data directory."""
    override = os.environ.get("PI_MC_DIR")
    if override:
        return Path(override).expanduser()
    if IS_WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "pi-mc-launcher"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return base / "pi-mc-launcher"


def detect_arch() -> Tuple[str, str, Optional[str]]:
    """Return (os_name, normalized_arch, lwjgl_native_classifier)."""
    if IS_WINDOWS:  # the Windows version is made for x86_64, which Windows on ARM can run too
        return "windows", "x86_64", None
    sys_name = platform.system().lower()
    machine = platform.machine().lower()
    if sys_name == "darwin":
        os_name = "osx"
    else:
        os_name = "linux"

    if machine in ("aarch64", "arm64"):
        return os_name, "arm64", "natives-linux-arm64" if os_name == "linux" else None
    if machine.startswith(("armv7", "armv8l", "armhf", "arm")):
        return os_name, "arm32", "natives-linux-arm32" if os_name == "linux" else None
    if machine in ("x86_64", "amd64"):
        return os_name, "x86_64", "natives-linux" if os_name == "linux" else None
    if machine in ("i386", "i686", "x86"):
        return os_name, "x86", "natives-linux" if os_name == "linux" else None
    return os_name, machine, None


def is_raspberry_pi() -> bool:
    """Best-effort check for Raspberry Pi hardware."""
    model_path = Path("/proc/device-tree/model")
    if model_path.exists():
        try:
            text = model_path.read_text(errors="ignore").lower()
            return "raspberry pi" in text
        except OSError:
            pass
    return False


def detect_total_ram_mb() -> int:
    """Read system RAM in MiB (fallback 4096)."""
    if IS_WINDOWS:
        return windows_ram_mb() or 4096
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            for line in meminfo.read_text(errors="ignore").splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return max(512, kb // 1024)
        except (OSError, ValueError, IndexError):
            pass
    return 4096


def recommended_ram_mb(total_mb: Optional[int] = None) -> int:
    """Pick a safe Minecraft -Xmx allocation for this much memory."""
    total = total_mb if total_mb is not None else detect_total_ram_mb()
    if total <= 1200:
        return 768
    if total <= 2200:
        return 1024
    if total <= 4300:
        return 2048
    return min(4096, max(2048, total // 2))


def parse_java_major(version_output: str) -> Optional[int]:
    """Extract major Java version from `java -version` stderr/stdout."""
    m = re.search(r'version\s+"(\d+)(?:\.(\d+))?', version_output)
    if not m:
        return None
    major = int(m.group(1))
    if major == 1 and m.group(2):
        return int(m.group(2))
    return major


def _java_major_from_release(java_bin: Path) -> Optional[int]:
    """Read the major version from a JDK's 'release' file, which avoids starting a JVM."""
    try:
        text = (java_bin.resolve().parent.parent / "release").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r'^JAVA_VERSION="?([^"\n]+)', text, re.MULTILINE)
    return parse_java_major(f'version "{m.group(1)}"') if m else None


_JAVA_MAJOR_CACHE: Dict[Tuple[str, int], Optional[int]] = {}


def java_major_of(java_bin: str, wrapper: Optional[str] = None, timeout: int = 5) -> Optional[int]:
    """Return the major version of a Java binary (None if it can't be determined)."""
    path = Path(java_bin)
    major = _java_major_from_release(path)
    if major is not None:
        return major
    try:
        key = (str(path.resolve()), path.stat().st_mtime_ns)
    except OSError:
        return None
    if key in _JAVA_MAJOR_CACHE:
        return _JAVA_MAJOR_CACHE[key]
    try:
        proc = subprocess.run(
            [*([wrapper] if wrapper else []), java_bin, "-version"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env=child_env(),
            **NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    major = parse_java_major(proc.stderr + "\n" + proc.stdout)
    _JAVA_MAJOR_CACHE[key] = major
    return major


def required_java_for_mc(mc_version: str) -> int:
    """Best-effort Java major needed by a Minecraft version whose metadata isn't downloaded yet."""
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", mc_version.strip())
    if not m:
        return 21
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if major >= 26:
        return 25
    if minor <= 16:
        return 8
    if minor == 17:
        return 16
    if (minor, patch) < (20, 5):
        return 17
    return 21


def find_java_binaries() -> List[Tuple[str, Optional[int]]]:
    """Discover installed Java executables and their major version."""
    candidates: List[Path] = []
    seen: set[str] = set()

    def add_candidate(p: Path) -> None:
        try:
            resolved = str(p.resolve())
        except OSError:
            resolved = str(p)
        if resolved not in seen and p.is_file() and os.access(p, os.X_OK):
            seen.add(resolved)
            candidates.append(p)

    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry:
            add_candidate(Path(entry) / JAVA_EXE)

    for jvm_root in (*java_roots(), default_data_dir() / "jdk"):
        if jvm_root.is_dir():
            for child in sorted(jvm_root.iterdir()):
                add_candidate(child / "bin" / JAVA_EXE)

    return [(str(cand), java_major_of(str(cand), timeout=3)) for cand in candidates]


def is_x86_64_elf(path: Path) -> bool:
    """Return True if path is an x86_64 (EM_X86_64 = 62) 64-bit ELF executable."""
    try:
        with path.open("rb") as f:
            hdr = f.read(20)
        if len(hdr) < 20 or hdr[:4] != b"\x7fELF" or hdr[4] != 2:
            return False
        endian = "<" if hdr[5] == 1 else ">"
        e_machine = struct.unpack(f"{endian}H", hdr[18:20])[0]
        return e_machine == 62
    except OSError:
        return False


def detect_x86_wrappers() -> Dict[str, Optional[str]]:
    """Detect installed Box64 and FEX-Emu wrapper binaries."""
    return {
        "box64": shutil.which("box64"),
        "fex": shutil.which("FEXInterpreter") or shutil.which("FEXBash"),
    }


def resolve_x86_wrapper(mode: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (wrapper_kind, wrapper_binary_path) for 'auto' | 'box64' | 'fex' | 'off'."""
    m = (mode or "off").strip().lower()
    if m == "off":
        return None, None
    found = detect_x86_wrappers()
    if m == "box64":
        return ("box64", found["box64"]) if found["box64"] else (None, None)
    if m == "fex":
        return ("fex", found["fex"]) if found["fex"] else (None, None)
    # "auto": prefer Box64, fallback to FEX-Emu
    if found["box64"]:
        return "box64", found["box64"]
    if found["fex"]:
        return "fex", found["fex"]
    return None, None


def find_x86_java_binaries(extra_roots: Optional[List[Path]] = None) -> List[Tuple[str, Optional[int]]]:
    """Discover installed x86_64 Java executables (for Box64 / FEX-Emu fallback)."""
    candidates: List[Path] = []
    seen: set[str] = set()

    def add_candidate(p: Path) -> None:
        try:
            resolved = str(p.resolve())
        except OSError:
            resolved = str(p)
        if resolved not in seen and p.is_file() and os.access(p, os.X_OK) and is_x86_64_elf(p):
            seen.add(resolved)
            candidates.append(p)

    roots: List[Path] = [
        Path("/usr/lib/jvm"),
        Path("/opt/jdk"),
        Path("/opt/java"),
        default_data_dir() / "x86_jdk",
    ]
    if extra_roots:
        roots.extend(extra_roots)

    for root in roots:
        if not root.is_dir():
            continue
        add_candidate(root / "bin" / "java")
        for child in sorted(root.iterdir()):
            if child.is_dir():
                add_candidate(child / "bin" / "java")

    _, wrapper_bin = resolve_x86_wrapper("auto")
    return [
        (str(cand), java_major_of(str(cand), wrapper=wrapper_bin) if wrapper_bin else _java_major_from_release(cand))
        for cand in candidates
    ]


def pick_best_x86_java(required_major: int = 21, extra_roots: Optional[List[Path]] = None) -> Optional[str]:
    """Pick the best x86_64 Java binary >= required_major (or highest available)."""
    found = find_x86_java_binaries(extra_roots=extra_roots)
    if not found:
        return None
    matching = [item for item in found if item[1] is not None and item[1] >= required_major]
    if matching:
        matching.sort(key=lambda item: item[1] or 999)
        return matching[0][0]
    with_ver = [item for item in found if item[1] is not None]
    if with_ver:
        with_ver.sort(key=lambda item: item[1] or 0, reverse=True)
        return with_ver[0][0]
    return found[0][0]


def pick_best_java(required_major: int = 21) -> Optional[str]:
    """Pick the best Java binary >= required_major (or highest available)."""
    found = find_java_binaries()
    if not found:
        return None
    matching = [item for item in found if item[1] is not None and item[1] >= required_major]
    if matching:
        # Prefer closest >= required_major to avoid needless incompatibility on older MC
        matching.sort(key=lambda item: item[1] or 999)
        return matching[0][0]
    with_ver = [item for item in found if item[1] is not None]
    if with_ver:
        with_ver.sort(key=lambda item: item[1] or 0, reverse=True)
        return with_ver[0][0]
    return found[0][0]


FRIENDS_SERVER = "wss://friends.chezz.net"  # runs server/friends_server.py


@dataclass
class Profile:
    """A lightweight Minecraft launch profile with isolated mods/saves folder."""

    id: str
    name: str
    mc_version: str
    loader: str = "fabric"  # "vanilla" | "fabric" | "quilt" | "neoforge" | "forge" | "custom"
    loader_version: str = ""
    ram_mb: int = field(default_factory=recommended_ram_mb)
    java_path: str = ""
    jvm_args: str = DEFAULT_JVM_ARGS
    mesa_gl_override: bool = field(default_factory=lambda: detect_arch()[1] != "x86_64")
    x86_wrapper: str = "off"  # "off" | "auto" | "box64" | "fex"
    width: int = 854
    height: int = 480
    playtime_seconds: int = 0
    last_played: int = 0  # unix timestamp
    fullscreen: bool = False
    env_vars: str = ""  # shell-style KEY=VALUE pairs
    wrapper_command: str = ""  # e.g. "gamemoderun" or "mangohud"
    pi_client: bool = False  # load the Pi Client mod
    priority: str = "normal"  # see priority.py
    gamemode: bool = False  # Feral GameMode
    fast_gpu: bool = False  # on Windows, for computers with two graphics chips

    @property
    def version_id(self) -> str:
        """Compute the resolved version folder ID for this profile."""
        if self.loader == "fabric" and self.loader_version:
            return f"fabric-loader-{self.loader_version}-{self.mc_version}"
        if self.loader == "quilt" and self.loader_version:
            return f"quilt-loader-{self.loader_version}-{self.mc_version}"
        if self.loader == "neoforge" and self.loader_version:
            return f"neoforge-{self.loader_version}"
        if self.loader == "forge" and self.loader_version:
            return f"{self.mc_version}-forge-{self.loader_version}"
        return self.mc_version


@dataclass
class LauncherConfig:
    """Persisted launcher state."""

    profiles: List[Profile] = field(default_factory=list)
    active_profile_id: str = "default"
    accounts: List[str] = field(default_factory=lambda: ["PiPlayer"])
    active_account: str = "PiPlayer"
    msa_accounts: Dict[str, Dict[str, object]] = field(default_factory=dict)
    servers: List[Dict[str, str]] = field(default_factory=list)
    show_snapshots: bool = False
    auto_close: bool = False
    loading_window: bool = True  # what the game does until it has a window
    enable_server_browser: bool = True
    enable_world_preview: bool = True
    enable_mod_universe: bool = True
    enable_wavy_cape: bool = True
    keep_auto_snapshots: int = 0  # 0 = keep all automatic snapshots
    backup_to: str = ""  # a folder on another drive, or a place of rclone; see after_game.py
    backup_keep: int = 5  # copies of each world there, 0 = all
    check_updates: bool = True
    notify_off: List[str] = field(default_factory=list)  # kinds of notifications the player switched off
    background: bool = False  # closing the window only hides it
    discord: bool = True  # show on Discord what you play
    discord_overlay: bool = True  # let Discord draw over the game, on Linux
    friends: bool = False  # connect to the friends server
    friends_server: str = FRIENDS_SERVER
    microsoft_app_id: str = ""  # your own app at Microsoft, for signing in through the browser
    skipped_update: str = ""  # a launcher version the user chose not to install

    def is_msa_account(self, username: str) -> bool:
        return username in self.msa_accounts

    def resolve_account(self, username: Optional[str] = None):
        """Return an Account object (Microsoft token or Offline) for username."""
        from .accounts import Account, make_offline_account

        name = username or self.active_account
        msa = self.msa_accounts.get(name)
        if isinstance(msa, dict) and msa.get("uuid") and (msa.get("access_token") or msa.get("refresh_token")):
            return Account(
                username=name,
                uuid_str=str(msa["uuid"]),
                account_type="msa",
                access_token=str(msa.get("access_token") or ""),
                refresh_token=str(msa.get("refresh_token") or ""),
                client_id=str(msa.get("client_id") or ""),
                expires_at=int(msa.get("expires_at") or 0),
            )
        return make_offline_account(name)

    def active_profile(self) -> Profile:
        """Return the active profile or first profile."""
        for p in self.profiles:
            if p.id == self.active_profile_id:
                return p
        if not self.profiles:
            default = Profile(id="default", name="Pi Survival (Fabric)", mc_version="1.21.4", loader="fabric")
            self.profiles.append(default)
            self.active_profile_id = default.id
        return self.profiles[0]


class LauncherPaths:
    """Manages directories under the launcher root."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = (root or default_data_dir()).expanduser()
        self.versions_dir = self.root / "versions"
        self.libraries_dir = self.root / "libraries"
        self.assets_dir = self.root / "assets"
        self.instances_dir = self.root / "instances"
        self.cache_dir = self.root / "cache"
        self.config_file = self.root / "config.json"
        self.config_backup = self.root / "config.json.bak"

    def ensure(self) -> None:
        """Create required base directories."""
        for d in (
            self.root,
            self.versions_dir,
            self.libraries_dir,
            self.assets_dir / "indexes",
            self.assets_dir / "objects",
            self.instances_dir,
            self.cache_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    def instance_path(self, profile_id: str) -> Path:
        """Return an instance's directory without creating it."""
        safe_id = re.sub(r"[^a-zA-Z0-9._-]+", "_", profile_id)
        if not safe_id.strip("."):  # "", "." and ".." would escape instances/
            safe_id = "default"
        return self.instances_dir / safe_id

    def game_dir(self, profile: Profile) -> Path:
        """Return isolated gameDir for a profile."""
        d = self.instance_path(profile.id)
        d.mkdir(parents=True, exist_ok=True)
        (d / "mods").mkdir(exist_ok=True)
        return d

    def natives_dir(self, version_id: str, suffix: str = "") -> Path:
        """Return natives extraction directory for a version."""
        d = self.versions_dir / version_id / f"natives{suffix}"
        d.mkdir(parents=True, exist_ok=True)
        return d


def unique_profile_id(paths: LauncherPaths, cfg: LauncherConfig, name: str, fallback: str = "profile") -> str:
    """Return an unused profile id, also avoiding folders left behind by deleted profiles."""
    base = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.lower()).strip("-.") or fallback
    existing = {p.id for p in cfg.profiles}
    pid, n = base, 2
    while pid in existing or paths.instance_path(pid).exists():
        pid = f"{base}-{n}"
        n += 1
    return pid


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _parse_profile(item: Any) -> Optional[Profile]:
    if not isinstance(item, dict) or not item.get("id") or not item.get("mc_version"):
        return None
    wrapper = item.get("x86_wrapper")
    return Profile(
        id=str(item["id"]),
        name=str(item.get("name") or item["id"]),
        mc_version=str(item["mc_version"]),
        loader=str(item.get("loader") or "vanilla"),
        loader_version=str(item.get("loader_version") or ""),
        ram_mb=max(256, _as_int(item.get("ram_mb"), recommended_ram_mb())),
        java_path=str(item.get("java_path") or ""),
        jvm_args=str(item.get("jvm_args", "-XX:+UseG1GC") or ""),
        mesa_gl_override=bool(item.get("mesa_gl_override", True)),
        x86_wrapper=wrapper if wrapper in X86_WRAPPERS else "off",
        width=_as_int(item.get("width"), 854),
        height=_as_int(item.get("height"), 480),
        playtime_seconds=max(0, _as_int(item.get("playtime_seconds"), 0)),
        last_played=max(0, _as_int(item.get("last_played"), 0)),
        fullscreen=bool(item.get("fullscreen", False)),
        env_vars=str(item.get("env_vars") or ""),
        wrapper_command=str(item.get("wrapper_command") or ""),
        pi_client=bool(item.get("pi_client", False)),
        priority=str(item.get("priority")) if item.get("priority") in ("low", "normal", "high", "highest", "hyper") else "normal",
        gamemode=bool(item.get("gamemode", False)),
        fast_gpu=bool(item.get("fast_gpu", False)),
    )


def _read_config_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def load_config(paths: LauncherPaths) -> LauncherConfig:
    """Load launcher config from disk, creating defaults if missing.

    A damaged config.json is set aside and the last good backup is used instead,
    so a power cut can't stop the launcher from starting.
    """
    from .accounts import USERNAME_RE

    paths.ensure()
    raw = _read_config_json(paths.config_file)
    if raw is None:
        damaged = paths.config_file.exists()
        if damaged:
            paths.config_file.replace(
                paths.config_file.with_name(f"config.corrupt-{time.strftime('%Y%m%d-%H%M%S')}.json")
            )
        raw = _read_config_json(paths.config_backup) if damaged else None
        if raw is None:
            cfg = LauncherConfig()
            cfg.active_profile()
            save_config(paths, cfg)
            return cfg

    profiles: List[Profile] = []
    seen_ids: set[str] = set()
    for item in raw.get("profiles") or []:
        prof = _parse_profile(item)
        if prof is not None and prof.id not in seen_ids:
            seen_ids.add(prof.id)
            profiles.append(prof)

    msa_raw = raw.get("msa_accounts")
    msa_accounts: Dict[str, Dict[str, object]] = {}
    if isinstance(msa_raw, dict):
        for uname, info in msa_raw.items():
            if isinstance(info, dict) and info.get("uuid") and (
                info.get("access_token") or info.get("refresh_token")
            ):
                msa_accounts[uname] = {
                    "uuid": str(info["uuid"]),
                    "access_token": str(info.get("access_token") or ""),
                    "refresh_token": str(info.get("refresh_token") or ""),
                    "client_id": str(info.get("client_id") or ""),
                    "expires_at": _as_int(info.get("expires_at"), 0),
                }

    accounts: List[str] = []
    for name in [*(raw.get("accounts") or []), *msa_accounts]:
        if not isinstance(name, str) or name in accounts:
            continue
        # An invalid offline name would raise every time the account list is drawn
        if name in msa_accounts or USERNAME_RE.match(name):
            accounts.append(name)
    if not accounts:
        accounts = ["PiPlayer"]
    active_account = raw.get("active_account")
    if active_account not in accounts:
        active_account = accounts[0]

    servers: List[Dict[str, str]] = []
    for s in raw.get("servers") or []:
        if isinstance(s, dict) and s.get("address"):
            servers.append(
                {
                    "name": str(s.get("name") or s["address"]).strip(),
                    "address": str(s["address"]).strip(),
                    "profile_id": str(s.get("profile_id") or "").strip(),
                }
            )
    server = str(raw.get("friends_server") or "").rstrip("/")
    cfg = LauncherConfig(
        profiles=profiles,
        active_profile_id=str(raw.get("active_profile_id") or ""),
        accounts=accounts,
        active_account=active_account,
        msa_accounts=msa_accounts,
        servers=servers,
        show_snapshots=bool(raw.get("show_snapshots", False)),
        auto_close=bool(raw.get("auto_close", False)),
        enable_server_browser=bool(raw.get("enable_server_browser", True)),
        enable_world_preview=bool(raw.get("enable_world_preview", True)),
        enable_mod_universe=bool(raw.get("enable_mod_universe", True)),
        enable_wavy_cape=bool(raw.get("enable_wavy_cape", True)),
        keep_auto_snapshots=max(0, _as_int(raw.get("keep_auto_snapshots"), 0)),
        backup_to=str(raw.get("backup_to") or "").strip(),
        backup_keep=max(0, _as_int(raw.get("backup_keep"), 5)),
        check_updates=bool(raw.get("check_updates", True)),
        skipped_update=str(raw.get("skipped_update") or ""),
        notify_off=[str(kind) for kind in off] if isinstance(off := raw.get("notify_off"), list) else [],
        background=bool(raw.get("background", False)),
        discord=bool(raw.get("discord", True)),
        discord_overlay=bool(raw.get("discord_overlay", True)),
        friends=bool(raw.get("friends", False)),
        microsoft_app_id=str(raw.get("microsoft_app_id") or ""),
        friends_server=server if re.fullmatch(r"wss?://[^/\s]+", server) else FRIENDS_SERVER,
    )
    cfg.active_profile_id = cfg.active_profile().id
    return cfg


def save_config(paths: LauncherPaths, cfg: LauncherConfig) -> None:
    """Persist launcher config atomically, keeping the previous good copy as a backup."""
    paths.ensure()
    payload: Dict[str, object] = {
        "active_profile_id": cfg.active_profile_id,
        "accounts": cfg.accounts,
        "active_account": cfg.active_account,
        "msa_accounts": cfg.msa_accounts,
        "servers": cfg.servers,
        "show_snapshots": cfg.show_snapshots,
        "auto_close": cfg.auto_close,
        "enable_server_browser": cfg.enable_server_browser,
        "enable_world_preview": cfg.enable_world_preview,
        "enable_mod_universe": cfg.enable_mod_universe,
        "enable_wavy_cape": cfg.enable_wavy_cape,
        "keep_auto_snapshots": cfg.keep_auto_snapshots,
        "backup_to": cfg.backup_to,
        "backup_keep": cfg.backup_keep,
        "check_updates": cfg.check_updates,
        "skipped_update": cfg.skipped_update,
        "notify_off": cfg.notify_off,
        "background": cfg.background,
        "discord": cfg.discord,
        "discord_overlay": cfg.discord_overlay,
        "friends": cfg.friends,
        "friends_server": cfg.friends_server,
        "microsoft_app_id": cfg.microsoft_app_id,
        "profiles": [asdict(p) for p in cfg.profiles],
    }
    text = json.dumps(payload, indent=2)
    # The file can hold login tokens, so it is only ever readable by its owner
    with _SAVE_LOCK:
        write_text_atomic(paths.config_file, text, mode=0o600)
        write_text_atomic(paths.config_backup, text, mode=0o600)
