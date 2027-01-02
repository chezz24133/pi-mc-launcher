"""Lightweight deduplicated snapshot backups and cross-instance shared assets."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from ..core.config import LauncherPaths, Profile, write_text_atomic
from ..core.system import link, replace_file

SNAPSHOT_TARGETS = ("saves", "config", "options.txt", "servers.dat")
SHARED_ASSET_DIRS = ("resourcepacks", "shaderpacks")
SHARED_ASSET_FILES = ("options.txt", "servers.dat")
AUTO_LABELS = ("pre-launch", "pre-mod-update", "pre-rollback")

# Cleaning up must not run while another snapshot has stored files but not yet its manifest
_LOCK = threading.RLock()


@dataclass(frozen=True)
class SnapshotInfo:
    """Metadata summary for a deduplicated profile snapshot."""

    manifest_path: Path
    profile_id: str
    label: str
    created_at: str
    file_count: int
    new_objects: int


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _objects_dir(paths: LauncherPaths) -> Path:
    d = paths.root / "snapshots" / "objects"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _manifests_dir(paths: LauncherPaths, profile_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", profile_id) or "default"
    d = paths.root / "snapshots" / "manifests" / safe
    d.mkdir(parents=True, exist_ok=True)
    return d


def _copy_atomic(src: Path, dest: Path) -> None:
    """Copy via a temporary file, so an interrupted copy never looks complete."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name[:80]}.{os.getpid()}.tmp")
    try:
        shutil.copy2(src, tmp)
        replace_file(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def _store_object(obj_root: Path, src: Path) -> tuple[str, bool]:
    digest = _sha256_file(src)
    obj_path = obj_root / digest[:2] / digest
    if obj_path.is_file():
        return digest, False
    _copy_atomic(src, obj_path)
    return digest, True


def create_snapshot(paths: LauncherPaths, profile: Profile, label: str = "manual") -> SnapshotInfo:
    """Create a deduplicated snapshot of a profile's saves, config, options.txt, and servers.dat."""
    with _LOCK:
        return _create_snapshot(paths, profile, label)


def _create_snapshot(paths: LauncherPaths, profile: Profile, label: str = "manual") -> SnapshotInfo:
    """
    Create an instant, content-addressed deduplicated snapshot of a profile's saves, config,
    options.txt, and servers.dat. Unchanged files reuse existing SHA-256 objects on disk.
    """
    game_dir = paths.game_dir(profile)
    obj_root = _objects_dir(paths)
    files_map: Dict[str, str] = {}
    new_objs = 0

    for target_name in SNAPSHOT_TARGETS:
        target = game_dir / target_name
        if not target.exists():
            continue
        if target.is_dir():
            for item in sorted(target.rglob("*")):
                if not item.is_file() or item.name == "session.lock":
                    continue
                try:
                    digest, is_new = _store_object(obj_root, item)
                except FileNotFoundError:
                    continue  # removed while we were looking
                files_map[item.relative_to(game_dir).as_posix()] = digest
                new_objs += is_new
        elif target.is_file():
            files_map[target_name], is_new = _store_object(obj_root, target)
            new_objs += is_new

    now = datetime.datetime.now()
    ts_str = now.strftime("%Y%m%d-%H%M%S")
    created_iso = now.strftime("%Y-%m-%d %H:%M:%S")
    safe_lbl = re.sub(r"[^a-zA-Z0-9._-]+", "-", label.strip().lower()).strip("-") or "snapshot"
    mdir = _manifests_dir(paths, profile.id)
    m_path = mdir / f"{ts_str}_{safe_lbl}.json"
    n = 2
    while m_path.exists():  # two snapshots in the same second
        m_path = mdir / f"{ts_str}_{safe_lbl}-{n}.json"
        n += 1
    payload = {
        "profile_id": profile.id,
        "label": label,
        "created_at": created_iso,
        "files": files_map,
    }
    write_text_atomic(m_path, json.dumps(payload, indent=2))
    return SnapshotInfo(
        manifest_path=m_path,
        profile_id=profile.id,
        label=label,
        created_at=created_iso,
        file_count=len(files_map),
        new_objects=new_objs,
    )


def list_snapshots(paths: LauncherPaths, profile: Profile) -> List[SnapshotInfo]:
    """List snapshots for a profile, newest first."""
    mdir = _manifests_dir(paths, profile.id)
    results: List[SnapshotInfo] = []
    for f in sorted(mdir.glob("*.json"), reverse=True):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            results.append(
                SnapshotInfo(
                    manifest_path=f,
                    profile_id=str(data.get("profile_id") or profile.id),
                    label=str(data.get("label") or f.stem),
                    created_at=str(data.get("created_at") or ""),
                    file_count=len(data.get("files") or {}),
                    new_objects=0,
                )
            )
        except Exception:
            continue
    return results


def restore_snapshot(paths: LauncherPaths, profile: Profile, manifest_path: Path) -> int:
    """
    Put a profile's files back as they were in a snapshot. Returns the number of files restored.

    The current state is saved as a 'pre-rollback' snapshot first. Worlds in the snapshot return
    to exactly that state, so chunks created later are removed instead of being mixed with older
    ones. Worlds that are not in the snapshot are left alone.
    """
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Snapshot manifest not found: {manifest_path}")
    with _LOCK:
        files_map: Dict[str, str] = json.loads(manifest_path.read_text(encoding="utf-8")).get("files") or {}
        game_dir = paths.game_dir(profile)
        base = game_dir.resolve()
        obj_root = _objects_dir(paths)

        plan: List[tuple[Path, Path]] = []
        missing = 0
        for rel, digest in files_map.items():
            dest = game_dir / rel
            if ".." in Path(rel).parts or Path(rel).is_absolute():
                continue
            # options.txt and servers.dat may be links into <root>/shared; saves must stay inside
            real = dest.resolve()
            if not real.is_relative_to(base) and rel not in SHARED_ASSET_FILES:
                continue
            obj_path = obj_root / str(digest)[:2] / str(digest)
            if obj_path.is_file():
                plan.append((obj_path, real))
            else:
                missing += 1
        if missing:
            raise RuntimeError(f"This snapshot is incomplete ({missing} file(s) missing), so nothing was changed.")

        _create_snapshot(paths, profile, "pre-rollback")

        keep = {dest for _obj, dest in plan}
        worlds = {Path(rel).parts[1] for rel in files_map if rel.startswith("saves/") and len(Path(rel).parts) > 2}
        for world in worlds:
            wdir = game_dir / "saves" / world
            if wdir.is_symlink() or not wdir.is_dir():
                continue
            for item in wdir.rglob("*"):
                if item.is_file() and item.name != "session.lock" and item.resolve() not in keep:
                    item.unlink()

        for obj_path, dest in plan:
            _copy_atomic(obj_path, dest)
        return len(plan)


def delete_snapshot(paths: LauncherPaths, manifest_path: Path) -> int:
    """Delete one snapshot and any stored files nothing else uses. Returns bytes freed."""
    with _LOCK:
        manifest_path.unlink(missing_ok=True)
        return _collect_garbage(paths)


def prune_auto_snapshots(paths: LauncherPaths, keep: int, profile: Optional[Profile] = None) -> tuple[int, int]:
    """
    Keep each profile's newest `keep` automatic snapshots and delete older automatic ones.
    Snapshots made by hand are never touched. Returns (snapshots deleted, bytes freed).
    """
    root = paths.root / "snapshots" / "manifests"
    dirs = [_manifests_dir(paths, profile.id)] if profile else (sorted(root.iterdir()) if root.is_dir() else [])
    deleted = 0
    with _LOCK:
        for mdir in dirs:
            autos = []
            for f in sorted(mdir.glob("*.json"), reverse=True):
                try:
                    if json.loads(f.read_text(encoding="utf-8")).get("label") in AUTO_LABELS:
                        autos.append(f)
                except (OSError, ValueError, AttributeError):
                    continue
            for f in autos[max(1, keep) :]:
                f.unlink(missing_ok=True)
                deleted += 1
        return deleted, _collect_garbage(paths) if deleted else 0


def _collect_garbage(paths: LauncherPaths) -> int:
    used: set[str] = set()
    for f in (paths.root / "snapshots" / "manifests").glob("*/*.json"):
        try:
            used.update((json.loads(f.read_text(encoding="utf-8")).get("files") or {}).values())
        except (OSError, ValueError, AttributeError):
            return 0  # can't tell what an unreadable snapshot needs, so delete nothing
    freed = 0
    for obj in _objects_dir(paths).glob("*/*"):
        if obj.is_file() and obj.name not in used:
            freed += obj.stat().st_size
            obj.unlink()
    return freed


# ----------------------------------------------------------------------
# Cross-Instance Shared Assets (Symlinks to <root>/shared/)
# ----------------------------------------------------------------------


def shared_assets_dir(paths: LauncherPaths) -> Path:
    """Return and initialize the central shared assets directory."""
    d = paths.root / "shared"
    d.mkdir(parents=True, exist_ok=True)
    for sub in SHARED_ASSET_DIRS:
        (d / sub).mkdir(exist_ok=True)
    for fname in SHARED_ASSET_FILES:
        f = d / fname
        if not f.exists():
            f.touch()
    return d


def is_shared_assets_enabled(paths: LauncherPaths, profile: Profile) -> bool:
    """Return True if the profile's resourcepacks/shaderpacks/options/servers are symlinked to shared/."""
    gdir = paths.game_dir(profile)
    return any((gdir / name).is_symlink() for name in SHARED_ASSET_DIRS + SHARED_ASSET_FILES)


def enable_shared_assets(paths: LauncherPaths, profile: Profile) -> None:
    """
    Safely migrate local resourcepacks, shaderpacks, options.txt, and servers.dat into <root>/shared/
    and replace them with symlinks so settings and packs stay synced across instances.
    """
    gdir = paths.game_dir(profile)
    sdir = shared_assets_dir(paths)
    probe = gdir / ".link-test"
    probe.unlink(missing_ok=True)
    link(probe, sdir)  # fails here, before anything is moved, if links aren't allowed
    probe.unlink()
    # Local files that differ from the shared copy are kept here instead of being lost
    keep_dir = gdir / "before-shared-assets"

    def _set_aside(item: Path, rel: str) -> None:
        dst = keep_dir / rel
        n = 2
        while dst.exists():
            dst = keep_dir / f"{rel}.{n}"
            n += 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(item), str(dst))

    for dname in SHARED_ASSET_DIRS:
        local = gdir / dname
        shared = sdir / dname
        if local.is_symlink():
            if local.resolve() == shared.resolve():
                continue
            local.unlink()
        elif local.is_dir():
            # Merge existing local packs into shared/ without overwriting newer shared copies
            for item in local.iterdir():
                dst = shared / item.name
                if not dst.exists():
                    if item.is_dir():
                        shutil.copytree(item, dst)
                    else:
                        shutil.copy2(item, dst)
                elif item.is_dir() or dst.is_dir() or _sha256_file(item) != _sha256_file(dst):
                    _set_aside(item, f"{dname}/{item.name}")
            shutil.rmtree(local)
        elif local.exists():
            local.unlink()
        link(local, shared)

    for fname in SHARED_ASSET_FILES:
        local = gdir / fname
        shared = sdir / fname
        if local.is_symlink():
            if local.resolve() == shared.resolve():
                continue
            local.unlink()
        elif local.is_file():
            # If shared file is empty and local has content, preserve local settings
            if shared.stat().st_size == 0 and local.stat().st_size > 0:
                shutil.copy2(local, shared)
            if local.stat().st_size > 0 and _sha256_file(local) != _sha256_file(shared):
                _set_aside(local, fname)
            else:
                local.unlink()
        link(local, shared)


def disable_shared_assets(paths: LauncherPaths, profile: Profile) -> None:
    """Unlink shared asset symlinks and replace them with independent local copies."""
    gdir = paths.game_dir(profile)
    for dname in SHARED_ASSET_DIRS:
        local = gdir / dname
        if local.is_symlink():
            target = local.resolve()
            local.unlink()
            if target.is_dir():
                shutil.copytree(target, local, dirs_exist_ok=True)
            else:
                local.mkdir(exist_ok=True)

    for fname in SHARED_ASSET_FILES:
        local = gdir / fname
        if local.is_symlink():
            target = local.resolve()
            local.unlink()
            if target.is_file():
                shutil.copy2(target, local)
