"""Local mod management, icon extraction, Modrinth & CurseForge search/install/update."""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .. import USER_AGENT
from ..core.config import write_text_atomic
from ..game.mojang import download_file, fetch_json, sha1_file
from ..core.system import IS_WINDOWS

MODRINTH_API = "https://api.modrinth.com/v2"
CURSEFORGE_API = "https://api.curse.tools/v1/cf"
SUPPORTED_MOD_LOADERS = ("fabric", "quilt", "neoforge", "forge")
CURSEFORGE_LOADER_IDS: Dict[str, int] = {
    "forge": 1,
    "fabric": 4,
    "quilt": 5,
    "neoforge": 6,
}

# Curated FPS & memory optimization mods for Raspberry Pi
PI_PERFORMANCE_SLUGS = [
    "fabric-api",
    "sodium",
    "lithium",
    "ferrite-core",
    "immediatelyfast",
    "entityculling",
    "modmenu",
]


@dataclass(frozen=True)
class InstalledMod:
    """Represents a .jar or .jar.disabled mod file in an instance's mods/ folder."""

    filename: str
    path: Path
    enabled: bool
    size_bytes: int

    @property
    def display_name(self) -> str:
        if self.filename.endswith(".jar.disabled"):
            return self.filename[: -len(".jar.disabled")]
        if self.filename.endswith(".jar"):
            return self.filename[: -len(".jar")]
        return self.filename


@dataclass(frozen=True)
class ModSearchHit:
    """Unified search result item from Modrinth or CurseForge."""

    source: str  # "modrinth" | "curseforge"
    project_id: str
    slug: str
    title: str
    description: str
    downloads: int
    author: str
    icon_url: str = ""


# Backward-compatible alias
ModrinthHit = ModSearchHit


@dataclass(frozen=True)
class ModSearchResult:
    """Paginated mod search results."""

    hits: List[ModSearchHit]
    total_hits: int
    page: int
    page_size: int

    @property
    def total_pages(self) -> int:
        if self.total_hits <= 0 or self.page_size <= 0:
            return 1
        return max(1, math.ceil(self.total_hits / self.page_size))


@dataclass(frozen=True)
class ModUpdateInfo:
    """Represents an available Modrinth update for an installed mod file."""

    mod: InstalledMod
    project_id: str
    new_version_id: str
    new_version_number: str
    new_filename: str
    download_url: str
    new_sha1: Optional[str]


