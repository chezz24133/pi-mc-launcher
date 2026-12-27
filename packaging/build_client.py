#!/usr/bin/env python3
"""Build the Pi Client mod (client/) into src/pi_mc_launcher/pi-client.jar.

Needs JDK 25. Minecraft and Fabric are downloaded to build/client-cache to compile against; none of it ends up in the jar.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pi_mc_launcher import __version__  # noqa: E402
from pi_mc_launcher.mojang import download_file, fetch_json  # noqa: E402

# One jar for all of these. The build fails if they would need different code.
MINECRAFT = ["26.3", "26.4.1"]
LOADER = "0.20.1"
CACHE = ROOT / "build" / "client-cache"
OUTPUT = ROOT / "src" / "pi_mc_launcher" / "pi-client.jar"
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


def classpath(mc: str, manifest: dict) -> list:
    entry = next(v for v in manifest["versions"] if v["id"] == mc)
    info = fetch_json(entry["url"])
    client = info["downloads"]["client"]
    wanted = [(client["url"], CACHE / f"minecraft-{mc}.jar", client["sha1"])]
    for lib in info["libraries"]:
        artifact = lib.get("downloads", {}).get("artifact")
        if artifact and "natives-" not in artifact["path"]:
            wanted.append((artifact["url"], CACHE / Path(artifact["path"]).name, artifact["sha1"]))
    for lib in fetch_json(f"https://meta.fabricmc.net/v2/versions/loader/{mc}/{LOADER}/profile/json")["libraries"]:
        group, name, version = lib["name"].split(":")
        path = f"{group.replace('.', '/')}/{name}/{version}/{name}-{version}.jar"
        wanted.append((lib["url"] + path, CACHE / Path(path).name, lib.get("sha1")))
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda w: w[1].exists() or download_file(w[0], w[1], w[2]), wanted))
    jars = [w[1] for w in wanted]
    with zipfile.ZipFile(CACHE / f"fabric-loader-{LOADER}.jar") as loader:
        for name in loader.namelist():
            if name.startswith("META-INF/jars/mixinextras"):
                extras = CACHE / Path(name).name
                extras.write_bytes(loader.read(name))
                jars.append(extras)
    return jars


def main() -> None:
    java_home = os.environ.get("JAVA_HOME")
    javac = str(Path(java_home, "bin", "javac")) if java_home else shutil.which("javac")
    if not javac:
        sys.exit("JDK 25 is needed: install it or set JAVA_HOME.")
    CACHE.mkdir(parents=True, exist_ok=True)
    manifest = fetch_json(MANIFEST)
    sources = [str(p) for p in sorted((ROOT / "client" / "src").rglob("*.java"))]
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        for mc in MINECRAFT:
            cp = os.pathsep.join(map(str, classpath(mc, manifest)))
            subprocess.run(
                [javac, "--release", "25", "-proc:none", "-Xlint:deprecation", "-cp", cp, "-d", f"{tmp}/{mc}", *sources],
                check=True,
            )
        # Identical classes prove that every call the mod makes looks the same to each version, so one jar fits all
        first, *others = (
            {p.relative_to(base): p.read_bytes() for p in base.rglob("*.class")} for base in (Path(tmp, mc) for mc in MINECRAFT)
        )
        for mc, classes in zip(MINECRAFT[1:], others):
            different = sorted(str(name) for name in first if classes.get(name) != first[name])
            if different:
                sys.exit(f"These would crash on Minecraft {mc}, they call something that changed: {', '.join(different)}")
        files = {}
        for base in (Path(tmp, MINECRAFT[0]), ROOT / "client" / "resources"):
            files.update({p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()})
    version = sys.argv[1] if len(sys.argv) > 1 else __version__
    files["fabric.mod.json"] = files["fabric.mod.json"].replace(b"${version}", version.encode())
    part = OUTPUT.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as jar:
        for name in sorted(files):
            jar.writestr(zipfile.ZipInfo(name), files[name], zipfile.ZIP_DEFLATED)  # fixed dates: same input, same jar
    part.replace(OUTPUT)
    print(f"{OUTPUT} ({OUTPUT.stat().st_size // 1024} KB), Minecraft {', '.join(MINECRAFT)}")


if __name__ == "__main__":
    main()
