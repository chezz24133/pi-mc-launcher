"""Extra launcher features: .mrpack modpacks, resource/shader packs, world & profile backups, version cleanup."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Tuple

from ..core.bundle import child_env, launch_command
from ..core.system import IS_WINDOWS, JAVA_EXE, NO_WINDOW, create_windows_shortcut
from ..core.config import (
    LauncherConfig,
    LauncherPaths,
    Profile,
    detect_arch,
    is_x86_64_elf,
    recommended_ram_mb,
    save_config,
    unique_profile_id,
    write_text_atomic,
)
from .mods import MODRINTH_API, ModSearchHit, ModSearchResult, _pick_best_version, _post_json, safe_filename
from ..game.mojang import download_file, fetch_json

MRPACK_LOADER_MAP = {
    "fabric-loader": "fabric",
    "quilt-loader": "quilt",
    "neoforge": "neoforge",
    "forge": "forge",
}


@dataclass(frozen=True)
class PackFile:
    """Represents a local Resource Pack or Shader Pack (.zip / .zip.disabled)."""

    filename: str
    path: Path
    enabled: bool
    size_bytes: int

    @property
    def display_name(self) -> str:
        name = self.filename
        if name.endswith(".disabled"):
            name = name[: -len(".disabled")]
        if name.endswith((".zip", ".jar")):
            name = name[:-4]
        return name


@dataclass(frozen=True)
class WorldInfo:
    """Summary of a Minecraft world folder inside saves/."""

    name: str
    path: Path
    size_mb: float
    last_played: float = 0.0  # unix timestamp


def format_last_played(timestamp: float, now: Optional[float] = None) -> str:
    """Format a timestamp as a short relative label such as '3h ago'."""
    if timestamp <= 0:
        return "never played"
    secs = max(0, (now if now is not None else datetime.datetime.now().timestamp()) - timestamp)
    if secs < 90:
        return "just now"
    for size, unit in ((86400 * 365, "y"), (86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "m")):
        if secs >= size:
            return f"{int(secs // size)}{unit} ago"
    return "just now"


def format_size(num_bytes: float) -> str:
    """Format bytes as KB/MB/GB."""
    for unit in ("B", "KB", "MB"):
        if num_bytes < 1024:
            return f"{num_bytes:.0f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} GB"


def format_playtime(seconds: int) -> str:
    """Format total profile playtime seconds into a compact human label."""
    if seconds < 60:
        return "0m"
    mins = seconds // 60
    if mins < 60:
        return f"{mins}m"
    hours = mins // 60
    rem = mins % 60
    return f"{hours}h {rem}m" if rem else f"{hours}h"


def _safe_extract_path(base_dir: Path, rel_path: str) -> Path:
    """Resolve rel_path inside base_dir, rejecting path traversal."""
    resolved_base = base_dir.resolve()
    target = (resolved_base / rel_path).resolve()
    if not target.is_relative_to(resolved_base):
        raise ValueError(f"Unsafe path in archive: {rel_path}")
    return target


# ----------------------------------------------------------------------
# Modrinth .mrpack Modpack Importer
# ----------------------------------------------------------------------


def import_mrpack(
    mrpack_path: Path,
    paths: LauncherPaths,
    cfg: LauncherConfig,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    log: Optional[Callable[[str], None]] = None,
    max_workers: int = 6,
) -> Profile:
    """Import a Modrinth .mrpack modpack into a new isolated Profile."""
    if not mrpack_path.is_file():
        raise FileNotFoundError(f"Modpack not found: {mrpack_path}")

    created: List[Path] = []
    try:
        return _import_mrpack(mrpack_path, paths, cfg, on_progress, log, max_workers, created)
    except BaseException:
        # A half-downloaded pack would only waste space and take the profile's name
        for d in created:
            shutil.rmtree(d, ignore_errors=True)
        raise


def _import_mrpack(
    mrpack_path: Path,
    paths: LauncherPaths,
    cfg: LauncherConfig,
    on_progress: Optional[Callable[[int, int, str], None]],
    log: Optional[Callable[[str], None]],
    max_workers: int,
    created: List[Path],
) -> Profile:
    with zipfile.ZipFile(mrpack_path, "r") as zf:
        if "modrinth.index.json" not in zf.namelist():
            raise ValueError("Invalid .mrpack archive: missing modrinth.index.json")
        index = json.loads(zf.read("modrinth.index.json").decode("utf-8"))

        pack_name = str(index.get("name") or mrpack_path.stem).strip()
        deps = index.get("dependencies") or {}
        mc_version = str(deps.get("minecraft") or "1.21.4")
        loader = "vanilla"
        loader_version = ""
        for dep_key, ldr_name in MRPACK_LOADER_MAP.items():
            if deps.get(dep_key):
                loader = ldr_name
                loader_version = str(deps[dep_key])
                break

        pid = unique_profile_id(paths, cfg, pack_name, fallback="modpack")
        prof = Profile(
            id=pid,
            name=pack_name,
            mc_version=mc_version,
            loader=loader,
            loader_version=loader_version,
            ram_mb=recommended_ram_mb(),
        )
        game_dir = paths.game_dir(prof)
        created.append(game_dir)

        # Collect client downloadable files
        dl_tasks: List[Tuple[List[str], Path, Optional[str], str]] = []
        for entry in index.get("files") or []:
            env = entry.get("env") or {}
            if env.get("client") == "unsupported":
                continue
            rel = str(entry.get("path") or "").lstrip("/")
            urls = [str(u) for u in (entry.get("downloads") or []) if u]
            if not rel or not urls:
                continue
            dest = _safe_extract_path(game_dir, rel)
            sha1 = (entry.get("hashes") or {}).get("sha1")
            dl_tasks.append((urls, dest, str(sha1) if sha1 else None, Path(rel).name))

        total = len(dl_tasks)
        done = 0
        if on_progress:
            on_progress(0, max(1, total), f"Downloading {total} modpack file(s)…")

        def _download_one(task: Tuple[List[str], Path, Optional[str], str]) -> str:
            urls, dest, sha1, label = task
            last_exc: Optional[Exception] = None
            for url in urls:
                try:
                    download_file(url, dest, expected_sha1=sha1)
                    return label
                except Exception as exc:
                    last_exc = exc
            raise RuntimeError(f"Failed to download {label}: {last_exc}")

        if dl_tasks:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futs = [pool.submit(_download_one, t) for t in dl_tasks]
                for fut in as_completed(futs):
                    lbl = fut.result()
                    done += 1
                    if on_progress:
                        on_progress(done, total, f"Modpack {done}/{total}: {lbl}")

        # Extract overrides/, then client-overrides/ on top as the format requires
        for member in sorted(zf.namelist(), key=lambda n: n.startswith("client-overrides/")):
            if member.endswith("/"):
                continue
            rel_out: Optional[str] = None
            if member.startswith("overrides/"):
                rel_out = member[len("overrides/") :]
            elif member.startswith("client-overrides/"):
                rel_out = member[len("client-overrides/") :]
            if not rel_out:
                continue
            dest = _safe_extract_path(game_dir, rel_out)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, dest.open("wb") as dst:
                shutil.copyfileobj(src, dst)

    cfg.profiles.append(prof)
    cfg.active_profile_id = prof.id
    save_config(paths, cfg)
    if log:
        log(f"Imported modpack '{prof.name}' (MC {mc_version} {loader} {loader_version})")
    return prof


# ----------------------------------------------------------------------
# Resource Packs & Shader Packs (Local + Modrinth Browser)
# ----------------------------------------------------------------------


def list_pack_files(pack_dir: Path) -> List[PackFile]:
    """List installed resource packs or shader packs (.zip / .zip.disabled)."""
    if not pack_dir.is_dir():
        return []
    packs: List[PackFile] = []
    for entry in sorted(pack_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_file():
            continue
        if entry.name.endswith((".zip", ".jar")):
            packs.append(PackFile(entry.name, entry, True, entry.stat().st_size))
        elif entry.name.endswith((".zip.disabled", ".jar.disabled")):
            packs.append(PackFile(entry.name, entry, False, entry.stat().st_size))
    return packs


def toggle_pack_file(pack_path: Path) -> Path:
    """Toggle a resource/shader pack between enabled and .disabled."""
    if pack_path.name.endswith(".disabled"):
        target = pack_path.with_name(pack_path.name[: -len(".disabled")])
    else:
        target = pack_path.with_name(pack_path.name + ".disabled")
    pack_path.replace(target)
    return target


def add_local_pack(src_file: Path, pack_dir: Path) -> Path:
    """Copy a local .zip resource/shader pack into pack_dir."""
    if not src_file.is_file() or not src_file.name.endswith((".zip", ".jar")):
        raise ValueError("Please select a valid .zip pack file.")
    pack_dir.mkdir(parents=True, exist_ok=True)
    dest = pack_dir / src_file.name
    if not (dest.exists() and dest.samefile(src_file)):
        shutil.copy2(src_file, dest)
    return dest


def search_modrinth_content_paged(
    query: str,
    mc_version: str,
    project_type: str = "resourcepack",  # "resourcepack" | "shader" | "modpack"
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "relevance",
) -> ModSearchResult:
    """Search Modrinth for Resource Packs or Shader Packs with pagination."""
    page = max(1, page)
    page_size = max(1, min(100, page_size))
    offset = (page - 1) * page_size

    facets: List[List[str]] = [[f"project_type:{project_type}"]]
    if mc_version:
        facets.append([f"versions:{mc_version}"])

    index_map = {
        "relevance": "downloads" if not query.strip() else "relevance",
        "downloads": "downloads",
        "updated": "updated",
        "newest": "newest",
    }
    params = urllib.parse.urlencode(
        {
            "query": query.strip(),
            "facets": json.dumps(facets),
            "limit": str(page_size),
            "offset": str(offset),
            "index": index_map.get(sort_by, "downloads"),
        }
    )
    data = fetch_json(f"{MODRINTH_API}/search?{params}", timeout=15)
    hits: List[ModSearchHit] = []
    for h in data.get("hits", []):
        hits.append(
            ModSearchHit(
                source="modrinth",
                project_id=h["project_id"],
                slug=h.get("slug", h["project_id"]),
                title=h.get("title", h.get("slug", "Unknown")),
                description=h.get("description", ""),
                downloads=int(h.get("downloads", 0)),
                author=h.get("author", ""),
                icon_url=str(h.get("icon_url") or ""),
            )
        )
    return ModSearchResult(
        hits=hits,
        total_hits=int(data.get("total_hits", len(hits))),
        page=page,
        page_size=page_size,
    )


def install_modrinth_pack(
    project_id_or_slug: str,
    dest_dir: Path,
    mc_version: str,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Download a Resource Pack or Shader Pack from Modrinth into dest_dir."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    params = urllib.parse.urlencode({"game_versions": json.dumps([mc_version])})
    versions = fetch_json(
        f"{MODRINTH_API}/project/{urllib.parse.quote(project_id_or_slug)}/version?{params}",
        timeout=15,
    )
    chosen = _pick_best_version(versions)
    if not chosen:
        # Fallback without strict game_version filter (many resource/shader packs work across versions)
        versions = fetch_json(
            f"{MODRINTH_API}/project/{urllib.parse.quote(project_id_or_slug)}/version",
            timeout=15,
        )
        chosen = _pick_best_version(versions)
    if not chosen:
        raise RuntimeError(f"No downloadable pack found on Modrinth for '{project_id_or_slug}'.")

    files = chosen.get("files") or []
    primary = next((f for f in files if f.get("primary")), files[0] if files else None)
    if not primary:
        raise RuntimeError(f"Modrinth version for '{project_id_or_slug}' has no files.")

    filename = safe_filename(str(primary["filename"]))
    dest = dest_dir / filename
    sha1 = (primary.get("hashes") or {}).get("sha1")
    if log:
        log(f"Downloading {filename}...")
    download_file(str(primary["url"]), dest, expected_sha1=sha1)
    return dest


# ----------------------------------------------------------------------
# Worlds / Profile Backups & Installed Version Cleanup
# ----------------------------------------------------------------------


def _dir_size_bytes(path: Path) -> int:
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def list_worlds(game_dir: Path, with_size: bool = True) -> List[WorldInfo]:
    """List Minecraft save worlds in <game_dir>/saves/. Sizes are slow for big worlds, so they're optional."""
    saves_dir = game_dir / "saves"
    if not saves_dir.is_dir():
        return []
    worlds: List[WorldInfo] = []
    for entry in sorted(saves_dir.iterdir(), key=lambda p: p.name.lower()):
        if entry.is_dir() and (entry / "level.dat").is_file():
            size_mb = round(_dir_size_bytes(entry) / (1024 * 1024), 2) if with_size else 0.0
            worlds.append(
                WorldInfo(entry.name, entry, size_mb, last_played=(entry / "level.dat").stat().st_mtime)
            )
    return worlds


