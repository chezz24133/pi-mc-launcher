"""Lightweight modloader installers (Fabric, Quilt, NeoForge, and Forge)."""

from __future__ import annotations

import json
import re
import subprocess
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .. import USER_AGENT
from ..core.bundle import child_env
from ..core.system import NO_WINDOW
from ..core.config import LauncherPaths, pick_best_java, write_text_atomic
from .mojang import download_file, ensure_vanilla_json, fetch_json, maven_name_to_path, sha1_file

INSTALLER_RECORD = "installer-files.json"
FABRIC_META_BASE = "https://meta.fabricmc.net/v2"
QUILT_META_BASE = "https://meta.quiltmc.org/v3"
NEOFORGE_API_URL = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge"
NEOFORGE_MAVEN_BASE = "https://maven.neoforged.net/releases/net/neoforged/neoforge"
FORGE_PROMOS_URL = "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json"
FORGE_MAVEN_METADATA_URL = "https://maven.minecraftforge.net/net/minecraftforge/forge/maven-metadata.xml"
FORGE_MAVEN_BASE = "https://maven.minecraftforge.net/net/minecraftforge/forge"


def neoforge_prefix_for_mc(mc_version: str) -> Optional[str]:
    """Return the NeoForge version prefix (e.g. '21.4.') for a Minecraft version."""
    parts = mc_version.strip().split(".")
    if not parts:
        return None
    if parts[0] == "1":
        if len(parts) < 2:
            return None
        try:
            minor = int(parts[1])
        except ValueError:
            return None
        if minor < 20:
            return None
        patch = parts[2] if len(parts) >= 3 else "0"
        if minor == 20 and patch in ("0", "1"):
            return None
        return f"{minor}.{patch}."
    # Year-based versions: MC 26.3 -> 26.3.0.x, MC 26.3.1 -> 26.3.1.x
    if len(parts) >= 2 and all(p.isdigit() for p in parts):
        return f"{parts[0]}.{parts[1]}.{parts[2] if len(parts) >= 3 else '0'}."
    return None


def extract_loader_version(loader: str, mc_version: str, version_id: str) -> str:
    """Extract the loader version string from an installed version_id."""
    loader = loader.lower()
    if loader == "neoforge" and version_id.startswith("neoforge-"):
        return version_id[len("neoforge-") :]
    if loader == "forge":
        prefix = f"{mc_version}-forge-"
        if version_id.startswith(prefix):
            return version_id[len(prefix) :]
        if "-forge-" in version_id:
            return version_id.split("-forge-", 1)[1]
    prefix = f"{loader}-loader-"
    suffix = f"-{mc_version}"
    if version_id.startswith(prefix) and version_id.endswith(suffix):
        return version_id[len(prefix) : -len(suffix)]
    return ""


def _list_forge_versions(mc_version: str) -> List[Dict[str, object]]:
    """Return Forge versions for mc_version (recommended/latest first, then Maven history)."""
    results: List[Dict[str, object]] = []
    seen: set[str] = set()
    try:
        promos = fetch_json(FORGE_PROMOS_URL, timeout=15).get("promos", {})
        rec = promos.get(f"{mc_version}-recommended")
        lat = promos.get(f"{mc_version}-latest")
        if isinstance(rec, str) and rec and rec not in seen:
            seen.add(rec)
            results.append({"version": rec, "stable": True})
        if isinstance(lat, str) and lat and lat not in seen:
            seen.add(lat)
            results.append({"version": lat, "stable": rec is None})
    except Exception:
        pass

    try:
        req = urllib.request.Request(FORGE_MAVEN_METADATA_URL, headers={"User-Agent": USER_AGENT})
        xml_bytes = urllib.request.urlopen(req, timeout=15).read()
        root = ET.fromstring(xml_bytes)
        prefix = f"{mc_version}-"
        matched: List[str] = []
        for el in root.findall(".//version"):
            txt = (el.text or "").strip()
            if txt.startswith(prefix):
                fv = txt[len(prefix) :]
                if fv and fv not in seen:
                    matched.append(fv)
        matched.reverse()
        for fv in matched[:40]:
            seen.add(fv)
            results.append({"version": fv, "stable": False})
    except Exception:
        pass
    return results


def list_loader_versions(loader: str, mc_version: str) -> List[Dict[str, object]]:
    """Return available loader versions for a Minecraft version, newest/recommended first."""
    loader = loader.lower()
    if loader == "fabric":
        url = f"{FABRIC_META_BASE}/versions/loader/{mc_version}"
    elif loader == "quilt":
        url = f"{QUILT_META_BASE}/versions/loader/{mc_version}"
    elif loader == "neoforge":
        prefix = neoforge_prefix_for_mc(mc_version)
        if not prefix:
            return []
        data = fetch_json(NEOFORGE_API_URL, timeout=15)
        matched = [v for v in data.get("versions", []) if isinstance(v, str) and v.startswith(prefix)]
        matched.reverse()
        return [
            {
                "version": v,
                "stable": not v.endswith("-beta") and "-alpha" not in v,
            }
            for v in matched
        ]
    elif loader == "forge":
        return _list_forge_versions(mc_version)
    else:
        return []

    data = fetch_json(url, timeout=15)
    results: List[Dict[str, object]] = []
    for item in data:
        ldr = item.get("loader") or {}
        ver = ldr.get("version")
        if ver:
            results.append(
                {
                    "version": ver,
                    "stable": bool(ldr.get("stable", True)),
                }
            )
    return results


