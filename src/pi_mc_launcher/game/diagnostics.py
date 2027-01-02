"""Mod conflict/dependency resolver, dynamic JVM/RAM tuner, and interactive crash log translator."""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from ..content.mods import (
    SUPPORTED_MOD_LOADERS,
    InstalledMod,
    install_curseforge_mod,
    install_modrinth_mod,
    list_installed_mods,
    search_curseforge_paged,
    search_modrinth_paged,
    toggle_mod,
)

# Built-in / virtual dependency IDs that are provided by the game or loader itself
BUILTIN_MOD_IDS = {
    "minecraft",
    "java",
    "fabricloader",
    "fabric-loader",
    "quilt_loader",
    "quilt-loader",
    "neoforge",
    "forge",
    "fml",
    "mixinextras",
    "fabric",
}

# Common mod ID -> Modrinth slug aliases
MOD_ID_ALIASES = {
    "fabric-api": "fabric-api",
    "fabric": "fabric-api",
    "fabric-language-kotlin": "fabric-language-kotlin",
    "cloth-config": "cloth-config",
    "cloth-config2": "cloth-config",
    "yet_another_config_lib_v3": "yacl",
    "architectury": "architectury-api",
    "geckolib": "geckolib",
    "curios": "curios",
    "trinkets": "trinkets",
    "owo": "owo-lib",
    "cardinal-components": "cardinal-components-api",
    "placeholder-api": "placeholder-api",
    "modmenu": "modmenu",
    "sodium": "sodium",
    "iris": "iris",
    "lithium": "lithium",
}


@dataclass(frozen=True)
class ModMetadata:
    """Parsed metadata from inside a mod .jar file."""

    mod: InstalledMod
    mod_id: str
    name: str
    version: str
    mc_constraint: str
    required_deps: Tuple[str, ...]
    embedded_ids: Tuple[str, ...] = ()


@dataclass
class ModScanReport:
    """Result of scanning a profile's mods/ folder."""

    total_enabled: int = 0
    duplicates: Dict[str, List[ModMetadata]] = field(default_factory=dict)
    missing_deps: Dict[str, List[str]] = field(default_factory=dict)  # missing_id -> [requiring mod names]
    version_mismatches: List[Tuple[ModMetadata, str]] = field(default_factory=list)  # (meta, reason)

    @property
    def issue_count(self) -> int:
        return len(self.duplicates) + len(self.missing_deps) + len(self.version_mismatches)


@dataclass(frozen=True)
class TunedJvm:
    """Recommended RAM and JVM GC flags based on hardware and mod count."""

    ram_mb: int
    jvm_args: str
    profile_label: str
    explanation: str


@dataclass(frozen=True)
class CrashAnalysis:
    """Plain-English diagnosis of a Minecraft / JVM crash."""

    title: str
    summary: str
    suggestion: str
    offending_mod_name: str = ""
    offending_jar: Optional[Path] = None


# ----------------------------------------------------------------------
# 1. Auto-Conflict & Dependency Resolver
# ----------------------------------------------------------------------


def _provided_ids(zf: zipfile.ZipFile, names: Set[str]) -> List[str]:
    """Return every mod id a jar declares: its own plus any it 'provides'."""
    ids: List[str] = []
    try:
        if "fabric.mod.json" in names:
            data = _load_lenient_json(zf.read("fabric.mod.json"))
            ids.append(str(data.get("id") or ""))
            ids.extend(str(p) for p in data.get("provides") or [])
        if "quilt.mod.json" in names:
            ql = _load_lenient_json(zf.read("quilt.mod.json")).get("quilt_loader") or {}
            ids.append(str(ql.get("id") or ""))
            ids.extend(str(p.get("id") if isinstance(p, dict) else p) for p in ql.get("provides") or [])
        for toml_name in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
            if toml_name in names:
                text = zf.read(toml_name).decode("utf-8", errors="replace")
                head = re.split(r"\[\[dependencies\.", text, maxsplit=1)[0]
                ids.extend(re.findall(r'^\s*modId\s*=\s*["\']([^"\']+)["\']', head, re.MULTILINE))
    except (ValueError, AttributeError, KeyError):
        pass
    return [i.strip().lower() for i in ids if i.strip()]