def _post_json(url: str, payload: Dict[str, Any], timeout: int = 15) -> Any:
    """Send a JSON POST request and parse the JSON response."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _loaders_for_query(loader: str) -> List[str]:
    """Return Modrinth loader list (Quilt can fall back to Fabric mods)."""
    if loader == "quilt":
        return ["quilt", "fabric"]
    return [loader]


def _pick_icon_from_value(val: Any) -> Optional[str]:
    if isinstance(val, str) and val.strip():
        return val.strip().lstrip("/")
    if isinstance(val, dict) and val:
        # Prefer largest numeric size key if available
        best_key = None
        best_num = -1
        for k in val:
            try:
                num = int(str(k))
            except ValueError:
                num = 0
            if num >= best_num:
                best_num = num
                best_key = k
        chosen = val[best_key] if best_key is not None else next(iter(val.values()))
        if isinstance(chosen, str) and chosen.strip():
            return chosen.strip().lstrip("/")
    return None


def extract_mod_icon(mod_path: Path, cache_dir: Optional[Path] = None) -> Optional[Path]:
    """
    Extract a mod's icon image (.png/.jpg/.webp) from inside its .jar archive.
    Supports Fabric (fabric.mod.json), Quilt (quilt.mod.json), NeoForge/Forge (mods.toml),
    and common fallback icon paths. Returns cached icon Path or None.
    """
    if not mod_path.is_file():
        return None

    try:
        st = mod_path.stat()
    except OSError:
        return None

    out_dir = (cache_dir / "mod_icons") if cache_dir else (mod_path.parent / ".icon_cache")
    key = hashlib.sha1(f"{mod_path.name}:{st.st_size}:{st.st_mtime_ns}".encode("utf-8")).hexdigest()[:16]
    no_icon_marker = out_dir / f"{key}.none"
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cached = out_dir / f"{key}{ext}"
        if cached.is_file():
            return cached
    if no_icon_marker.is_file():
        return None

    try:
        with zipfile.ZipFile(mod_path, "r") as zf:
            names = zf.namelist()
            name_set = set(names)
            candidates: List[str] = []

            # 1. Fabric
            if "fabric.mod.json" in name_set:
                try:
                    data = json.loads(zf.read("fabric.mod.json").decode("utf-8", errors="replace"))
                    ic = _pick_icon_from_value(data.get("icon"))
                    if ic:
                        candidates.append(ic)
                except Exception:
                    pass

            # 2. Quilt
            if "quilt.mod.json" in name_set:
                try:
                    data = json.loads(zf.read("quilt.mod.json").decode("utf-8", errors="replace"))
                    meta = (data.get("quilt_loader") or {}).get("metadata") or {}
                    ic = _pick_icon_from_value(meta.get("icon"))
                    if ic:
                        candidates.append(ic)
                except Exception:
                    pass

            # 3. NeoForge / Forge TOML
            for toml_name in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if toml_name in name_set:
                    try:
                        text = zf.read(toml_name).decode("utf-8", errors="replace")
                        for m in re.finditer(r'logoFile\s*=\s*["\']([^"\']+)["\']', text):
                            candidates.append(m.group(1).strip().lstrip("/"))
                    except Exception:
                        pass

            # 4. Common fallbacks
            candidates.extend(["icon.png", "logo.png", "pack.png"])
            for n in names:
                low = n.lower()
                if low.startswith("assets/") and (low.endswith("/icon.png") or low.endswith("/logo.png")):
                    candidates.append(n)

            for cand in candidates:
                if cand not in name_set:
                    continue
                low = cand.lower()
                ext = ".png"
                for known in (".png", ".jpg", ".jpeg", ".webp"):
                    if low.endswith(known):
                        ext = known
                        break
                raw = zf.read(cand)
                if len(raw) < 16:
                    continue
                out_dir.mkdir(parents=True, exist_ok=True)
                dest = out_dir / f"{key}{ext}"
                dest.write_bytes(raw)
                return dest
    except (zipfile.BadZipFile, OSError):
        return None

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        no_icon_marker.touch()
    except OSError:
        pass
    return None


def fetch_remote_icon(url: str, cache_dir: Path, timeout: int = 8) -> Optional[Path]:
    """Download and cache a remote mod icon from Modrinth/CurseForge."""
    if not url or not url.startswith(("http://", "https://")):
        return None
    out_dir = cache_dir / "browser_icons"
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cached = out_dir / f"{key}{ext}"
        if cached.is_file():
            return cached

    parsed_path = urllib.parse.urlparse(url).path.lower()
    ext = ".png"
    for known in (".png", ".jpg", ".jpeg", ".webp"):
        if parsed_path.endswith(known):
            ext = known
            break

    dest = out_dir / f"{key}{ext}"
    try:
        download_file(url, dest, timeout=timeout)
        return dest if dest.is_file() else None
    except Exception:
        return None


def _normalize_mod_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _load_source_index(mods_dir: Path) -> Dict[str, Dict[str, str]]:
    """Read the 'source:project_id' -> {filename, slug} index of launcher-installed mods."""
    try:
        data = json.loads((mods_dir / ".installed_sources.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _save_source_index(mods_dir: Path, data: Dict[str, Dict[str, str]]) -> None:
    try:
        write_text_atomic(mods_dir / ".installed_sources.json", json.dumps(data, indent=2))
    except OSError:
        pass


def _record_installed_source(
    mods_dir: Path,
    source: str,
    project_id: str,
    filename: str,
    slug: str = "",
) -> None:
    """Record installed Modrinth/CurseForge project_id -> filename for fast 'Installed' checks."""
    data = _load_source_index(mods_dir)
    data[f"{source}:{project_id}"] = {"filename": filename, "slug": slug}
    _save_source_index(mods_dir, data)


def safe_filename(name: str) -> str:
    """Reduce a filename from a remote API to its last component so it can't leave the target folder."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if base in ("", ".", "..") or (IS_WINDOWS and ":" in base):  # "C:x" is another drive
        raise ValueError(f"Unsafe file name from server: {name!r}")
    return base