def find_installed_loader(paths: LauncherPaths, loader: str, mc_version: str) -> str:
    """Return the most recently installed loader version for mc_version, or ''."""
    prefix = neoforge_prefix_for_mc(mc_version) if loader == "neoforge" else None
    found: List[tuple[float, str]] = []
    for vjson in paths.versions_dir.glob("*/*.json"):
        if vjson.stem != vjson.parent.name:
            continue
        if loader == "neoforge":
            ver = vjson.stem.removeprefix("neoforge-")
            ok = vjson.stem.startswith("neoforge-") and prefix is not None and ver.startswith(prefix)
        elif loader == "forge":
            ver = vjson.stem.removeprefix(f"{mc_version}-forge-")
            ok = ver != vjson.stem
        else:
            ver = extract_loader_version(loader, mc_version, vjson.stem)
            ok = bool(ver)
        if ok:
            found.append((vjson.stat().st_mtime, ver))
    return max(found)[1] if found else ""


def install_loader_version(
    paths: LauncherPaths,
    loader: str,
    mc_version: str,
    loader_version: str = "",
    log: Optional[Callable[[str], None]] = None,
    repair: bool = False,
) -> str:
    """
    Install a Fabric, Quilt, NeoForge, or Forge version JSON into <versions>/<version_id>/<version_id>.json.
    If loader_version is empty, automatically selects the latest stable/recommended loader version.
    With repair=True, files built by a Forge/NeoForge installer are checked by hash, not just size.
    Returns the installed version_id.
    """
    loader = loader.lower()
    if loader not in ("fabric", "quilt", "neoforge", "forge"):
        raise ValueError(f"Unsupported modloader: {loader}")

    # Ensure parent vanilla JSON exists so inheritsFrom resolves cleanly
    vanilla_json = ensure_vanilla_json(paths, mc_version)
    java_major = int((vanilla_json.get("javaVersion") or {}).get("majorVersion", 21))

    if not loader_version:
        try:
            versions = list_loader_versions(loader, mc_version)
        except OSError:
            versions = []
        if not versions:
            # Offline: use a loader that is already installed
            loader_version = find_installed_loader(paths, loader, mc_version)
        if not versions and not loader_version:
            raise RuntimeError(f"No {loader} builds available for Minecraft {mc_version}.")
        if versions:
            stable = [v for v in versions if v["stable"]]
            loader_version = str((stable[0] if stable else versions[0])["version"])

    if loader == "neoforge":
        return _install_neoforge(paths, loader_version, java_major=java_major, log=log, repair=repair)
    if loader == "forge":
        return _install_forge(paths, mc_version, loader_version, java_major=java_major, log=log, repair=repair)

    installed_id = f"{loader}-loader-{loader_version}-{mc_version}"
    if (paths.versions_dir / installed_id / f"{installed_id}.json").is_file():
        return installed_id

    base = FABRIC_META_BASE if loader == "fabric" else QUILT_META_BASE
    profile_url = f"{base}/versions/loader/{mc_version}/{loader_version}/profile/json"
    profile_json = fetch_json(profile_url, timeout=20)
    version_id = str(profile_json.get("id") or f"{loader}-loader-{loader_version}-{mc_version}")

    write_text_atomic(
        paths.versions_dir / version_id / f"{version_id}.json", json.dumps(profile_json, indent=2)
    )
    return version_id