@contextmanager
def _new_zip(out_zip: Path) -> Iterator[zipfile.ZipFile]:
    """Write a zip that only appears under its final name once it is complete."""
    tmp = out_zip.with_name(f".{out_zip.name}.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, strict_timestamps=False) as zf:
            yield zf
        tmp.replace(out_zip)
    finally:
        tmp.unlink(missing_ok=True)


def unique_path(parent: Path, name: str) -> Path:
    """Return parent/name, or 'name (2)' and so on if that exists."""
    dest, n = parent / name, 2
    while dest.exists():
        dest = parent / f"{name} ({n})"
        n += 1
    return dest


def import_world(src: Path, game_dir: Path) -> Path:
    """
    Add a world from a .zip (including this launcher's backups) or a folder. It always becomes
    a new world, so an existing save is never overwritten. Returns the new world folder.
    """
    saves = game_dir / "saves"
    saves.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        if not (src / "level.dat").is_file():
            raise ValueError(f"'{src.name}' is not a Minecraft world (no level.dat).")
        dest = unique_path(saves, src.name)
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("session.lock"))
        return dest

    with zipfile.ZipFile(src) as zf:
        levels = [n for n in zf.namelist() if n == "level.dat" or n.endswith("/level.dat")]
        if not levels:
            raise ValueError(f"'{src.name}' does not contain a Minecraft world (no level.dat).")
        prefix = min(levels, key=lambda n: n.count("/"))[: -len("level.dat")]
        name = re.sub(r'[\\/:*?"<>|]+', "_", prefix.rstrip("/").rsplit("/", 1)[-1] or src.stem).strip(". ") or "World"
        dest = unique_path(saves, name)
        tmp = saves / f".importing-{os.getpid()}-{dest.name}"
        try:
            tmp.mkdir()
            for info in zf.infolist():
                rel = info.filename[len(prefix) :]
                if info.is_dir() or not info.filename.startswith(prefix) or not rel or rel == "session.lock":
                    continue
                out = _safe_extract_path(tmp, rel)
                out.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as fsrc, out.open("wb") as fdst:
                    shutil.copyfileobj(fsrc, fdst)
            tmp.replace(dest)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return dest