def _tracked_file(mods_dir: Path, key: str) -> Optional[Path]:
    """Return the on-disk file recorded for a source key, whether enabled or disabled."""
    fname = str(_load_source_index(mods_dir).get(key, {}).get("filename") or "")
    if not fname or "/" in fname:
        return None
    for cand in (mods_dir / fname, mods_dir / f"{fname}.disabled"):
        if cand.is_file():
            return cand
    return None


def _primary_mod_id(path: Path) -> str:
    from ..game.diagnostics import parse_mod_metadata  # diagnostics imports this module

    meta = parse_mod_metadata(InstalledMod(path.name, path, True, path.stat().st_size))
    return meta.mod_id if meta else ""


def _finish_install(
    mods_dir: Path,
    key: str,
    dest: Path,
    slug: str,
    is_dependency: bool,
    was_present: bool,
    log: Optional[Callable[[str], None]],
) -> Path:
    """Record a new jar and clear out older copies, since two versions of one mod stop the game loading."""
    source, project_id = key.split(":", 1)
    previous = _tracked_file(mods_dir, key)
    disabled_twin = dest.with_name(dest.name + ".disabled")
    for old in {p for p in (previous, disabled_twin) if p is not None and p != dest}:
        if old.is_file():
            old.unlink()
            if log and old != disabled_twin:
                log(f"Replaced {old.name}")

    mod_id = _primary_mod_id(dest)
    if mod_id:
        twins = [m for m in list_installed_mods(mods_dir) if m.enabled and m.path != dest and _primary_mod_id(m.path) == mod_id]
        if twins and is_dependency and not was_present:
            # A copy the user added by hand already satisfies this dependency
            dest.unlink(missing_ok=True)
            if log:
                log(f"Kept existing {twins[0].filename} for dependency '{mod_id}'")
            return twins[0].path
        for twin in twins:
            toggle_mod(twin.path)
            if log:
                log(f"Disabled older copy {twin.filename}")

    _record_installed_source(mods_dir, source, project_id, dest.name, slug=slug)
    return dest


_JAR_IDS_CACHE: Dict[Tuple[str, int, int], Set[str]] = {}


def _read_jar_mod_ids(mod_path: Path) -> Set[str]:
    """Read mod IDs/names from inside a mod jar for matching against browser results (cached)."""
    try:
        st = mod_path.stat()
    except OSError:
        return set()
    key = (str(mod_path).removesuffix(".disabled"), st.st_size, st.st_mtime_ns)
    if key not in _JAR_IDS_CACHE:
        _JAR_IDS_CACHE[key] = _scan_jar_mod_ids(mod_path)
    return _JAR_IDS_CACHE[key]