def _load_lenient_json(raw: bytes) -> Dict[str, Any]:
    """Parse mod JSON, allowing the raw newlines inside strings that mod loaders accept."""
    data = json.loads(raw.decode("utf-8-sig", errors="replace"), strict=False)
    return data if isinstance(data, dict) else {}


def _extract_embedded_ids(zf: zipfile.ZipFile, depth: int = 0) -> List[str]:
    """Read the ids of Jar-in-Jar mods bundled in a mod jar."""
    embedded: List[str] = []
    for name in zf.namelist():
        if not (name.startswith(("META-INF/jars/", "META-INF/jarjar/")) and name.endswith(".jar")):
            continue
        # e.g. fabric-api-base-0.4.42 -> fabric-api-base
        base = re.split(r"[-_+]\d", Path(name).stem.lower(), maxsplit=1)[0]
        if base:
            embedded.append(base)
        try:
            with zipfile.ZipFile(io.BytesIO(zf.read(name))) as inner:
                embedded.extend(_provided_ids(inner, set(inner.namelist())))
                if depth < 2:
                    embedded.extend(_extract_embedded_ids(inner, depth + 1))
        except (zipfile.BadZipFile, OSError):
            continue
    return embedded


_METADATA_CACHE: Dict[Tuple[str, int, int, str], Optional[ModMetadata]] = {}


def parse_mod_metadata(mod: InstalledMod, loader: str = "") -> Optional[ModMetadata]:
    """
    Extract mod ID, version, MC constraint, and required dependencies from a mod .jar (cached).
    Universal jars describe themselves once per loader, so `loader` picks which one counts.
    """
    try:
        st = mod.path.stat()
    except OSError:
        return None
    key = (str(mod.path), st.st_size, st.st_mtime_ns, loader)
    if key not in _METADATA_CACHE:
        _METADATA_CACHE[key] = _parse_mod_metadata(mod, loader)
    return _METADATA_CACHE[key]


def _container_ids(path: Path) -> Set[str]:
    """Ids of the mods inside a jar that only wraps other mods and describes none itself."""
    try:
        with zipfile.ZipFile(path) as zf:
            return set(_extract_embedded_ids(zf))
    except (OSError, zipfile.BadZipFile):
        return set()


def _join_alternatives(raw: Any) -> str:
    """Flatten a version constraint; a list means 'any of these'."""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        return " || ".join(str(x) for x in raw if isinstance(x, str))
    return ""