def list_world_backups(backups_dir: Path) -> List[Path]:
    """List world backup zips, newest first."""
    return sorted(backups_dir.glob("world-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)


def list_screenshots(game_dir: Path) -> List[Path]:
    """List screenshots, newest first."""
    shots = [p for p in (game_dir / "screenshots").glob("*.png") if p.is_file()]
    return sorted(shots, key=lambda p: p.stat().st_mtime, reverse=True)


def copy_instance_files(paths: LauncherPaths, src: Profile, dest: Profile, include_worlds: bool = True) -> None:
    """Copy one profile's game files into another, new profile."""
    skip = {"logs", "crash-reports", "screenshots", ".mixin.out"}
    if not include_worlds:
        skip.add("saves")
    src_dir, dest_dir = paths.game_dir(src), paths.game_dir(dest)
    for item in src_dir.iterdir():
        target = dest_dir / item.name
        if item.name in skip or item.name.startswith("hs_err_pid"):
            continue
        if item.is_symlink():  # shared assets stay shared
            if not target.exists():
                target.symlink_to(os.readlink(item))
        elif item.is_dir():
            shutil.copytree(item, target, symlinks=True, dirs_exist_ok=True, ignore=shutil.ignore_patterns("session.lock"))
        elif item.is_file():
            shutil.copy2(item, target)


def modpack_facts(project_id: str) -> Tuple[str, str]:
    """Its name and what it says about itself."""
    facts = fetch_json(f"{MODRINTH_API}/project/{urllib.parse.quote(project_id)}", timeout=20)
    if facts.get("project_type") != "modpack":
        raise RuntimeError("This is no modpack.")
    return str(facts.get("title") or project_id)[:80], str(facts.get("description") or "")[:300]


def install_modrinth_modpack(
    project_id: str,
    paths: LauncherPaths,
    cfg: LauncherConfig,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    log: Optional[Callable[[str], None]] = None,
) -> Profile:
    """Download a modpack from Modrinth and import it as a new profile."""
    if on_progress:
        on_progress(0, 1, "Finding the latest modpack version…")
    versions = fetch_json(f"{MODRINTH_API}/project/{urllib.parse.quote(project_id)}/version", timeout=20)
    chosen = _pick_best_version(versions)
    files = [f for f in (chosen or {}).get("files") or [] if str(f.get("filename", "")).endswith(".mrpack")]
    if not files:
        raise RuntimeError("This modpack has no .mrpack file to download.")
    pack = next((f for f in files if f.get("primary")), files[0])
    if on_progress:
        on_progress(0, 1, f"Downloading {pack['filename']}…")
    tmp = paths.cache_dir / "modpacks" / safe_filename(str(pack["filename"]))
    try:
        download_file(str(pack["url"]), tmp, expected_sha1=(pack.get("hashes") or {}).get("sha1"))
        return import_mrpack(tmp, paths, cfg, on_progress=on_progress, log=log)
    finally:
        tmp.unlink(missing_ok=True)


def export_mrpack(
    paths: LauncherPaths,
    profile: Profile,
    out_file: Path,
    log: Optional[Callable[[str], None]] = None,
) -> Tuple[int, int]:
    """
    Export a profile as a Modrinth .mrpack that other launchers can import. Files Modrinth knows
    are listed as downloads; the rest are bundled. Returns (files linked, files bundled).
    Worlds, accounts, logs and the server list are not included.
    """
    if profile.loader == "custom":
        raise ValueError("Profiles with a custom loader can't be exported as a modpack.")
    if profile.loader != "vanilla" and not profile.loader_version:
        raise ValueError("Launch this profile once first, so its exact loader version is known.")
    game_dir = paths.game_dir(profile)
    by_hash: Dict[str, Path] = {}
    bundled: List[Path] = []
    for sub, suffixes in (("mods", (".jar",)), ("resourcepacks", (".zip",)), ("shaderpacks", (".zip",))):
        d = game_dir / sub
        for f in sorted(d.iterdir()) if d.is_dir() else []:
            if f.is_file() and f.name.endswith(suffixes):
                digest = hashlib.sha512(f.read_bytes()).hexdigest()
                if digest in by_hash:
                    bundled.append(f)
                by_hash.setdefault(digest, f)

    known: Dict[str, Dict[str, object]] = {}
    if by_hash:
        try:
            resp = _post_json(
                f"{MODRINTH_API}/version_files", {"hashes": list(by_hash), "algorithm": "sha512"}, timeout=30
            )
        except (OSError, ValueError) as exc:
            resp = {}
            if log:
                log(f"Modrinth can't be reached ({exc}), so every mod is bundled in the file instead of linked.")
        for digest, version in (resp or {}).items():
            for f in version.get("files") or []:
                if (f.get("hashes") or {}).get("sha512") == digest:
                    known[digest] = f

    entries = []
    for digest, f in by_hash.items():
        info = known.get(digest)
        if info is None:
            bundled.append(f)
            continue
        entries.append(
            {
                "path": f.relative_to(game_dir).as_posix(),
                "hashes": {"sha1": info["hashes"]["sha1"], "sha512": digest},  # type: ignore[index]
                "env": {"client": "required", "server": "optional"},
                "downloads": [info["url"]],
                "fileSize": f.stat().st_size,
            }
        )
    for extra in (game_dir / "config", game_dir / "options.txt"):
        if extra.is_dir():
            bundled.extend(p for p in extra.rglob("*") if p.is_file())
        elif extra.is_file():
            bundled.append(extra)

    deps = {"minecraft": profile.mc_version}
    dep_key = next((k for k, v in MRPACK_LOADER_MAP.items() if v == profile.loader), None)
    if dep_key:
        deps[dep_key] = profile.loader_version
    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": datetime.date.today().isoformat(),
        "name": profile.name,
        "files": entries,
        "dependencies": deps,
    }
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with _new_zip(out_file) as zf:
        zf.writestr("modrinth.index.json", json.dumps(index, indent=2))
        for f in bundled:
            zf.write(f, arcname=f"overrides/{f.relative_to(game_dir).as_posix()}")
    if log:
        log(f"Exported {out_file.name}: {len(entries)} linked, {len(bundled)} bundled file(s)")
    return len(entries), len(bundled)


def storage_report(paths: LauncherPaths) -> List[Tuple[str, int]]:
    """Return (label, bytes) for each part of the launcher's data folder."""
    parts = (
        ("Profiles (worlds, mods)", paths.instances_dir),
        ("Minecraft versions", paths.versions_dir),
        ("Libraries", paths.libraries_dir),
        ("Game assets", paths.assets_dir),
        ("Snapshots", paths.root / "snapshots"),
        ("Zip backups", paths.root / "backups"),
        ("Java runtimes", paths.root / "jdk"),
        ("x86 Java runtimes", paths.root / "x86_jdk"),
        ("Cache", paths.cache_dir),
    )
    return [(label, _dir_size_bytes(d)) for label, d in parts if d.is_dir()]


def clear_cache(paths: LauncherPaths) -> int:
    """Delete re-downloadable cache files, keeping the version list for offline use. Returns bytes freed."""
    freed = 0
    for f in list(paths.cache_dir.rglob("*")):
        if f.is_file() and f.name != "version_manifest_v2.json":
            try:
                size = f.stat().st_size
                f.unlink()
                freed += size
            except OSError:
                continue
    return freed


def versions_in_use(paths: LauncherPaths, cfg: LauncherConfig) -> set[str]:
    """Return installed version ids that some profile needs, including the vanilla parents."""
    used: set[str] = set()
    for p in cfg.profiles:
        used.update((p.version_id, p.mc_version))
        try:
            data = json.loads((paths.versions_dir / p.version_id / f"{p.version_id}.json").read_text(encoding="utf-8"))
            used.add(str(data.get("inheritsFrom") or p.mc_version))
        except (OSError, ValueError, AttributeError):
            continue
    return used


def desktop_command(command: List[str]) -> str:
    """For the Exec line of a desktop entry."""

    def _quote(arg: str) -> str:
        # Desktop Entry quoting: escape inside double quotes, then double % so it isn't a field code
        return '"' + re.sub(r'([\\"`$])', r"\\\1", arg).replace("%", "%%") + '"'

    return " ".join(arg if re.fullmatch(r"python3|--[a-z]+", arg) else _quote(arg) for arg in command)


def create_desktop_shortcut(profile: Profile, launcher_py: Path, apps_dir: Optional[Path] = None) -> Path:
    """Add an app-menu entry that starts this profile directly."""
    if IS_WINDOWS:
        menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", profile.name).strip(" .") or profile.id
        dest = (apps_dir or menu) / f"Minecraft {name}.lnk"
        about = f"Minecraft {profile.mc_version} ({profile.loader})"
        create_windows_shortcut(dest, [*launch_command(launcher_py), "--launch", profile.id], about)
        return dest
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    apps = apps_dir or base / "applications"
    command = desktop_command([*launch_command(launcher_py), "--launch", profile.id])
    name = " ".join(profile.name.split()).replace("\\", "")
    safe_id = re.sub(r"[^a-zA-Z0-9_-]+", "_", profile.id)
    dest = apps / f"pimc-{safe_id}.desktop"
    write_text_atomic(
        dest,
        "[Desktop Entry]\nType=Application\n"
        f"Name=Minecraft: {name}\n"
        f"Comment=Minecraft {profile.mc_version} ({profile.loader})\n"
        f"Exec={command}\n"
        "Icon=applications-games\nTerminal=false\nCategories=Game;\n",
    )
    return dest


def backup_world(world_dir: Path, backups_dir: Path) -> Path:
    """Zip a Minecraft world folder into backups_dir with a timestamp."""
    if not world_dir.is_dir():
        raise FileNotFoundError(f"World directory not found: {world_dir}")
    backups_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", world_dir.name)
    out_zip = backups_dir / f"world-{safe_name}-{ts}.zip"
    with _new_zip(out_zip) as zf:
        for item in world_dir.rglob("*"):
            if item.is_file() and item.name != "session.lock":
                zf.write(item, arcname=f"{world_dir.name}/{item.relative_to(world_dir)}")
    return out_zip


def backup_profile(paths: LauncherPaths, profile: Profile) -> Path:
    """Create a timestamped .zip backup of a profile's mods, config, options.txt, and servers.dat."""
    game_dir = paths.game_dir(profile)
    backups_dir = paths.root / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_id = re.sub(r"[^a-zA-Z0-9._-]+", "_", profile.id)
    out_zip = backups_dir / f"profile-{safe_id}-{ts}.zip"

    with _new_zip(out_zip) as zf:
        for name in ("mods", "config", "options.txt", "servers.dat"):
            target = game_dir / name
            if not target.exists():
                continue
            if target.is_dir():
                for item in target.rglob("*"):
                    if item.is_file():
                        zf.write(item, arcname=str(item.relative_to(game_dir)))
            else:
                zf.write(target, arcname=name)
    return out_zip


def delete_installed_version(paths: LauncherPaths, version_id: str) -> bool:
    """Delete a locally installed version directory under versions/<version_id>."""
    vdir = paths.versions_dir / version_id
    if not vdir.is_dir():
        return False
    shutil.rmtree(vdir)
    return True


def install_x86_java(
    paths: LauncherPaths,
    major: int = 21,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """
    Download and extract an official Eclipse Temurin Linux x86_64 JRE into <root>/x86_jdk/
    for transparent Box64 / FEX-Emu execution. Returns the path to bin/java.
    """
    java_bin = _install_temurin(paths, major, "x64", paths.root / "x86_jdk", on_progress, log)
    if not is_x86_64_elf(java_bin):
        raise RuntimeError(f"Installed binary {java_bin} is not a valid x86_64 ELF executable.")
    return java_bin


def install_native_java(
    paths: LauncherPaths,
    major: int = 21,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Download an Eclipse Temurin JRE for this computer into <root>/jdk/. Needs no root access."""
    arch = {"arm64": "aarch64", "arm32": "arm", "x86_64": "x64"}.get(detect_arch()[1])
    if arch is None:
        raise RuntimeError("There is no ready-made Java download for this processor.")
    java_bin = _install_temurin(paths, 17 if major == 16 else major, arch, paths.root / "jdk", on_progress, log)
    try:
        subprocess.run(
            [str(java_bin), "-version"], capture_output=True, timeout=30, check=True, env=child_env(), **NO_WINDOW
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"The downloaded Java {major} does not run on this system: {exc}") from exc
    return java_bin


def _install_temurin(
    paths: LauncherPaths,
    major: int,
    arch: str,
    target_root: Path,
    on_progress: Optional[Callable[[int, int, str], None]],
    log: Optional[Callable[[str], None]],
) -> Path:
    paths.ensure()
    system = "windows" if IS_WINDOWS else "linux"
    url = f"https://api.adoptium.net/v3/binary/latest/{major}/ga/{system}/{arch}/jre/hotspot/normal/eclipse"
    archive = paths.cache_dir / f"temurin-{major}-{arch}-jre{'.zip' if IS_WINDOWS else '.tar.gz'}"
    dest_dir = target_root / f"temurin-{major}-{arch}"
    target_root.mkdir(parents=True, exist_ok=True)

    if log:
        log(f"Downloading Eclipse Temurin {major} ({arch})…")
    if on_progress:
        on_progress(0, 100, f"Connecting to Adoptium for Java {major} ({arch})…")

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "PiMCLauncher/1.0 (+https://adoptium.net)"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with archive.open("wb") as out:
            while True:
                chunk = resp.read(131072)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if on_progress and total > 0:
                    mb_done = done / (1024 * 1024)
                    mb_tot = total / (1024 * 1024)
                    on_progress(done, total, f"Downloading Java {major} ({arch}) ({mb_done:.1f}/{mb_tot:.1f} MB)…")

    if total and done != total:
        archive.unlink(missing_ok=True)
        raise RuntimeError(f"The Java {major} download was interrupted. Please try again.")
    if on_progress:
        on_progress(95, 100, f"Extracting Java {major} ({arch})…")

    tmp_extract = target_root / f".tmp-temurin-{major}-{arch}"
    if tmp_extract.exists():
        shutil.rmtree(tmp_extract)
    tmp_extract.mkdir(parents=True, exist_ok=True)

    try:
        if IS_WINDOWS:
            with zipfile.ZipFile(archive) as zf:
                zf.extractall(tmp_extract)
        else:
            with tarfile.open(archive, "r:gz") as tf:
                base_resolved = tmp_extract.resolve()
                for member in tf.getmembers():
                    if (tmp_extract / member.name).resolve().is_relative_to(base_resolved):
                        tf.extract(member, path=tmp_extract)

        # Find extracted top-level directory containing bin/java
        java_candidates = [*tmp_extract.glob(f"*/bin/{JAVA_EXE}"), *tmp_extract.glob(f"bin/{JAVA_EXE}")]
        if not java_candidates:
            raise RuntimeError(f"Extracted archive for Java {major} did not contain bin/java.")
        top_dir = java_candidates[0].parent.parent

        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        shutil.move(str(top_dir), str(dest_dir))
    finally:
        if tmp_extract.exists():
            shutil.rmtree(tmp_extract, ignore_errors=True)
        if archive.exists():
            try:
                archive.unlink()
            except OSError:
                pass

    java_bin = dest_dir / "bin" / JAVA_EXE
    java_bin.chmod(0o755)
    if log:
        log(f"Installed Java {major} ({arch}) at {java_bin}")
    if on_progress:
        on_progress(100, 100, f"Installed Java {major} ({arch}).")
    return java_bin