def _scan_jar_mod_ids(mod_path: Path) -> Set[str]:
    ids: Set[str] = set()
    try:
        with zipfile.ZipFile(mod_path, "r") as zf:
            names = set(zf.namelist())
            if "fabric.mod.json" in names:
                d = json.loads(zf.read("fabric.mod.json").decode("utf-8", errors="replace"))
                for k in ("id", "name"):
                    if isinstance(d.get(k), str) and d[k].strip():
                        ids.add(_normalize_mod_token(d[k]))
            if "quilt.mod.json" in names:
                d = json.loads(zf.read("quilt.mod.json").decode("utf-8", errors="replace"))
                ql = d.get("quilt_loader") or {}
                if isinstance(ql.get("id"), str):
                    ids.add(_normalize_mod_token(ql["id"]))
                meta_name = (ql.get("metadata") or {}).get("name")
                if isinstance(meta_name, str):
                    ids.add(_normalize_mod_token(meta_name))
            for toml_name in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if toml_name in names:
                    text = zf.read(toml_name).decode("utf-8", errors="replace")
                    for m in re.finditer(r'(?:modId|displayName)\s*=\s*["\']([^"\']+)["\']', text):
                        ids.add(_normalize_mod_token(m.group(1)))
    except Exception:
        pass
    return {i for i in ids if len(i) >= 3}


def get_installed_mod_identifiers(mods_dir: Path) -> Tuple[Set[str], Set[str]]:
    """
    Return (installed_source_keys, installed_mod_tokens) for mods currently in mods_dir.
    installed_source_keys contains strings like 'modrinth:AANobbMI' or 'curseforge:12345'.
    """
    installed = list_installed_mods(mods_dir)
    present_bases = {m.display_name.lower() for m in installed}
    source_keys: Set[str] = set()
    tokens: Set[str] = set()

    for key, info in _load_source_index(mods_dir).items():
        base = str(info.get("filename") or "").lower().removesuffix(".jar")
        if base and base in present_bases:
            source_keys.add(key)
            if info.get("slug"):
                tokens.add(_normalize_mod_token(str(info["slug"])))

    for m in installed:
        tokens.update(_read_jar_mod_ids(m.path))
        # Also match filename prefix before version numbers (e.g. sodium-fabric-0.6.13 -> sodiumfabric / sodium)
        stem = re.split(r"[-_+]\d", m.display_name, maxsplit=1)[0]
        norm_stem = _normalize_mod_token(stem)
        if len(norm_stem) >= 3:
            tokens.add(norm_stem)

    return source_keys, tokens


def is_mod_hit_installed(
    hit: ModSearchHit,
    mods_dir: Path,
    identifiers: Optional[Tuple[Set[str], Set[str]]] = None,
) -> bool:
    """Return True if a ModSearchHit appears to already be installed in mods_dir."""
    source_keys, tokens = identifiers if identifiers is not None else get_installed_mod_identifiers(mods_dir)
    if f"{hit.source}:{hit.project_id}" in source_keys:
        return True
    slug_tok = _normalize_mod_token(hit.slug)
    title_tok = _normalize_mod_token(hit.title)
    return (len(slug_tok) >= 3 and slug_tok in tokens) or (len(title_tok) >= 3 and title_tok in tokens)


