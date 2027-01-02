"""The mods you need to join a world or server: which ones are missing, and getting them from Modrinth.

A host or server only ever tells names and fingerprints. Files come from Modrinth and nowhere else, because a mod is a
program, and whoever could send you one could run anything on your computer.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from ..core.config import LauncherPaths, Profile, write_text_atomic
from ..game.diagnostics import parse_mod_metadata
from .mods import MODRINTH_API, _pick_best_version, _post_json, list_installed_mods, safe_filename
from ..game.mojang import download_file, fetch_json

FILES = "https://cdn.modrinth.com/"
FOLDER = "world-mods"
SERVERS = "servers.json"  # what they needed before
KEEP = 60 * 24 * 3600  # seconds after the last visit
MOD_ID = re.compile(r"[a-z][a-z0-9_-]{1,63}")


@dataclass
class Found:
    """A file on Modrinth."""

    id: str
    title: str
    version: str
    filename: str
    url: str
    sha1: str
    sha512: str
    size: int
    page: str
    exact: bool = True  # the very file that the host has
    library: bool = False  # only here because another one needs it, and the id is a guess


@dataclass
class Plan:
    get: List[Found] = field(default_factory=list)
    swap: Set[str] = field(default_factory=set)  # ids you have in another version, which stay out this time
    unknown: List[str] = field(default_factory=list)  # needed, but not on Modrinth


def installed(mods_dir: Path) -> Dict[str, str]:
    """The version of each mod that Fabric would load, "" for those inside of others."""
    have: Dict[str, str] = {}
    for mod in list_installed_mods(mods_dir):
        meta = parse_mod_metadata(mod, "fabric") if mod.enabled else None
        if meta:
            have[meta.mod_id] = meta.version
            for inner in meta.embedded_ids:
                have.setdefault(inner, "")
    return have


def _same(mine: str, theirs: str) -> bool:
    return not mine or not theirs or mine == theirs


def _projects(ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    wanted = sorted(set(ids))
    if not wanted:
        return {}
    return {p["id"]: p for p in fetch_json(f"{MODRINTH_API}/projects?ids={urllib.parse.quote(json.dumps(wanted))}", timeout=15)}


def _found(mod_id: str, version: Dict[str, Any], project: Dict[str, Any], sha1: str = "") -> Optional[Found]:
    files = version.get("files") or []
    file = next((f for f in files if f["hashes"].get("sha1") == sha1), None) if sha1 else None
    file = file or next((f for f in files if f.get("primary")), files[0] if files else None)
    if file is None or not str(file["url"]).startswith(FILES):
        return None
    return Found(
        mod_id,
        str(project.get("title") or mod_id),
        str(version.get("version_number") or ""),
        safe_filename(str(file["filename"])),
        str(file["url"]),
        str(file["hashes"]["sha1"]),
        str(file["hashes"]["sha512"]),
        int(file.get("size") or 0),
        f"https://modrinth.com/mod/{project.get('slug') or version['project_id']}",
        bool(sha1),
    )


def _find(mod_id: str, mc_version: str, version: str = "") -> Optional[Tuple[Found, Dict[str, Any]]]:
    """Modrinth names most projects like the mod's own id. `download` checks that the file really is this mod."""
    for slug in dict.fromkeys((mod_id, mod_id.replace("_", "-"))):
        params = urllib.parse.urlencode({"loaders": '["fabric"]', "game_versions": json.dumps([mc_version])})
        try:
            versions = fetch_json(f"{MODRINTH_API}/project/{urllib.parse.quote(slug)}/version?{params}", timeout=15)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise
        same = [v for v in versions if version and version.split("+")[0] in re.split(r"[+_ ]|-(?=[a-z])|(?<=[a-z])-", str(v["version_number"]))]
        best = _pick_best_version(same or versions)
        if best:
            found = _found(mod_id, best, _projects([str(best["project_id"])]).get(str(best["project_id"]), {}))
            if found:
                return found, best
    return None