def _parse_mod_metadata(mod: InstalledMod, loader: str) -> Optional[ModMetadata]:
    try:
        with zipfile.ZipFile(mod.path, "r") as zf:
            names = set(zf.namelist())
            embedded = tuple(sorted({*_extract_embedded_ids(zf), *_provided_ids(zf, names)}))
            toml_order = ["META-INF/neoforge.mods.toml", "META-INF/mods.toml"]
            if loader == "forge":
                toml_order.reverse()
            if loader in ("forge", "neoforge") and any(t in names for t in toml_order):
                names -= {"fabric.mod.json", "quilt.mod.json"}
            elif loader == "quilt" and "quilt.mod.json" in names:
                names.discard("fabric.mod.json")

            if "fabric.mod.json" in names:
                data = _load_lenient_json(zf.read("fabric.mod.json"))
                mid = str(data.get("id") or "").strip().lower()
                if not mid:
                    return None
                name = str(data.get("name") or mid)
                ver = str(data.get("version") or "")
                depends = data.get("depends") or {}
                mc_c = ""
                req_deps: List[str] = []
                if isinstance(depends, dict):
                    mc_c = _join_alternatives(depends.get("minecraft"))
                    for dep_id in depends:
                        dep_l = str(dep_id).strip().lower()
                        if dep_l == "fabric" or re.fullmatch(r"fabric-(api|.+-(v\d+|api|base))", dep_l):
                            req_deps.append("fabric-api")  # "fabric" and Fabric API's own modules
                        elif dep_l and dep_l not in BUILTIN_MOD_IDS:
                            req_deps.append(dep_l)
                return ModMetadata(mod, mid, name, ver, mc_c, tuple(sorted(set(req_deps))), embedded)

            if "quilt.mod.json" in names:
                data = _load_lenient_json(zf.read("quilt.mod.json"))
                ql = data.get("quilt_loader") or {}
                mid = str(ql.get("id") or "").strip().lower()
                if not mid:
                    return None
                name = str(((ql.get("metadata") or {}).get("name")) or mid)
                ver = str(ql.get("version") or "")
                mc_c = ""
                req_deps = []
                for dep in ql.get("depends") or []:
                    if isinstance(dep, str):
                        dl = dep.lower()
                        if dl not in BUILTIN_MOD_IDS:
                            req_deps.append(dl)
                    elif isinstance(dep, dict) and not dep.get("optional", False):
                        dl = str(dep.get("id") or "").lower()
                        if dl == "minecraft":
                            mc_c = _join_alternatives(dep.get("versions"))
                        elif dl and dl not in BUILTIN_MOD_IDS:
                            req_deps.append(dl)
                return ModMetadata(mod, mid, name, ver, mc_c, tuple(sorted(set(req_deps))), embedded)

            for toml_name in toml_order:
                if toml_name in names:
                    text = zf.read(toml_name).decode("utf-8", errors="replace")
                    m_id = re.search(r'^\s*modId\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
                    if not m_id:
                        continue
                    mid = m_id.group(1).strip().lower()
                    m_name = re.search(r'^\s*displayName\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
                    m_ver = re.search(r'^\s*version\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
                    name = m_name.group(1).strip() if m_name else mid
                    ver = m_ver.group(1).strip() if m_ver else ""
                    mc_c = ""
                    req_deps = []
                    # Parse [[dependencies.<modId>]] blocks
                    for blk in re.split(r"\[\[dependencies\.[^\]]+\]\]", text)[1:]:
                        dm = re.search(r'modId\s*=\s*["\']([^"\']+)["\']', blk)
                        if not dm:
                            continue
                        dep_l = dm.group(1).strip().lower()
                        is_req = bool(
                            re.search(r'type\s*=\s*["\']required["\']', blk, re.IGNORECASE)
                            or re.search(r"mandatory\s*=\s*true", blk, re.IGNORECASE)
                        )
                        if dep_l == "minecraft":
                            vm = re.search(r'versionRange\s*=\s*["\']([^"\']+)["\']', blk)
                            if vm:
                                mc_c = vm.group(1).strip()
                        elif is_req and dep_l not in BUILTIN_MOD_IDS:
                            req_deps.append(dep_l)
                    return ModMetadata(mod, mid, name, ver, mc_c, tuple(sorted(set(req_deps))), embedded)
    except Exception:
        return None
    return None


def _version_key(text: str) -> Optional[Tuple[int, int, int]]:
    """Parse '1.21', '1.21.4' or '1.21-rc.1' into a comparable tuple. Snapshots return None."""
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?(?:[-+].*)?$", text.strip())
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


def _in_maven_range(target: Tuple[int, int, int], text: str) -> bool:
    """Check Forge/NeoForge ranges such as '[1.21,1.21.2)' or '[1.20.1]'. Unknown syntax passes."""
    ranges = re.findall(r"([\[(])([^\[\]()]*)([\])])", text)
    if not ranges:
        return True
    for left, body, right in ranges:
        if "," not in body:
            key = _version_key(body)
            if key is None or key == target:
                return True
            continue
        lo_s, hi_s = (part.strip() for part in body.split(",", 1))
        lo, hi = _version_key(lo_s), _version_key(hi_s)
        if (lo_s and lo is None) or (hi_s and hi is None):
            return True
        above = lo is None or target > lo or (left == "[" and target == lo)
        below = hi is None or target < hi or (right == "]" and target == hi)
        if above and below:
            return True
    return False


def _satisfies(target: Tuple[int, int, int], term: str) -> bool:
    """Check one Fabric/Quilt version term such as '>=1.21', '~1.21.1' or '1.21.x'."""
    wild = re.fullmatch(r"=?(\d+(?:\.\d+)*)\.[xX*]", term)
    if wild:
        parts = tuple(int(n) for n in wild.group(1).split("."))
        return target[: len(parts)] == parts
    m = re.fullmatch(r"(>=|<=|>|<|=|~|\^)?(.+)", term)
    key = _version_key(m.group(2)) if m else None
    if m is None or key is None:
        return True
    op = m.group(1) or "="
    if op == "~":
        return key <= target < (key[0], key[1] + 1, 0)
    if op == "^":
        return key <= target < (key[0] + 1, 0, 0)
    return {">=": target >= key, "<=": target <= key, ">": target > key, "<": target < key, "=": target == key}[op]


def _check_mc_mismatch(mc_version: str, constraint: str, loader: str = "") -> Optional[str]:
    """Return why a mod's Minecraft constraint rules out mc_version, or None if it fits (or is unclear)."""
    if loader == "neoforge" and mc_version == "1.21.1" and _check_mc_mismatch("1.21", constraint) is None:
        return None  # NeoForge itself lets 1.21 mods run on 1.21.1
    if re.search(r"-", mc_version):
        return None  # pre-releases and snapshots don't compare reliably
    target = _version_key(mc_version)
    text = constraint.strip()
    if target is None or not text or text == "*":
        return None
    if text[0] in "[(":
        ok = _in_maven_range(target, text)
    else:
        text = re.sub(r"(>=|<=|>|<|=|~|\^)\s+", r"\1", text)
        ok = any(all(_satisfies(target, term) for term in alt.split()) for alt in text.split("||"))
    return None if ok else f"Requires MC {constraint.strip()} (profile is {mc_version})"


def scan_mods_folder(mods_dir: Path, mc_version: str, loader: str) -> ModScanReport:
    """Scan enabled mods for duplicate IDs, missing required dependencies, and MC version mismatches."""
    report = ModScanReport()
    enabled_mods = [m for m in list_installed_mods(mods_dir) if m.enabled]
    report.total_enabled = len(enabled_mods)
    if not enabled_mods:
        return report

    metas: List[ModMetadata] = []
    by_id: Dict[str, List[ModMetadata]] = {}
    present_ids: Set[str] = set(BUILTIN_MOD_IDS)

    for m in enabled_mods:
        meta = parse_mod_metadata(m, loader)
        if meta is None:
            present_ids.update(_container_ids(m.path))
            continue
        metas.append(meta)
        present_ids.add(meta.mod_id)
        present_ids.update(meta.embedded_ids)
        by_id.setdefault(meta.mod_id, []).append(meta)

    for mid, items in by_id.items():
        if len(items) > 1:
            report.duplicates[mid] = items

    for meta in metas:
        for dep in meta.required_deps:
            if dep not in present_ids:
                report.missing_deps.setdefault(dep, []).append(meta.name)
        mismatch = _check_mc_mismatch(mc_version, meta.mc_constraint, loader)
        if mismatch:
            report.version_mismatches.append((meta, mismatch))

    return report


def auto_fix_mod_report(
    report: ModScanReport,
    mods_dir: Path,
    mc_version: str,
    loader: str,
    log: Optional[Callable[[str], None]] = None,
) -> Tuple[int, int, List[str]]:
    """
    One-click fix for ModScanReport:
    - Disables older duplicate jars (keeps newest mtime)
    - Installs missing required dependencies via Modrinth (with CurseForge fallback)
    Returns (duplicates_disabled, deps_installed, notes).
    """
    dups_fixed = 0
    deps_fixed = 0
    notes: List[str] = []

    for mid, items in report.duplicates.items():
        ordered = sorted(items, key=lambda x: (x.mod.path.stat().st_mtime, x.mod.size_bytes), reverse=True)
        for older in ordered[1:]:
            if older.mod.path.is_file():
                toggle_mod(older.mod.path)
                dups_fixed += 1
                msg = f"Disabled duplicate '{older.mod.filename}' (kept '{ordered[0].mod.filename}')"
                notes.append(msg)
                if log:
                    log(msg)

    if loader in SUPPORTED_MOD_LOADERS:
        for dep_id in sorted(report.missing_deps.keys()):
            slug = MOD_ID_ALIASES.get(dep_id, dep_id)
            installed = False
            # 1. Try Modrinth direct slug/ID
            try:
                install_modrinth_mod(slug, mods_dir, mc_version, loader, resolve_deps=True, log=log)
                installed = True
            except Exception:
                # 2. Try Modrinth search
                try:
                    res = search_modrinth_paged(dep_id, mc_version, loader, page=1, page_size=3)
                    if res.hits:
                        install_modrinth_mod(res.hits[0].project_id, mods_dir, mc_version, loader, resolve_deps=True, log=log)
                        installed = True
                except Exception:
                    pass
            # 3. Fallback to CurseForge search
            if not installed:
                try:
                    cf_res = search_curseforge_paged(dep_id, mc_version, loader, page=1, page_size=3)
                    if cf_res.hits:
                        install_curseforge_mod(cf_res.hits[0].project_id, mods_dir, mc_version, loader, resolve_deps=True, log=log)
                        installed = True
                except Exception:
                    pass

            if installed:
                deps_fixed += 1
                notes.append(f"Installed missing dependency '{dep_id}'")
            else:
                notes.append(f"Could not auto-find dependency '{dep_id}' for MC {mc_version} ({loader})")

    return dups_fixed, deps_fixed, notes


# ----------------------------------------------------------------------
# 2. Dynamic RAM & JVM Flag Tuner
# ----------------------------------------------------------------------


# Measured with 1 GB of long-lived things in 2 GB on 4 cores, the longest pause in 6 runs was 219 ms with the old flags and 47 ms with these,
# which also take 300 MB less. ZGC had 21 ms, but wants more memory than a small computer has to spare
G1_FLAGS = "-XX:+UseG1GC -XX:MaxGCPauseMillis=40 -XX:+UnlockExperimentalVMOptions -XX:G1NewSizePercent=2 -XX:G1MaxNewSizePercent=20"
_OLD_G1 = (
    "-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=200 -XX:+UnlockExperimentalVMOptions -XX:+DisableExplicitGC "
    "-XX:+AlwaysPreTouch -XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 -XX:G1HeapRegionSize=8M -XX:G1ReservePercent=20 "
    "-XX:InitiatingHeapOccupancyPercent=15",
    "-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=200 -XX:+UnlockExperimentalVMOptions -XX:+DisableExplicitGC "
    "-XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 -XX:G1HeapRegionSize=8M",
)


def without_old_advice(jvm_args: str) -> str:
    """Auto-Tune of launchers before 1.23 made the game stand still for a moment. Whatever players wrote themselves stays."""
    flags = jvm_args.split()
    for old in _OLD_G1:
        if set(old.split()) <= set(flags):
            return " ".join([G1_FLAGS, *(flag for flag in flags if flag not in old.split())])
    return jvm_args


def tune_jvm_for_profile(
    total_ram_mb: int,
    mod_count: int,
    java_major: int = 21,
    arch: str = "arm64",
) -> TunedJvm:
    """Calculate optimal -Xmx RAM and GC flags based on hardware RAM, mod count, and Java version."""
    # Reserve safe OS/GPU memory on Raspberry Pi / Linux
    if total_ram_mb <= 1200:
        max_safe = 768
    elif total_ram_mb <= 2200:
        max_safe = 1152
    elif total_ram_mb <= 4300:
        max_safe = 2560
    else:
        max_safe = min(6144, total_ram_mb - 2048)

    flags = G1_FLAGS
    if mod_count <= 15:
        want_ram = 1536 if total_ram_mb > 2200 else 1024
        label = "Short pauses (Light)"
    elif mod_count <= 90:
        want_ram = 3072 if total_ram_mb > 4300 else 2048
        label = "Short pauses (Modded)"
    else:
        want_ram = 4096 if total_ram_mb >= 7000 else 3072
        label = "Short pauses (Heavy Modpack)"
        if java_major >= 21 and total_ram_mb >= 12000:
            label = "Generational ZGC (Heavy Modpack)"
            flags = "-XX:+UseZGC" + ("" if java_major >= 24 else " -XX:+ZGenerational")

    ram_mb = max(512, min(max_safe, want_ram))
    ram_mb = int(round(ram_mb / 128.0) * 128)
    explanation = (
        f"Tuned for {total_ram_mb // 1024} GB RAM ({arch}), {mod_count} enabled mod(s), Java {java_major}: "
        f"{ram_mb} MB heap with {label}."
    )
    return TunedJvm(ram_mb=ram_mb, jvm_args=flags, profile_label=label, explanation=explanation)


# ----------------------------------------------------------------------
# 3. Interactive Crash Log Translator
# ----------------------------------------------------------------------


def _match_mod_to_jar(mod_hint: str, mods_dir: Optional[Path]) -> Optional[Path]:
    """Map a suspected mod ID/name from a crash report to an enabled .jar file in mods_dir."""
    if not mod_hint or not mods_dir or not mods_dir.is_dir():
        return None
    token = re.sub(r"[^a-z0-9]+", "", mod_hint.lower())
    if len(token) < 3 or token in BUILTIN_MOD_IDS:
        return None
    for m in list_installed_mods(mods_dir):
        if not m.enabled:
            continue
        meta = parse_mod_metadata(m)
        if meta:
            if re.sub(r"[^a-z0-9]+", "", meta.mod_id.lower()) == token:
                return m.path
            if re.sub(r"[^a-z0-9]+", "", meta.name.lower()) == token:
                return m.path
        if token in re.sub(r"[^a-z0-9]+", "", m.display_name.lower()):
            return m.path
    return None


def analyze_crash_text(text: str, mods_dir: Optional[Path] = None) -> CrashAnalysis:
    """Translate raw Minecraft crash reports, hs_err_pid logs, or stack traces into plain English."""
    if not text or not text.strip():
        return CrashAnalysis(
            title="No Crash Details Found",
            summary="No crash log text was available to analyze.",
            suggestion="Check the Console output or open the latest file in crash-reports/.",
        )

    # 0. The JVM refused to start
    m_cls = re.search(r"class file version (\d+)", text)
    if "UnsupportedClassVersionError" in text:
        need = f"Java {int(m_cls.group(1)) - 44}" if m_cls else "a newer Java"
        return CrashAnalysis(
            title="Wrong Java Version",
            summary=f"Minecraft or one of your mods needs {need} or newer.",
            suggestion="Set Java Runtime to 'Auto-select' in the Play tab, or use 'Install Java…' to add the right version.",
        )
    if "Could not reserve enough space" in text or "Initial heap size set to a larger value" in text:
        return CrashAnalysis(
            title="Memory Setting Too High",
            summary="Java could not reserve the amount of memory this profile asks for.",
            suggestion="Lower Memory Allocation (-Xmx) in the Play tab, or click 'Auto-Tune'.",
        )
    if "Could not create the Java Virtual Machine" in text or "Unrecognized VM option" in text:
        m_opt = re.search(r"(?:Unrecognized (?:VM )?option:?|Invalid maximum heap size:?|Error:)\s*(.+)", text)
        return CrashAnalysis(
            title="Invalid Java Settings",
            summary=f"Java rejected the launch options{': ' + m_opt.group(1).strip() if m_opt else '.'}",
            suggestion="Fix or clear 'Extra JVM Flags' in the Play tab, or click 'Auto-Tune'.",
        )
    if "No space left on device" in text:
        return CrashAnalysis(
            title="Disk Full",
            summary="Your SD card or drive has no free space left.",
            suggestion="Free some space. Settings > Storage shows what the launcher is using.",
        )
    if "unable to create native thread" in text:
        return CrashAnalysis(
            title="System Out of Resources",
            summary="The system refused to give Minecraft another thread, usually because memory is used up outside Java.",
            suggestion="Close other apps and lower Memory Allocation (-Xmx) so the system keeps some RAM.",
        )
    if re.search(r"GLFW error 6554[2-7]|Failed to create (?:the GLFW )?window|does not appear to support OpenGL", text, re.IGNORECASE):
        return CrashAnalysis(
            title="Graphics Driver Can't Open the Game",
            summary="The game window could not be created with the OpenGL version Minecraft asked for.",
            suggestion="Turn on 'Mesa OpenGL 4.5 Override' in the Play tab and make sure your Mesa drivers are up to date.",
        )

    # 1. Out of Memory
    if "OutOfMemoryError" in text:
        return CrashAnalysis(
            title="Out of Memory (RAM Exhausted)",
            summary="Minecraft ran out of allocated Java heap memory while loading or playing.",
            suggestion="Use 'Auto-Tune RAM & JVM' or increase Memory Allocation (-Xmx) in the Play tab.",
        )

    # 2. Native / GPU / hs_err_pid crash
    if "A fatal error has been detected by the Java Runtime Environment" in text or "SIGSEGV" in text or "SIGILL" in text:
        if "SIGILL" in text or "SHA2.implCompress" in text:
            return CrashAnalysis(
                title="JVM JIT / Emulation Crash (SIGILL / SIGSEGV)",
                summary="HotSpot JIT emitted an unsupported x86 CPU instruction or patched code while running under Box64/FEX-Emu.",
                suggestion="Ensure Box64 JIT-safe flags (-XX:UseAVX=0 -XX:-UseSHA) are active, or switch to Native ARM64 if no x86-only mods are required.",
            )
        return CrashAnalysis(
            title="Native Graphics / JVM Crash (SIGSEGV)",
            summary="A native library (usually OpenGL/Mesa graphics drivers or a shader/rendering mod) crashed outside Java.",
            suggestion="Try disabling shader packs or toggling 'Mesa OpenGL 4.5 Override' in the Play tab.",
        )

    if "UnsatisfiedLinkError" in text or "Failed to locate library:" in text:
        return CrashAnalysis(
            title="Missing Native Library (LWJGL)",
            summary="Minecraft could not load a native shared library for this computer's processor.",
            suggestion="Ensure the version is reinstalled cleanly and that Java is made for this processor.",
        )

    # 3. Fabric/Modrinth "Suspected Mods:" or Mixin error
    offending_name = ""
    offending_jar: Optional[Path] = None

    m_susp = re.search(r"Suspected Mods?:\s*(.+)", text)
    if m_susp:
        # e.g. "Suspected Mods: Sodium (sodium), Fabric Loader (fabricloader)"
        for part in m_susp.group(1).split(","):
            pm = re.search(r"\(([^)]+)\)", part)
            cand_id = pm.group(1).strip() if pm else part.strip()
            if cand_id.lower() not in BUILTIN_MOD_IDS and cand_id.lower() != "none":
                jar = _match_mod_to_jar(cand_id, mods_dir)
                offending_name = part.strip()
                offending_jar = jar
                if jar:
                    break

    # Check Mixin culprit: "from mod <id>" or "mixin.<id>.json"
    if not offending_jar:
        m_mod = re.search(r"from mod ([a-zA-Z0-9_\-]+)", text)
        if m_mod:
            cid = m_mod.group(1)
            if cid.lower() not in BUILTIN_MOD_IDS:
                offending_name = cid
                offending_jar = _match_mod_to_jar(cid, mods_dir)

    if not offending_jar:
        m_mix = re.search(r"([a-zA-Z0-9_\-]+)\.mixins?\.json", text)
        if m_mix:
            cid = m_mix.group(1)
            if cid.lower() not in BUILTIN_MOD_IDS:
                offending_name = cid
                offending_jar = _match_mod_to_jar(cid, mods_dir)

    # Check Fabric missing dependency error
    m_req = re.search(r"Mod '([^']+)' \(([^)]+)\)[^\n]*requires[^\n]*mod '([^']+)'", text, re.IGNORECASE)
    if m_req:
        req_by, req_id, missing = m_req.group(1), m_req.group(2), m_req.group(3)
        jar = _match_mod_to_jar(req_id, mods_dir)
        return CrashAnalysis(
            title=f"Missing Dependency: {missing}",
            summary=f"The mod '{req_by}' requires '{missing}', which is not installed.",
            suggestion=f"Install '{missing}' in the Mods tab (or click 'Scan & Fix'), or disable '{req_by}'.",
            offending_mod_name=req_by,
            offending_jar=jar,
        )

    if "Mixin" in text and ("MixinApplyError" in text or "MixinTransformerError" in text or "InvalidMixinException" in text):
        who = f"'{offending_name}'" if offending_name else "one of your installed mods"
        return CrashAnalysis(
            title=f"Mod Mixin Conflict ({offending_name or 'Unknown Mod'})",
            summary=f"A mod ({who}) failed to patch Minecraft's code — usually caused by an incompatible Minecraft version or two mods editing the same feature.",
            suggestion="Disable the offending mod below or update your mods in the Mods tab.",
            offending_mod_name=offending_name,
            offending_jar=offending_jar,
        )

    if offending_jar or offending_name:
        return CrashAnalysis(
            title=f"Crash Caused by {offending_name}",
            summary=f"The crash report points to '{offending_name}' as the suspected cause.",
            suggestion="Try disabling this mod below and relaunching Minecraft.",
            offending_mod_name=offending_name,
            offending_jar=offending_jar,
        )

    m_desc = re.search(r"Description:\s*(.+)", text)
    desc = m_desc.group(1).strip() if m_desc else "Minecraft exited unexpectedly."
    return CrashAnalysis(
        title="Minecraft Crash Detected",
        summary=desc,
        suggestion="Check the Console log or run 'Scan & Fix' in the Mods tab to catch incompatible mods.",
    )
