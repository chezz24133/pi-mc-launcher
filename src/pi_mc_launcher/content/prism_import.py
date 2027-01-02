"""Import accounts (with Microsoft refresh tokens) and instances from Prism Launcher."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from ..core.accounts import Account, make_offline_account
from ..core.config import LauncherConfig, LauncherPaths, Profile, recommended_ram_mb, save_config, unique_profile_id

PRISM_CANDIDATE_DIRS = (
    Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "PrismLauncher",
    Path.home() / ".local" / "share" / "PrismLauncher",
    Path.home() / ".var" / "app" / "org.prismlauncher.PrismLauncher" / "data" / "PrismLauncher",
    Path.home() / "snap" / "prismlauncher" / "common" / ".local" / "share" / "PrismLauncher",
)

# UIDs used in Prism Launcher / MultiMC mmc-pack.json
UID_TO_LOADER = {
    "net.fabricmc.fabric-loader": "fabric",
    "org.quiltmc.quilt-loader": "quilt",
    "net.neoforged": "neoforge",
    "net.minecraftforge": "forge",
}

INSTANCE_COPY_ITEMS = (
    "mods",
    "config",
    "saves",
    "resourcepacks",
    "shaderpacks",
    "options.txt",
    "servers.dat",
)


@dataclass(frozen=True)
class PrismInstanceInfo:
    """Summary of a discovered Prism Launcher instance."""

    name: str
    path: Path
    mc_version: str
    loader: str
    loader_version: str
    ram_mb: int
    jvm_args: str
    width: int
    height: int


def find_prism_dir() -> Optional[Path]:
    """Return the first existing Prism Launcher data directory on this system."""
    for cand in PRISM_CANDIDATE_DIRS:
        if cand.is_dir():
            return cand
    return None


def _parse_kv_cfg(cfg_path: Path) -> Dict[str, str]:
    """Parse a simple Prism/Qt INI-style key=value file."""
    result: Dict[str, str] = {}
    if not cfg_path.is_file():
        return result
    for line in cfg_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";", "[")) or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] == '"':  # Qt quotes values containing spaces or commas
            v = v[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        result[k.strip()] = v
    return result


def parse_prism_instance(instance_dir: Path) -> Optional[PrismInstanceInfo]:
    """Parse instance.cfg and mmc-pack.json inside a Prism Launcher instance folder."""
    cfg_file = instance_dir / "instance.cfg"
    pack_file = instance_dir / "mmc-pack.json"
    if not cfg_file.is_file() and not pack_file.is_file():
        return None

    kv = _parse_kv_cfg(cfg_file)
    name = kv.get("name") or instance_dir.name
    mc_version = ""
    loader = "vanilla"
    loader_version = ""

    if pack_file.is_file():
        try:
            pack = json.loads(pack_file.read_text(encoding="utf-8"))
            for comp in pack.get("components") or []:
                uid = str(comp.get("uid") or "")
                ver = str(comp.get("version") or "")
                if uid == "net.minecraft" and ver:
                    mc_version = ver
                elif uid in UID_TO_LOADER and ver:
                    loader = UID_TO_LOADER[uid]
                    loader_version = ver
        except Exception:
            pass

    if not mc_version:
        mc_version = "1.21.4"

    try:
        ram_mb = int(kv.get("MaxMemAlloc", "0"))
    except ValueError:
        ram_mb = 0
    if ram_mb < 512:
        ram_mb = recommended_ram_mb()

    jvm_args = kv.get("JvmArgs", "-XX:+UseG1GC -XX:+UnlockExperimentalVMOptions -XX:G1NewSizePercent=20")
    try:
        width = int(kv.get("MinecraftWinWidth", "854"))
        height = int(kv.get("MinecraftWinHeight", "480"))
    except ValueError:
        width, height = 854, 480

    return PrismInstanceInfo(
        name=name,
        path=instance_dir,
        mc_version=mc_version,
        loader=loader,
        loader_version=loader_version,
        ram_mb=ram_mb,
        jvm_args=jvm_args,
        width=width,
        height=height,
    )


def list_prism_instances(prism_dir: Optional[Path] = None) -> List[PrismInstanceInfo]:
    """List all valid instances found in a Prism Launcher data directory."""
    root = prism_dir or find_prism_dir()
    if root is None:
        return []
    inst_root = root / "instances"
    if not inst_root.is_dir():
        return []
    found: List[PrismInstanceInfo] = []
    for child in sorted(inst_root.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir():
            continue
        info = parse_prism_instance(child)
        if info is not None:
            found.append(info)
    return found


def import_prism_instance(
    instance_dir: Path,
    paths: LauncherPaths,
    cfg: LauncherConfig,
    log: Optional[Callable[[str], None]] = None,
) -> Profile:
    """Import a Prism Launcher instance folder into PiMC Launcher as a new Profile."""
    info = parse_prism_instance(instance_dir)
    if info is None:
        raise ValueError(f"'{instance_dir}' is not a valid Prism Launcher instance folder (missing instance.cfg / mmc-pack.json).")

    pid = unique_profile_id(paths, cfg, info.name, fallback="prism-import")

    prof = Profile(
        id=pid,
        name=info.name,
        mc_version=info.mc_version,
        loader=info.loader,
        loader_version=info.loader_version,
        ram_mb=info.ram_mb,
        jvm_args=info.jvm_args,
        width=info.width,
        height=info.height,
    )
    dest_game_dir = paths.game_dir(prof)

    # Prism stores game files in either '.minecraft' or 'minecraft'
    src_mc = instance_dir / ".minecraft"
    if not src_mc.is_dir():
        src_mc = instance_dir / "minecraft"

    if src_mc.is_dir():
        for item_name in INSTANCE_COPY_ITEMS:
            src_item = src_mc / item_name
            dst_item = dest_game_dir / item_name
            if not src_item.exists():
                continue
            if log:
                log(f"Copying {item_name} from Prism instance '{info.name}'...")
            if src_item.is_dir():
                shutil.copytree(src_item, dst_item, dirs_exist_ok=True)
            else:
                shutil.copy2(src_item, dst_item)

    cfg.profiles.append(prof)
    cfg.active_profile_id = prof.id
    save_config(paths, cfg)
    return prof


def import_prism_accounts(
    paths: LauncherPaths,
    cfg: LauncherConfig,
    prism_dir: Optional[Path] = None,
) -> List[Account]:
    """
    Import Microsoft (including refresh_token + msa-client-id) and Offline accounts
    from Prism Launcher's accounts.json into PiMC Launcher.
    """
    root = prism_dir or find_prism_dir()
    if root is None:
        raise FileNotFoundError("Prism Launcher directory not found on this system.")
    acc_file = root / "accounts.json"
    if not acc_file.is_file():
        raise FileNotFoundError(f"Prism Launcher accounts.json not found at {acc_file}.")

    raw = json.loads(acc_file.read_text(encoding="utf-8"))
    imported: List[Account] = []
    active_imported: Optional[str] = None

    for entry in raw.get("accounts") or []:
        if not isinstance(entry, dict):
            continue
        acc_type = str(entry.get("type") or "").upper()
        profile = entry.get("profile") or {}
        name = str(profile.get("name") or "").strip()
        raw_id = str(profile.get("id") or "").strip()
        if not name:
            continue

        is_active = bool(entry.get("active", False))

        if acc_type == "MSA":
            ygg = entry.get("ygg") or {}
            msa = entry.get("msa") or {}
            mc_token = str(ygg.get("token") or "").strip()
            refresh_tok = str(msa.get("refresh_token") or "").strip()
            client_id = str(entry.get("msa-client-id") or "").strip()
            try:
                expires_at = int(ygg.get("exp") or 0)
            except (TypeError, ValueError):
                expires_at = 0
            if not mc_token and not refresh_tok:
                continue
            try:
                formatted_uuid = str(uuid.UUID(raw_id)) if raw_id else make_offline_account(name).uuid_str
            except ValueError:
                formatted_uuid = make_offline_account(name).uuid_str

            acc = Account(
                username=name,
                uuid_str=formatted_uuid,
                account_type="msa",
                access_token=mc_token,
                refresh_token=refresh_tok,
                client_id=client_id,
                expires_at=expires_at,
            )
            if acc.username not in cfg.accounts:
                cfg.accounts.append(acc.username)
            cfg.msa_accounts[acc.username] = {
                "uuid": acc.uuid_str,
                "access_token": acc.access_token,
                "refresh_token": acc.refresh_token,
                "client_id": acc.client_id,
                "expires_at": acc.expires_at,
            }
            imported.append(acc)
            if is_active:
                active_imported = acc.username
        elif acc_type == "OFFLINE":
            try:
                acc = make_offline_account(name)
            except ValueError:
                continue
            if acc.username not in cfg.accounts:
                cfg.accounts.append(acc.username)
            imported.append(acc)
            if is_active and active_imported is None:
                active_imported = acc.username

    if active_imported:
        cfg.active_account = active_imported
    elif imported and cfg.active_account not in cfg.accounts:
        cfg.active_account = imported[0].username

    if imported:
        save_config(paths, cfg)
    return imported