def _record_installer_files(paths: LauncherPaths, version_id: str, installer_jar: Path) -> None:
    """
    Remember the files a Forge/NeoForge installer built. They are not listed in the version JSON,
    so without this nobody would notice if they went missing.
    """
    try:
        with zipfile.ZipFile(installer_jar) as zf:
            profile = json.loads(zf.read("install_profile.json"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return
    data = profile.get("data") or {}
    names = [str(v.get("client") or "")[1:-1] for v in data.values() if str(v.get("client") or "").startswith("[")]
    names += [
        lib["name"]
        for lib in profile.get("libraries") or []
        if re.match(r"net\.(neoforged:neoforge|minecraftforge:forge):", lib.get("name", ""))
    ]
    files = {}
    for name in names:
        try:
            rel = maven_name_to_path(name)[0]
        except ValueError:
            continue
        f = paths.libraries_dir / rel
        if rel.endswith(".jar") and f.is_file():
            files[rel] = {"size": f.stat().st_size, "sha1": sha1_file(f)}
    write_text_atomic(paths.versions_dir / version_id / INSTALLER_RECORD, json.dumps(files, indent=2))


def is_loader_installed(paths: LauncherPaths, version_id: str, verify_all: bool = False) -> bool:
    """True if a version's JSON and, for Forge/NeoForge, the files its installer built are all present."""
    vdir = paths.versions_dir / version_id
    if not (vdir / f"{version_id}.json").is_file():
        return False
    try:
        record = json.loads((vdir / INSTALLER_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = None
    if isinstance(record, dict) and record:
        for rel, info in record.items():
            f = paths.libraries_dir / rel
            if not f.is_file() or f.stat().st_size != info["size"]:
                return False
            if verify_all and sha1_file(f) != info["sha1"]:
                return False
        return True

    # Installed before files were recorded: the loader's own jar must at least be there
    if version_id.startswith("neoforge-"):
        ver = version_id.removeprefix("neoforge-")
        folder = paths.libraries_dir / "net/neoforged/neoforge" / ver
    elif "-forge-" in version_id:
        ver = version_id.replace("-forge-", "-", 1)
        folder = paths.libraries_dir / "net/minecraftforge/forge" / ver
    else:
        return True
    return any(folder.glob("*.jar"))


def _run_headless_installer(
    paths: LauncherPaths,
    installer_url: str,
    installer_name: str,
    expected_version_id: str,
    label: str,
    java_major: int = 21,
    log: Optional[Callable[[str], None]] = None,
    repair: bool = False,
) -> str:
    """Download and run a Forge/NeoForge client installer headlessly."""
    paths.ensure()
    vjson = paths.versions_dir / expected_version_id / f"{expected_version_id}.json"
    if is_loader_installed(paths, expected_version_id, verify_all=repair):
        return expected_version_id
    if vjson.is_file() and log:
        log(f"{label} is missing files it needs, installing it again...")

    java_bin = pick_best_java(java_major)
    if not java_bin:
        raise FileNotFoundError(f"Java {java_major}+ is required to run the {label} installer.")

    lp_file = paths.root / "launcher_profiles.json"
    if not lp_file.exists():
        lp_file.write_text('{"profiles": {}}', encoding="utf-8")

    installer_jar = paths.cache_dir / installer_name
    if log:
        log(f"Downloading {label} installer...")
    download_file(installer_url, installer_jar)

    if log:
        log(f"Running {label} installer (this may take a moment)...")
    proc = subprocess.Popen(
        [java_bin, "-jar", str(installer_jar), "--installClient", str(paths.root)],
        cwd=str(paths.cache_dir),
        env=child_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        bufsize=1,
        **NO_WINDOW,
    )
    output_lines: List[str] = []
    if proc.stdout is not None:
        for line in proc.stdout:
            stripped = line.rstrip("\n")
            output_lines.append(stripped)
            if log:
                log(stripped)
    rc = proc.wait()
    if rc != 0 or not vjson.is_file():
        installer_jar.unlink(missing_ok=True)  # a damaged installer would otherwise fail forever
        tail = "\n".join(output_lines[-10:])
        raise RuntimeError(f"{label} installer failed (exit {rc}):\n{tail}")
    _record_installer_files(paths, expected_version_id, installer_jar)
    return expected_version_id


def _install_neoforge(
    paths: LauncherPaths,
    neoforge_version: str,
    java_major: int = 21,
    log: Optional[Callable[[str], None]] = None,
    repair: bool = False,
) -> str:
    """Download and run the official NeoForge client installer headlessly."""
    installer_url = f"{NEOFORGE_MAVEN_BASE}/{neoforge_version}/neoforge-{neoforge_version}-installer.jar"
    return _run_headless_installer(
        paths=paths,
        installer_url=installer_url,
        installer_name=f"neoforge-{neoforge_version}-installer.jar",
        expected_version_id=f"neoforge-{neoforge_version}",
        label=f"NeoForge {neoforge_version}",
        java_major=java_major,
        log=log,
        repair=repair,
    )


def _install_forge(
    paths: LauncherPaths,
    mc_version: str,
    forge_version: str,
    java_major: int = 21,
    log: Optional[Callable[[str], None]] = None,
    repair: bool = False,
) -> str:
    """Download and run the official Minecraft Forge client installer headlessly."""
    full_ver = f"{mc_version}-{forge_version}"
    installer_url = f"{FORGE_MAVEN_BASE}/{full_ver}/forge-{full_ver}-installer.jar"
    return _run_headless_installer(
        paths=paths,
        installer_url=installer_url,
        installer_name=f"forge-{full_ver}-installer.jar",
        expected_version_id=f"{mc_version}-forge-{forge_version}",
        label=f"Forge {full_ver}",
        java_major=java_major,
        log=log,
        repair=repair,
    )