def list_installed_mods(mods_dir: Path) -> List[InstalledMod]:
    """List enabled (.jar) and disabled (.jar.disabled) mods sorted by name."""
    if not mods_dir.is_dir():
        return []
    mods: List[InstalledMod] = []
    for entry in sorted(mods_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_file():
            continue
        if entry.name.endswith(".jar"):
            mods.append(InstalledMod(entry.name, entry, True, entry.stat().st_size))
        elif entry.name.endswith(".jar.disabled"):
            mods.append(InstalledMod(entry.name, entry, False, entry.stat().st_size))
    return mods


def toggle_mod(mod_path: Path) -> Path:
    """Toggle a mod between .jar and .jar.disabled."""
    if mod_path.name.endswith(".jar.disabled"):
        target = mod_path.with_name(mod_path.name[: -len(".disabled")])
    elif mod_path.name.endswith(".jar"):
        target = mod_path.with_name(mod_path.name + ".disabled")
    else:
        raise ValueError(f"Unsupported mod filename: {mod_path.name}")
    mod_path.replace(target)
    return target


def delete_mod(mod_path: Path) -> None:
    """Delete a mod file from disk."""
    mod_path.unlink(missing_ok=True)


def add_local_mod(src_jar: Path, mods_dir: Path) -> Path:
    """Copy a local .jar mod file into mods_dir."""
    if not src_jar.is_file() or not src_jar.name.endswith(".jar"):
        raise ValueError("Please select a valid .jar file.")
    mods_dir.mkdir(parents=True, exist_ok=True)
    dest = mods_dir / src_jar.name
    if not (dest.exists() and dest.samefile(src_jar)):
        shutil.copy2(src_jar, dest)
    return dest


# ----------------------------------------------------------------------
# Modrinth search & install
# ----------------------------------------------------------------------


def search_modrinth_paged(
    query: str,
    mc_version: str,
    loader: str = "fabric",
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "relevance",
    category: str = "",
) -> ModSearchResult:
    """Search Modrinth v2 with page/offset pagination, sort, and optional category filter."""
    page = max(1, page)
    page_size = max(1, min(100, page_size))
    offset = (page - 1) * page_size

    facets: List[List[str]] = [["project_type:mod"]]
    if mc_version:
        facets.append([f"versions:{mc_version}"])
    if loader in SUPPORTED_MOD_LOADERS:
        facets.append([f"categories:{ldr}" for ldr in _loaders_for_query(loader)])
    if category and category != "all":
        facets.append([f"categories:{category}"])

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


def search_modrinth(
    query: str,
    mc_version: str,
    loader: str = "fabric",
    limit: int = 20,
) -> List[ModSearchHit]:
    """Search Modrinth v2 for mods matching Minecraft version and loader."""
    return search_modrinth_paged(query, mc_version, loader=loader, page=1, page_size=limit).hits


def _pick_best_version(versions: List[Dict[str, object]]) -> Optional[Dict[str, object]]:
    """Prefer release > beta > alpha while preserving newest-first ordering."""
    if not versions:
        return None
    for vtype in ("release", "beta", "alpha"):
        for v in versions:
            if v.get("version_type") == vtype:
                return v
    return versions[0]


def install_modrinth_mod(
    project_id_or_slug: str,
    mods_dir: Path,
    mc_version: str,
    loader: str = "fabric",
    resolve_deps: bool = True,
    log: Optional[Callable[[str], None]] = None,
    _visited: Optional[Set[str]] = None,
    _is_dependency: bool = False,
) -> List[Path]:
    """
    Download a Modrinth mod (and required dependencies) compatible with mc_version + loader.
    Returns list of downloaded/verified .jar paths.
    """
    if loader not in SUPPORTED_MOD_LOADERS:
        raise ValueError(f"Mods require a modloader (Fabric/Quilt/NeoForge), got '{loader}'.")

    visited = _visited if _visited is not None else set()
    if project_id_or_slug in visited:
        return []
    visited.add(project_id_or_slug)

    mods_dir.mkdir(parents=True, exist_ok=True)
    loaders_param = _loaders_for_query(loader)

    params = urllib.parse.urlencode(
        {
            "loaders": json.dumps(loaders_param),
            "game_versions": json.dumps([mc_version]),
        }
    )
    versions = fetch_json(
        f"{MODRINTH_API}/project/{urllib.parse.quote(project_id_or_slug)}/version?{params}",
        timeout=15,
    )
    chosen = _pick_best_version(versions)
    if not chosen:
        raise RuntimeError(
            f"No {loader} build found on Modrinth for '{project_id_or_slug}' on MC {mc_version}."
        )

    files = chosen.get("files") or []
    primary = next((f for f in files if f.get("primary")), files[0] if files else None)
    if not primary:
        raise RuntimeError(f"Modrinth version for '{project_id_or_slug}' has no downloadable files.")

    filename = safe_filename(str(primary["filename"]))
    dest = mods_dir / filename
    was_present = dest.is_file()
    sha1 = (primary.get("hashes") or {}).get("sha1")

    if log:
        log(f"Downloading {filename}...")
    download_file(str(primary["url"]), dest, expected_sha1=sha1)
    project_id = str(chosen.get("project_id") or project_id_or_slug)
    visited.add(project_id)
    dest = _finish_install(
        mods_dir, f"modrinth:{project_id}", dest, str(project_id_or_slug), _is_dependency, was_present, log
    )
    installed_paths = [dest]

    if resolve_deps:
        for dep in chosen.get("dependencies") or []:
            if dep.get("dependency_type") != "required":
                continue
            dep_pid = dep.get("project_id")
            if not dep_pid or dep_pid in visited:
                continue
            present = _tracked_file(mods_dir, f"modrinth:{dep_pid}")
            if present is not None and present.name.endswith(".jar"):
                continue  # already installed; updating it is a separate choice
            try:
                installed_paths.extend(
                    install_modrinth_mod(
                        str(dep_pid),
                        mods_dir=mods_dir,
                        mc_version=mc_version,
                        loader=loader,
                        resolve_deps=True,
                        log=log,
                        _visited=visited,
                        _is_dependency=True,
                    )
                )
            except Exception as exc:
                if log:
                    log(f"Warning: could not auto-install dependency {dep_pid}: {exc}")

    return installed_paths


# ----------------------------------------------------------------------
# CurseForge search & install
# ----------------------------------------------------------------------


def search_curseforge_paged(
    query: str,
    mc_version: str,
    loader: str = "fabric",
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "relevance",
) -> ModSearchResult:
    """Search CurseForge mods (via open CurseTools CF v1 API) with pagination and sort."""
    page = max(1, page)
    page_size = max(1, min(50, page_size))
    index = (page - 1) * page_size

    cf_sort_map = {
        "relevance": "2" if not query.strip() else "1",
        "downloads": "6",
        "updated": "3",
        "newest": "11",
    }
    q_params: Dict[str, str] = {
        "gameId": "432",
        "classId": "6",
        "sortField": cf_sort_map.get(sort_by, "2"),
        "sortOrder": "desc",
        "index": str(index),
        "pageSize": str(page_size),
    }
    if query.strip():
        q_params["searchFilter"] = query.strip()
    if mc_version:
        q_params["gameVersion"] = mc_version
    if loader in CURSEFORGE_LOADER_IDS:
        q_params["modLoaderType"] = str(CURSEFORGE_LOADER_IDS[loader])

    params = urllib.parse.urlencode(q_params)
    data = fetch_json(f"{CURSEFORGE_API}/mods/search?{params}", timeout=15)
    hits: List[ModSearchHit] = []
    for item in data.get("data", []):
        authors = item.get("authors") or []
        author_name = str(authors[0].get("name", "")) if authors else ""
        logo = item.get("logo") or {}
        icon_url = str(logo.get("thumbnailUrl") or logo.get("url") or "")
        hits.append(
            ModSearchHit(
                source="curseforge",
                project_id=str(item["id"]),
                slug=str(item.get("slug", item["id"])),
                title=str(item.get("name", "Unknown")),
                description=str(item.get("summary", "")),
                downloads=int(item.get("downloadCount", 0)),
                author=author_name,
                icon_url=icon_url,
            )
        )
    pag = data.get("pagination") or {}
    total = int(pag.get("totalCount", len(hits)))
    return ModSearchResult(hits=hits, total_hits=total, page=page, page_size=page_size)


def _pick_best_cf_file(files: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Prefer release (1) > beta (2) > alpha (3) from CurseForge file list."""
    if not files:
        return None
    for rtype in (1, 2, 3):
        for f in files:
            if f.get("releaseType") == rtype:
                return f
    return files[0]


def install_curseforge_mod(
    mod_id: str | int,
    mods_dir: Path,
    mc_version: str,
    loader: str = "fabric",
    resolve_deps: bool = True,
    log: Optional[Callable[[str], None]] = None,
    _visited: Optional[Set[str]] = None,
    _is_dependency: bool = False,
) -> List[Path]:
    """Download a CurseForge mod (and required dependencies) compatible with mc_version + loader."""
    if loader not in SUPPORTED_MOD_LOADERS:
        raise ValueError(f"Mods require a modloader (Fabric/Quilt/NeoForge), got '{loader}'.")

    mod_id_str = str(mod_id)
    visited = _visited if _visited is not None else set()
    if mod_id_str in visited:
        return []
    visited.add(mod_id_str)

    mods_dir.mkdir(parents=True, exist_ok=True)
    q_params: Dict[str, str] = {"gameVersion": mc_version, "pageSize": "20"}
    if loader in CURSEFORGE_LOADER_IDS:
        q_params["modLoaderType"] = str(CURSEFORGE_LOADER_IDS[loader])

    params = urllib.parse.urlencode(q_params)
    resp = fetch_json(f"{CURSEFORGE_API}/mods/{urllib.parse.quote(mod_id_str)}/files?{params}", timeout=15)
    files = resp.get("data") or []
    chosen = _pick_best_cf_file(files)
    if not chosen:
        raise RuntimeError(
            f"No {loader} build found on CurseForge for mod {mod_id_str} on MC {mc_version}."
        )

    filename = safe_filename(str(chosen["fileName"]))
    dl_url = chosen.get("downloadUrl")
    if not dl_url:
        fid = int(chosen["id"])
        dl_url = f"https://edge.forgecdn.net/files/{fid // 1000}/{fid % 1000}/{urllib.parse.quote(filename)}"

    sha1: Optional[str] = None
    for h in chosen.get("hashes") or []:
        if h.get("algo") == 1 and h.get("value"):
            sha1 = str(h["value"])
            break

    dest = mods_dir / filename
    was_present = dest.is_file()
    if log:
        log(f"Downloading {filename} from CurseForge...")
    try:
        download_file(str(dl_url), dest, expected_sha1=sha1)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 404) and not chosen.get("downloadUrl"):
            raise RuntimeError(
                f"CurseForge author disabled third-party downloads for '{filename}'. Download it manually or use Modrinth."
            ) from exc
        raise

    dest = _finish_install(mods_dir, f"curseforge:{mod_id_str}", dest, "", _is_dependency, was_present, log)
    installed_paths = [dest]
    if resolve_deps:
        for dep in chosen.get("dependencies") or []:
            # relationType 3 == RequiredDependency
            if dep.get("relationType") != 3:
                continue
            dep_id = dep.get("modId")
            if not dep_id or str(dep_id) in visited:
                continue
            present = _tracked_file(mods_dir, f"curseforge:{dep_id}")
            if present is not None and present.name.endswith(".jar"):
                continue
            try:
                installed_paths.extend(
                    install_curseforge_mod(
                        str(dep_id),
                        mods_dir=mods_dir,
                        mc_version=mc_version,
                        loader=loader,
                        resolve_deps=True,
                        log=log,
                        _visited=visited,
                        _is_dependency=True,
                    )
                )
            except Exception as exc:
                if log:
                    log(f"Warning: could not auto-install CurseForge dependency {dep_id}: {exc}")

    return installed_paths


def install_pi_performance_pack(
    mods_dir: Path,
    mc_version: str,
    loader: str = "fabric",
    log: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """Install curated Raspberry Pi FPS & RAM optimization mods (Sodium, Lithium, FerriteCore, etc.)."""
    installed: List[Path] = []
    visited: Set[str] = set()
    for slug in PI_PERFORMANCE_SLUGS:
        try:
            installed.extend(
                install_modrinth_mod(
                    slug,
                    mods_dir=mods_dir,
                    mc_version=mc_version,
                    loader=loader,
                    resolve_deps=True,
                    log=log,
                    _visited=visited,
                )
            )
        except Exception as exc:
            if log:
                log(f"Skipped {slug}: {exc}")
    return installed


# ----------------------------------------------------------------------
# Modrinth update checker & updater
# ----------------------------------------------------------------------


def check_mod_updates(
    mods_dir: Path,
    mc_version: str,
    loader: str,
) -> Dict[Path, ModUpdateInfo]:
    """
    Query Modrinth /v2/version_files/update using SHA-1 hashes of installed mods.
    Returns a mapping of mod_path -> ModUpdateInfo for mods that have a newer version.
    """
    if loader not in SUPPORTED_MOD_LOADERS:
        return {}
    mods = list_installed_mods(mods_dir)
    if not mods:
        return {}

    hash_to_mod: Dict[str, InstalledMod] = {}
    for m in mods:
        try:
            h = sha1_file(m.path)
            hash_to_mod[h] = m
        except OSError:
            continue

    if not hash_to_mod:
        return {}

    payload = {
        "hashes": list(hash_to_mod.keys()),
        "algorithm": "sha1",
        "loaders": _loaders_for_query(loader),
        "game_versions": [mc_version],
    }
    resp = _post_json(f"{MODRINTH_API}/version_files/update", payload, timeout=20)
    if not isinstance(resp, dict):
        return {}

    updates: Dict[Path, ModUpdateInfo] = {}
    for old_hash, ver_obj in resp.items():
        mod = hash_to_mod.get(old_hash)
        if not mod or not isinstance(ver_obj, dict):
            continue
        files = ver_obj.get("files") or []
        primary = next((f for f in files if f.get("primary")), files[0] if files else None)
        if not primary:
            continue
        new_hashes = primary.get("hashes") or {}
        new_sha1 = new_hashes.get("sha1")
        if new_sha1 and new_sha1 == old_hash:
            continue
        try:
            new_filename = safe_filename(str(primary.get("filename") or ""))
        except ValueError:
            continue
        download_url = str(primary.get("url") or "")
        if not new_filename or not download_url:
            continue
        updates[mod.path] = ModUpdateInfo(
            mod=mod,
            project_id=str(ver_obj.get("project_id") or ""),
            new_version_id=str(ver_obj.get("id") or ""),
            new_version_number=str(ver_obj.get("version_number") or new_filename),
            new_filename=new_filename,
            download_url=download_url,
            new_sha1=str(new_sha1) if new_sha1 else None,
        )
    return updates


def update_mod(
    info: ModUpdateInfo,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Download an updated mod jar and remove the old jar, preserving enabled/disabled state."""
    target_name = info.new_filename if info.mod.enabled else f"{info.new_filename}.disabled"
    dest = info.mod.path.parent / target_name
    if log:
        log(f"Updating {info.mod.filename} -> {target_name} ({info.new_version_number})...")
    download_file(info.download_url, dest, expected_sha1=info.new_sha1)
    if dest != info.mod.path and dest.is_file():
        info.mod.path.unlink(missing_ok=True)
    # Keep the "Installed" index pointing at the new file
    index = _load_source_index(info.mod.path.parent)
    old_name = info.mod.filename.removesuffix(".disabled")
    changed = False
    for entry in index.values():
        if entry.get("filename") == old_name:
            entry["filename"] = info.new_filename
            changed = True
    if changed:
        _save_source_index(info.mod.path.parent, index)
    return dest


def update_all_mods(
    mods_dir: Path,
    mc_version: str,
    loader: str,
    log: Optional[Callable[[str], None]] = None,
) -> List[Path]:
    """Check for updates and install all available mod updates in mods_dir."""
    updates = check_mod_updates(mods_dir, mc_version, loader)
    updated: List[Path] = []
    for info in updates.values():
        try:
            updated.append(update_mod(info, log=log))
        except Exception as exc:  # one broken download shouldn't hold back the other mods
            if log:
                log(f"Could not update {info.mod.filename}: {exc}")
    return updated