def plan(have: Dict[str, str], mods: List[Dict[str, Any]], mc_version: str) -> Plan:
    """What to get before joining a world with these `mods`, as told by GameMods.java of its host."""
    result = Plan()
    theirs = {m["id"]: m for m in mods if MOD_ID.fullmatch(str(m.get("id")))}
    # Of a library, any version will do that your own mods are happy with. What adds blocks and items has to be the same
    lacking = {i: m for i, m in theirs.items() if i not in have or m.get("adds") and not _same(have[i], m.get("version", ""))}
    if not lacking:
        return result
    prints = [m["sha1"] for m in lacking.values() if m.get("sha1")]
    known = _post_json(f"{MODRINTH_API}/version_files", {"hashes": prints, "algorithm": "sha1"}) if prints else {}
    projects = _projects(str(v["project_id"]) for v in known.values())

    def _both_sides(mod: Dict[str, Any]) -> bool:
        project = projects.get(str(known.get(mod.get("sha1"), {}).get("project_id")), {})
        return project.get("client_side") == project.get("server_side") == "required"

    needed: List[str] = []
    waiting = [i for i, m in lacking.items() if m.get("adds") or _both_sides(m)]
    while waiting:
        mod_id = waiting.pop(0)
        if mod_id in lacking and mod_id not in needed:
            needed.append(mod_id)
            waiting += theirs[mod_id].get("needs", [])
    for mod_id in needed:
        mod = lacking[mod_id]
        version = known.get(mod.get("sha1"))
        found = _found(mod_id, version, projects.get(str(version["project_id"]), {}), mod["sha1"]) if version else None
        if found is None:
            other = _find(mod_id, mc_version, mod.get("version", ""))
            found = other[0] if other else None
        if found is None:
            result.unknown.append(str(mod.get("name") or mod_id))
            continue
        result.get.append(found)
        if mod_id in have:
            result.swap.add(mod_id)
    return result


def download(paths: LauncherPaths, mod: Found) -> Path:
    """Into a folder of its own, not into a profile."""
    folder = paths.root / FOLDER
    file = folder / f"{mod.sha1[:12]}-{mod.filename}"
    if not file.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        new = file.with_name(file.name + ".new")
        download_file(mod.url, new, expected_sha1=mod.sha1)
        right = hashlib.sha512(new.read_bytes()).hexdigest() == mod.sha512
        if right and not mod.exact and not mod.library:
            right = mod.id in _ids(new)
        if not right:
            new.unlink()
            raise RuntimeError(f"{mod.title} is not the mod that is needed here.")
        new.replace(file)
    os.utime(file)
    return file


def _ids(jar: Path) -> Set[str]:
    from .mods import InstalledMod

    meta = parse_mod_metadata(InstalledMod(jar.name, jar, True, jar.stat().st_size), "fabric")
    return {meta.mod_id, *meta.embedded_ids} if meta else set()


def prepare(paths: LauncherPaths, profile: Profile, what: Plan, progress: Callable[[int, int, str], None] = lambda *_a: None) -> List[str]:
    """Downloads, and returns the flags that load the mods this one time. The mods folder of the profile stays as it is."""
    folder = paths.root / FOLDER
    if folder.is_dir():
        for old in folder.glob("*.jar*"):
            if time.time() - old.stat().st_mtime > KEEP:
                old.unlink(missing_ok=True)
    jars: List[str] = []
    have = installed(paths.game_dir(profile) / "mods") if any(mod.library for mod in what.get) else {}
    for i, mod in enumerate(what.get):
        progress(i, len(what.get), f"Getting {mod.title}…")
        jar = download(paths, mod)
        if not (mod.library and _ids(jar) & {*have}):  # two versions of one mod would stop the game
            jars.append(str(jar))
    flags = [f"-Dfabric.addMods={os.pathsep.join(jars)}"] if jars else []
    if what.swap:
        flags.append(f"-Dfabric.modsFolder={_without(paths.game_dir(profile) / 'mods', folder / ('for-' + profile.id), what.swap)}")
    return flags


