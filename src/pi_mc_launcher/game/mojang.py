"""Mojang manifest, version resolution, ARM64/ARM32 LWJGL natives, and parallel downloader."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import USER_AGENT
from ..core.config import LauncherPaths, detect_arch, write_text_atomic
from ..core.system import replace_file

VERSION_MANIFEST_URL = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"
RESOURCES_BASE_URL = "https://resources.download.minecraft.net"
MAVEN_CENTRAL_URL = "https://repo1.maven.org/maven2"
# First LWJGL release with ARM Linux natives. Minecraft 1.13 - 1.18.2 ships 3.1.x/3.2.2, which have none.
MIN_ARM_LWJGL = "3.2.3"

ProgressCallback = Callable[[int, int, str], None]
LogCallback = Callable[[str], None]


@dataclass(frozen=True)
class VersionEntry:
    """Entry from Mojang's version manifest."""

    id: str
    type: str
    url: str
    release_time: str


def _http_get_bytes(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_json(url: str, timeout: int = 20) -> Any:
    """Fetch and parse JSON from a URL."""
    return json.loads(_http_get_bytes(url, timeout=timeout).decode("utf-8"))


def sha1_file(path: Path) -> str:
    """Compute SHA-1 hex digest of a file."""
    h = hashlib.sha1()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _is_transient(exc: Exception) -> bool:
    """Return True for network errors where trying again soon is worthwhile."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in (408, 429) or exc.code >= 500
    if isinstance(exc, urllib.error.URLError):
        # DNS failures mean "offline": fail at once rather than stall the launch
        return isinstance(exc.reason, (TimeoutError, ConnectionError))
    return isinstance(exc, (TimeoutError, ConnectionError, http.client.HTTPException, DownloadCorruptError))


class DownloadCorruptError(IOError):
    """A download finished but was truncated or failed its checksum."""


def download_file(
    url: str,
    dest: Path,
    expected_sha1: Optional[str] = None,
    timeout: int = 30,
    retries: int = 2,
) -> bool:
    """Download a file atomically if missing or SHA-1 mismatches. Returns True if downloaded."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if expected_sha1:
            if sha1_file(dest) == expected_sha1:
                return False
        elif dest.stat().st_size > 0:
            return False

    for attempt in range(retries + 1):
        try:
            _download_once(url, dest, expected_sha1, timeout)
            return True
        except Exception as exc:
            if attempt >= retries or not _is_transient(exc):
                raise
            time.sleep(0.5 * (2**attempt))
    return True


def _download_once(url: str, dest: Path, expected_sha1: Optional[str], timeout: int) -> None:
    # Unique name: two threads (or two launchers) may fetch the same file at once
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}-{threading.get_ident()}.part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, tmp.open("wb") as out:
            shutil.copyfileobj(resp, out, 65536)
            size = out.tell()
            expected_size = resp.headers.get("Content-Length")
        if expected_size and str(expected_size).isdigit() and size != int(expected_size):
            raise DownloadCorruptError(f"Incomplete download for {url}: got {size} of {expected_size} bytes")
        if expected_sha1:
            actual = sha1_file(tmp)
            if actual != expected_sha1:
                raise DownloadCorruptError(f"SHA-1 mismatch for {url}: got {actual}, expected {expected_sha1}")
        replace_file(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def get_version_manifest(
    paths: LauncherPaths,
    force_refresh: bool = False,
    max_age_sec: int = 3600,
) -> List[VersionEntry]:
    """Load Mojang version manifest with local cache and offline fallback."""
    paths.ensure()
    cache_file = paths.cache_dir / "version_manifest_v2.json"
    data: Optional[Dict[str, Any]] = None

    use_cache = (
        not force_refresh
        and cache_file.exists()
        and (time.time() - cache_file.stat().st_mtime) < max_age_sec
    )
    if use_cache:
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = None

    if data is None:
        try:
            data = fetch_json(VERSION_MANIFEST_URL, timeout=15)
            write_text_atomic(cache_file, json.dumps(data))
        except Exception:
            if cache_file.exists():
                data = json.loads(cache_file.read_text(encoding="utf-8"))
            else:
                raise

    return [
        VersionEntry(
            id=v["id"],
            type=v.get("type", "release"),
            url=v["url"],
            release_time=v.get("releaseTime", ""),
        )
        for v in data.get("versions", [])
    ]


def list_installed_versions(paths: LauncherPaths) -> List[str]:
    """List locally installed version IDs that have a valid JSON."""
    if not paths.versions_dir.is_dir():
        return []
    found: List[str] = []
    for child in sorted(paths.versions_dir.iterdir()):
        if child.is_dir() and (child / f"{child.name}.json").is_file():
            found.append(child.name)
    return found


def maven_name_to_path(name: str) -> Tuple[str, str, str, Optional[str], str]:
    """Parse Maven coordinate 'group:artifact:ver[:classifier][@ext]' -> (rel_path, group, artifact, classifier, ver)."""
    ext = "jar"
    if "@" in name:
        name, ext = name.split("@", 1)
    parts = name.split(":")
    if len(parts) < 3:
        raise ValueError(f"Invalid Maven coordinate: {name}")
    group, artifact, version = parts[0], parts[1], parts[2]
    classifier = parts[3] if len(parts) > 3 else None
    filename = f"{artifact}-{version}" + (f"-{classifier}" if classifier else "") + f".{ext}"
    rel = f"{group.replace('.', '/')}/{artifact}/{version}/{filename}"
    return rel, group, artifact, classifier, version


def rules_allow(
    rules: Optional[List[Dict[str, Any]]],
    os_name: str,
    arch: str,
    features: Optional[Dict[str, bool]] = None,
) -> bool:
    """Evaluate Mojang rule list against host OS/arch and enabled features."""
    if not rules:
        return True
    allowed = False
    feat_map = features or {}
    sys_ver = platform.version() if os_name == "windows" else platform.release()  # "10.0.26100" on Windows

    for rule in rules:
        matches = True
        os_cond = rule.get("os")
        if os_cond:
            cond_name = os_cond.get("name")
            if cond_name and cond_name != os_name:
                matches = False
            cond_arch = os_cond.get("arch")
            if matches and cond_arch:
                if cond_arch == "x86" and arch != "x86":
                    matches = False
                elif cond_arch in ("arm64", "aarch64") and arch != "arm64":
                    matches = False
                elif cond_arch in ("arm32", "arm") and arch != "arm32":
                    matches = False
                elif cond_arch not in ("x86", "arm64", "aarch64", "arm32", "arm") and cond_arch != arch:
                    matches = False
            cond_ver = os_cond.get("version")
            if matches and cond_ver:
                try:
                    if not re.search(cond_ver, sys_ver):
                        matches = False
                except re.error:
                    pass

        rule_feats = rule.get("features")
        if matches and rule_feats:
            for k, expected in rule_feats.items():
                if bool(feat_map.get(k, False)) != bool(expected):
                    matches = False
                    break

        if matches:
            allowed = rule.get("action") == "allow"

    return allowed


def ensure_vanilla_json(paths: LauncherPaths, mc_version: str) -> Dict[str, Any]:
    """Ensure <versions>/<mc_version>/<mc_version>.json exists locally and return it."""
    vdir = paths.versions_dir / mc_version
    vjson_path = vdir / f"{mc_version}.json"
    if vjson_path.is_file():
        try:
            return json.loads(vjson_path.read_text(encoding="utf-8"))
        except ValueError:
            pass  # damaged file: download it again

    manifest = get_version_manifest(paths)
    entry = next((v for v in manifest if v.id == mc_version), None)
    if entry is None:
        # A brand new version may be missing from the cached manifest
        manifest = get_version_manifest(paths, force_refresh=True)
        entry = next((v for v in manifest if v.id == mc_version), None)
    if entry is None:
        raise FileNotFoundError(
            f"Version '{mc_version}' was not found locally or in Mojang's manifest."
        )
    data = fetch_json(entry.url)
    write_text_atomic(vjson_path, json.dumps(data, indent=2))
    return data


def _merge_version_jsons(parent: Dict[str, Any], child: Dict[str, Any]) -> Dict[str, Any]:
    """Merge a child loader JSON (Fabric/Quilt) onto its parent vanilla JSON."""
    merged = dict(parent)
    merged["jar"] = child.get("jar") or parent.get("jar") or parent.get("id")
    for key in ("id", "mainClass", "type", "releaseTime", "time", "minimumLauncherVersion"):
        if child.get(key):
            merged[key] = child[key]
    for key in ("assetIndex", "assets", "downloads", "javaVersion", "logging"):
        if child.get(key):
            merged[key] = child[key]

    # Merge libraries: child first, so loader overrides (e.g. ASM) win cleanly. Only the child
    # overrides: vanilla lists one library several times with different OS rules.
    def _coord(lib: Dict[str, Any]) -> Tuple[str, str, Optional[str]]:
        try:
            _, grp, art, clf, _ = maven_name_to_path(lib.get("name", ""))
            return grp, art, clf
        except ValueError:
            return lib.get("name", ""), "", None

    child_libs = list(child.get("libraries", []))
    overridden = {_coord(lib) for lib in child_libs}
    combined_libs: List[Dict[str, Any]] = child_libs + [
        lib for lib in parent.get("libraries", []) if lib.get("natives") or _coord(lib) not in overridden
    ]
    merged["libraries"] = combined_libs

    # Merge arguments
    p_args = parent.get("arguments")
    c_args = child.get("arguments")
    if isinstance(p_args, dict) or isinstance(c_args, dict):
        p_args = p_args if isinstance(p_args, dict) else {}
        c_args = c_args if isinstance(c_args, dict) else {}
        merged["arguments"] = {
            "jvm": list(p_args.get("jvm", [])) + list(c_args.get("jvm", [])),
            "game": list(p_args.get("game", [])) + list(c_args.get("game", [])),
        }
    elif child.get("minecraftArguments"):
        merged["minecraftArguments"] = child["minecraftArguments"]

    return merged


def resolve_version_json(paths: LauncherPaths, version_id: str) -> Dict[str, Any]:
    """Load a version JSON and recursively resolve any 'inheritsFrom' parent."""
    vjson_path = paths.versions_dir / version_id / f"{version_id}.json"
    if not vjson_path.is_file():
        data = ensure_vanilla_json(paths, version_id)
    else:
        try:
            data = json.loads(vjson_path.read_text(encoding="utf-8"))
        except ValueError:
            data = ensure_vanilla_json(paths, version_id)

    parent_id = data.get("inheritsFrom")
    if parent_id:
        parent_data = resolve_version_json(paths, parent_id)
        return _merge_version_jsons(parent_data, data)
    return data


def _lwjgl_maven_version(version: str) -> str:
    """Normalize custom Mojang/snapshot LWJGL versions (e.g. '3.4.3-mojang-2.15.0') to Maven Central semver ('3.4.3')."""
    if "-mojang" in version or "-snapshot" in version.lower():
        m = re.match(r"^(\d+\.\d+\.\d+)", version)
        if m:
            return m.group(1)
    return version


def _version_tuple(version: str) -> Tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def _arm_lwjgl_version(version: str) -> str:
    """Return the LWJGL release to use on ARM Linux, raising versions that have no ARM natives."""
    maven_ver = _lwjgl_maven_version(version)
    return MIN_ARM_LWJGL if _version_tuple(maven_ver) < _version_tuple(MIN_ARM_LWJGL) else maven_ver


def _resolve_library_targets(
    lib: Dict[str, Any],
    os_name: str,
    arch: str,
    arm_lwjgl_classifier: Optional[str],
    log: Optional[LogCallback] = None,
) -> Tuple[Optional[Tuple[str, str, Optional[str]]], Optional[Tuple[str, str, Optional[str]]]]:
    """
    Determine (classpath_target, native_target) for a library entry.
    Each target is (url, relative_path, sha1_or_none).
    Handles ARM64/ARM32 LWJGL native substitution automatically for Raspberry Pi.
    """
    if not rules_allow(lib.get("rules"), os_name, arch):
        return None, None

    name = lib.get("name", "")
    try:
        rel_path, group, artifact, classifier, version = maven_name_to_path(name)
    except ValueError:
        return None, None

    # Filter wrong-arch Netty epoll/kqueue natives when Mojang marks both as os=linux
    if classifier == "linux-x86_64" and arch in ("arm64", "arm32"):
        return None, None
    if classifier == "linux-aarch_64" and arch != "arm64":
        return None, None

    # Windows lists the natives for every processor
    if os_name == "windows" and re.fullmatch(r"natives-windows-(x86|arm64)", classifier or "") and not str(
        classifier
    ).endswith(f"-{arch}"):
        return None, None

    downloads = lib.get("downloads") or {}
    cp_target: Optional[Tuple[str, str, Optional[str]]] = None
    native_target: Optional[Tuple[str, str, Optional[str]]] = None

    # Handle modern LWJGL natives (`org.lwjgl:lwjgl*:VER:natives-linux` in library name)
    if (
        os_name == "linux"
        and arm_lwjgl_classifier
        and arch in ("arm64", "arm32")
        and group == "org.lwjgl"
        and classifier == "natives-linux"
    ):
        maven_ver = _arm_lwjgl_version(version)
        arm_name = f"{group}:{artifact}:{maven_ver}:{arm_lwjgl_classifier}"
        arm_rel, _, _, _, _ = maven_name_to_path(arm_name)
        arm_url = f"{MAVEN_CENTRAL_URL}/{arm_rel}"
        # Modern LWJGL loads from classpath AND/OR natives dir
        native_target = (arm_url, arm_rel, None)
        cp_target = (arm_url, arm_rel, None)
        return cp_target, native_target

    # Skip x86-only jtracy native extraction on ARM so it never throws ELF errors
    if group == "com.mojang" and artifact == "jtracy" and classifier == "natives-linux" and arch != "x86_64":
        return None, None

    # Normal artifact download (or locally-generated Forge/NeoForge jar with empty url + path)
    artifact_info = downloads.get("artifact")
    if artifact_info and (artifact_info.get("url") or artifact_info.get("path")):
        cp_target = (
            artifact_info.get("url") or "",
            artifact_info.get("path") or rel_path,
            artifact_info.get("sha1"),
        )
    elif lib.get("url"):
        base = lib["url"].rstrip("/")
        cp_target = (f"{base}/{rel_path}", rel_path, lib.get("sha1"))
    elif not downloads and name:
        # Plain Maven fallback (e.g., Fabric/custom JSON without url)
        cp_target = (f"{MAVEN_CENTRAL_URL}/{rel_path}", rel_path, lib.get("sha1"))

    # LWJGL's Java classes must match its natives, so raise both together on ARM
    if (
        os_name == "linux"
        and arm_lwjgl_classifier
        and arch in ("arm64", "arm32")
        and group == "org.lwjgl"
        and classifier is None
        and _arm_lwjgl_version(version) != _lwjgl_maven_version(version)
    ):
        up_rel = maven_name_to_path(f"{group}:{artifact}:{MIN_ARM_LWJGL}")[0]
        cp_target = (f"{MAVEN_CENTRAL_URL}/{up_rel}", up_rel, None)

    # Legacy classifier natives (MC <= 1.18.2)
    natives_map = lib.get("natives") or {}
    classifiers = downloads.get("classifiers") or {}
    nat_key = natives_map.get(os_name)
    if nat_key:
        nat_key = nat_key.replace("${arch}", "64" if "64" in arch else "32")
        if (
            os_name == "linux"
            and arm_lwjgl_classifier
            and arch in ("arm64", "arm32")
            and group == "org.lwjgl"
            and nat_key == "natives-linux"
        ):
            maven_ver = _arm_lwjgl_version(version)
            arm_name = f"{group}:{artifact}:{maven_ver}:{arm_lwjgl_classifier}"
            arm_rel, _, _, _, _ = maven_name_to_path(arm_name)
            native_target = (f"{MAVEN_CENTRAL_URL}/{arm_rel}", arm_rel, None)
        elif nat_key in classifiers:
            cinfo = classifiers[nat_key]
            if cinfo.get("url"):
                native_target = (
                    cinfo["url"],
                    cinfo.get("path") or rel_path,
                    cinfo.get("sha1"),
                )
        elif log:
            log(f"Warning: missing classifier '{nat_key}' for {name}")

    # Modern natives-linux jar (on x86_64) also needs extraction into natives_dir
    if classifier and classifier.startswith("natives-") and native_target is None and cp_target is not None:
        native_target = cp_target

    return cp_target, native_target


def _extract_native_jar(jar_path: Path, natives_dir: Path, arch: str, exclude_prefixes: Tuple[str, ...] = ("META-INF/",)) -> None:
    """Extract .so / .dylib / .dll native libraries flat or matching arch into natives_dir."""
    if not jar_path.is_file():
        return
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            member = info.filename
            if member.endswith("/") or any(member.startswith(p) for p in exclude_prefixes):
                continue
            low = member.lower()
            if not (re.search(r"\.so(\.\d+)*$", low) or low.endswith(".dylib") or low.endswith(".dll")):
                continue
            # Skip wrong-architecture directories bundled inside multi-arch jars
            if arch == "arm64" and ("/x64/" in low or "/x86/" in low or "/arm32/" in low or low.startswith(("linux/x64/", "linux/x86/", "linux/arm32/"))):
                continue
            if arch == "arm32" and ("/x64/" in low or "/arm64/" in low or low.startswith(("linux/x64/", "linux/arm64/"))):
                continue
            if arch == "x86_64" and ("/x86/" in low or "/arm64/" in low or "/arm32/" in low or low.startswith(("linux/arm64/", "linux/arm32/"))):
                continue

            out_path = natives_dir / Path(member).name
            data = zf.read(info)
            if out_path.is_file() and out_path.stat().st_size == len(data) and out_path.read_bytes() == data:
                continue
            # Replace, never overwrite: a running game may have the old library mapped in memory
            tmp_path = out_path.with_name(f".{out_path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
            tmp_path.write_bytes(data)
            replace_file(tmp_path, out_path)


@dataclass
class PreparedLaunch:
    """Everything needed by runner.py to spawn the JVM."""

    version_id: str
    resolved_json: Dict[str, Any]
    client_jar: Path
    classpath: List[Path]
    natives_dir: Path
    assets_dir: Path
    asset_index_id: str
    java_major_required: int
    legacy_assets_dir: Optional[Path] = None  # human-readable asset tree for MC <= 1.7.2
    map_assets_to_resources: bool = False  # MC <= 1.5.2 reads <game_dir>/resources


def install_and_prepare(
    paths: LauncherPaths,
    version_id: str,
    on_progress: Optional[ProgressCallback] = None,
    log: Optional[LogCallback] = None,
    max_workers: int = 8,
    target_arch: Optional[str] = None,
    verify_all: bool = False,
) -> PreparedLaunch:
    """Download client, libraries (with Pi ARM64 or x86_64 fallback natives), and assets for a version.

    Assets already on disk are checked by size, which takes a moment instead of re-hashing
    thousands of files on every launch. Pass verify_all=True (Repair) to check every hash.
    """
    paths.ensure()
    os_name, arch, arm_lwjgl_classifier = detect_arch()
    natives_suffix = ""
    if target_arch == "x86_64":
        arch = "x86_64"
        arm_lwjgl_classifier = None
        natives_suffix = "-x86_64"
    resolved = resolve_version_json(paths, version_id)

    # Determine base vanilla version ID for client jar storage
    jar_version_id = resolved.get("jar") or resolved.get("inheritsFrom") or resolved.get("id") or version_id
    # Note: if inheritsFrom chain is >1 deep, downloads.client always comes from root vanilla JSON
    downloads_section = resolved.get("downloads") or {}
    client_info = downloads_section.get("client")
    if not client_info or not client_info.get("url"):
        raise RuntimeError(f"Missing client jar download metadata for version '{version_id}'.")

    client_jar = paths.versions_dir / jar_version_id / f"{jar_version_id}.jar"
    natives_dir = paths.natives_dir(version_id, suffix=natives_suffix)
    for sub in ("java", "jna", "lwjgl", "netty"):
        (natives_dir / sub).mkdir(parents=True, exist_ok=True)

    # Collect download tasks: (url, dest_path, sha1, label, optional_arm_fallback)
    tasks: List[Tuple[str, Path, Optional[str], str, bool]] = [
        (client_info["url"], client_jar, client_info.get("sha1"), f"client {jar_version_id}.jar", False)
    ]

    classpath: List[Path] = []
    seen_cp: set[Path] = set()
    native_jars_to_extract: List[Path] = []

    for lib in resolved.get("libraries", []):
        cp_t, nat_t = _resolve_library_targets(lib, os_name, arch, arm_lwjgl_classifier, log=log)
        if cp_t:
            url, rel, sha1 = cp_t
            dest = paths.libraries_dir / rel
            if dest not in seen_cp:
                seen_cp.add(dest)
                classpath.append(dest)
                if url:
                    is_arm_override = arm_lwjgl_classifier is not None and arm_lwjgl_classifier in rel
                    tasks.append((url, dest, sha1, Path(rel).name, is_arm_override))
        if nat_t:
            url, rel, sha1 = nat_t
            dest = paths.libraries_dir / rel
            native_jars_to_extract.append(dest)
            if url and (not cp_t or dest != (paths.libraries_dir / cp_t[1])):
                is_arm_override = arm_lwjgl_classifier is not None and arm_lwjgl_classifier in rel
                tasks.append((url, dest, sha1, Path(rel).name, is_arm_override))

    # Asset index
    asset_index_info = resolved.get("assetIndex") or {}
    asset_index_id = asset_index_info.get("id") or resolved.get("assets") or "legacy"
    asset_index_path = paths.assets_dir / "indexes" / f"{asset_index_id}.json"
    if asset_index_info.get("url"):
        if on_progress:
            on_progress(0, 1, f"Fetching asset index {asset_index_id}...")
        download_file(asset_index_info["url"], asset_index_path, asset_index_info.get("sha1"))

    legacy_assets_dir: Optional[Path] = None
    map_to_resources = False
    legacy_copies: List[Tuple[Path, Path]] = []
    if asset_index_path.is_file():
        idx_data = json.loads(asset_index_path.read_text(encoding="utf-8"))
        seen_hashes: set[str] = set()
        map_to_resources = bool(idx_data.get("map_to_resources"))
        if map_to_resources or idx_data.get("virtual"):
            legacy_assets_dir = paths.assets_dir / "virtual" / asset_index_id
        for asset_name, obj in idx_data.get("objects", {}).items():
            h = obj.get("hash")
            if h and legacy_assets_dir is not None:
                target = (legacy_assets_dir / asset_name).resolve()
                if target.is_relative_to(legacy_assets_dir.resolve()):
                    legacy_copies.append((paths.assets_dir / "objects" / h[:2] / h, target))
            if not h or h in seen_hashes:
                continue
            seen_hashes.add(h)
            prefix = h[:2]
            obj_url = f"{RESOURCES_BASE_URL}/{prefix}/{h}"
            obj_dest = paths.assets_dir / "objects" / prefix / h
            if not verify_all and obj.get("size") is not None:
                try:
                    if obj_dest.stat().st_size == obj["size"]:
                        continue
                except OSError:
                    pass
            tasks.append((obj_url, obj_dest, h, f"asset {h[:8]}", False))

    # One download per destination, even when several libraries share a file
    unique_tasks: Dict[Path, Tuple[str, Path, Optional[str], str, bool]] = {}
    for task in tasks:
        unique_tasks.setdefault(task[1], task)
    tasks = list(unique_tasks.values())

    total = len(tasks)
    done = 0
    if on_progress:
        on_progress(0, total, f"Checking {total} files...")

    failed_optional: set[Path] = set()

    def _run_task(item: Tuple[str, Path, Optional[str], str, bool]) -> Tuple[str, Path, bool]:
        url, dest, sha1, label, is_optional_arm = item
        try:
            downloaded = download_file(url, dest, sha1)
            return label, dest, downloaded
        except urllib.error.HTTPError as exc:
            if is_optional_arm and exc.code == 404:
                failed_optional.add(dest)
                if log:
                    log(f"Note: {label} not on Maven Central (404); older MC versions may need system LWJGL.")
                return label, dest, False
            raise

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_run_task, t) for t in tasks]
        try:
            for fut in as_completed(futures):
                label, _, _ = fut.result()
                done += 1
                if on_progress and (done == total or done % 10 == 0 or not label.startswith("asset ")):
                    on_progress(done, total, f"Prepared {done}/{total}: {label}")
        except BaseException:
            # Report the first failure now instead of after thousands of queued downloads
            pool.shutdown(wait=False, cancel_futures=True)
            raise

    for src, target in legacy_copies:
        if src.is_file() and not (target.is_file() and target.stat().st_size == src.stat().st_size):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)

    if failed_optional:
        classpath = [p for p in classpath if p not in failed_optional]

    # Extract native .so files
    for njar in native_jars_to_extract:
        if njar.is_file():
            try:
                _extract_native_jar(njar, natives_dir, arch)
            except zipfile.BadZipFile:
                if log:
                    log(f"Warning: skipping invalid native zip {njar.name}")

    # Client jar goes at the end of classpath, except for BootstrapLauncher / ForgeBootstrap
    # which load their own patched SRG client jar and would otherwise fail with a module
    # ResolutionException if the unpatched vanilla client jar is on -cp.
    main_class = str(resolved.get("mainClass") or "")
    bootstrap_mains = (
        "cpw.mods.bootstraplauncher.BootstrapLauncher",
        "net.minecraftforge.bootstrap.ForgeBootstrap",
    )
    if main_class not in bootstrap_mains and client_jar not in classpath:
        classpath.append(client_jar)

    java_major = int((resolved.get("javaVersion") or {}).get("majorVersion", 21))
    return PreparedLaunch(
        version_id=version_id,
        resolved_json=resolved,
        client_jar=client_jar,
        classpath=classpath,
        natives_dir=natives_dir,
        assets_dir=paths.assets_dir,
        asset_index_id=asset_index_id,
        java_major_required=java_major,
        legacy_assets_dir=legacy_assets_dir,
        map_assets_to_resources=map_to_resources,
    )