def _without(mods_dir: Path, folder: Path, ids: Set[str]) -> Path:
    """A folder with links to all mods of the profile but these."""
    if folder.is_dir():
        shutil.rmtree(folder)  # only links and copies, made below
    folder.mkdir(parents=True)
    for mod in list_installed_mods(mods_dir):
        meta = parse_mod_metadata(mod, "fabric") if mod.enabled else None
        if not mod.enabled or meta and meta.mod_id in ids:
            continue
        try:
            os.link(mod.path, folder / mod.filename)
        except OSError:  # another disk
            shutil.copy2(mod.path, folder / mod.filename)
    return folder


class Listener:
    """Reads what the game writes, and notices when a server sent you away because of mods."""

    _TO = re.compile(r"Connecting to ([^\s,]+), (\d+)")
    _LACKS = re.compile(r"Registry entry \(([a-z0-9_.-]+):[^)]*\) is missing from local registry|unknown remote registry \(([a-z0-9_.-]+):")
    _NEEDS = re.compile(r"This server requires (.{1,80}?) installed on your client")

    def __init__(self) -> None:
        self.address = ""
        self.ids: List[str] = []

    def feed(self, line: str) -> bool:
        """True if something new is known about the server."""
        to = self._TO.search(line)
        if to and "[CHAT]" not in line:
            self.address, self.ids = to[1].rstrip(".") + ("" if to[2] == "25565" else f":{to[2]}"), []
            return False
        if "[CHAT]" in line or not self.address:
            return False
        lacks, needs = self._LACKS.search(line), self._NEEDS.search(line)
        new = [lacks[1] or lacks[2]] if lacks else ["fabric-api"] if needs and "Fabric" in needs[1] else []
        new = [i for i in new if i not in self.ids and i != "minecraft" and MOD_ID.fullmatch(i)]
        self.ids += new
        return bool(new)

    @property
    def is_friend(self) -> bool:
        """A world through Friends, whose host tells its mods."""
        return self.address.startswith("127.0.0.1")


def plan_for_server(ids: List[str], mc_version: str, have: Dict[str, str]) -> Plan:
    """The newest versions of the mods with these ids, and of what they need: a server doesn't say more than the ids."""
    result, projects = Plan(), set()
    waiting: List[Dict[str, Any]] = []
    for mod_id in ids:
        found = _find(mod_id, mc_version)
        if found is None or mod_id in have and _same(have[mod_id], found[0].version.split("+")[0]):
            result.unknown.append(mod_id)  # you have the newest one, and it is not the right one
            continue
        result.get.append(found[0])
        projects.add(str(found[1]["project_id"]))
        waiting.append(found[1])
        if mod_id in have:
            result.swap.add(mod_id)
    mine = {i.replace("_", "-") for i in have}
    while waiting:
        for need in waiting.pop(0).get("dependencies") or []:
            project = str(need.get("project_id") or "")
            if need.get("dependency_type") != "required" or not project or project in projects:
                continue
            projects.add(project)
            slug = str(_projects([project]).get(project, {}).get("slug") or "")
            found = _find(slug, mc_version) if slug and slug not in mine else None
            if found:
                found[0].library = True
                result.get.append(found[0])
                waiting.append(found[1])
    return result


def remember(paths: LauncherPaths, address: str, mc_version: str, ids: List[str]) -> None:
    file = paths.root / FOLDER / SERVERS
    known = _read(file)
    known[f"{address} {mc_version}"] = sorted({*ids, *remembered(paths, address, mc_version)})
    file.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(file, json.dumps(known, indent=2))


def remembered(paths: LauncherPaths, address: str, mc_version: str) -> List[str]:
    ids = _read(paths.root / FOLDER / SERVERS).get(f"{address} {mc_version}")
    return [i for i in ids if isinstance(i, str) and MOD_ID.fullmatch(i)] if isinstance(ids, list) else []


def _read(file: Path) -> Dict[str, Any]:
    try:
        known = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return known if isinstance(known, dict) else {}
