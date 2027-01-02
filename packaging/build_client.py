#!/usr/bin/env python3
"""Build the Pi Client mod (client/) into src/pi_mc_launcher/pi-client-*.jar, one jar for each group of Minecraft versions.

Needs JDK 25. Minecraft and Fabric are downloaded to build/client-cache to compile against; none of it ends up in the jars.
"""

import itertools
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pi_mc_launcher import __version__  # noqa: E402
from pi_mc_launcher.game.mojang import download_file, fetch_json  # noqa: E402

CLIENT = ROOT / "client"
# name: also the folder with the code that only fits these versions; versions: what to compile against. One jar serves
# all of them, and the build fails if they would need different code.
TARGETS = [
    {"name": "mc26", "versions": ["26.3", "26.4.1"], "accepts": ">=26.3 <26.5-", "java": 25},
    {"name": "mc1.21.11", "versions": ["1.21.11"], "accepts": "1.21.11", "java": 21},
]
LOADER = "0.20.1"
CACHE = ROOT / "build" / "client-cache"
CACHE_LOCK = Lock()
OUTPUT = ROOT / "src" / "pi_mc_launcher"
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
FABRIC = "https://maven.fabricmc.net/net/fabricmc/"
TOOLS = [
    ("tiny-remapper/0.15.0/tiny-remapper-0.15.0-fat.jar", "062bd5cfe4874458b89b2fb5d7ccd09cce34df6e"),
    ("mapping-io/0.9.2/mapping-io-0.9.2.jar", "43d03303c07f35fffd938ad14f639ceb69893369"),
]
# Bloom settings, in the order of the lists in Bloom.java
STRENGTH = [1.2, 2.5, 4.0, 6.0]
SPREAD = [2, 3, 4]  # how many times to blur
START = [0.75, 0.55, 0.3]


def tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    path = str(Path(home, "bin", name)) if home else shutil.which(name)
    return path or sys.exit("JDK 25 is needed: install it or set JAVA_HOME.")


def download(wanted: list) -> None:
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda w: w[1].exists() or download_file(w[0], w[1], w[2]), wanted))


def remap(mc: str, start: str, end: str, source: Path, target: Path, libraries: list) -> None:
    tools = os.pathsep.join(str(CACHE / Path(path).name) for path, _ in TOOLS)
    names = [CACHE / f"mojang-{mc}.txt", CACHE / f"intermediary-{mc}.tiny"]
    subprocess.run(
        [tool("java"), "-cp", tools, ROOT / "packaging" / "Remap.java", *names, start, end, source, target, *libraries], check=True
    )


def classpath(mc: str, manifest: dict) -> list:
    entry = next(v for v in manifest["versions"] if v["id"] == mc)
    info = fetch_json(entry["url"])
    client = info["downloads"]["client"]
    game = CACHE / f"minecraft-{mc}.jar"
    wanted = [(client["url"], game, client["sha1"])]
    for lib in info["libraries"]:
        artifact = lib.get("downloads", {}).get("artifact")
        if artifact and "natives-" not in artifact["path"]:
            wanted.append((artifact["url"], CACHE / Path(artifact["path"]).name, artifact["sha1"]))
    for lib in fetch_json(f"https://meta.fabricmc.net/v2/versions/loader/{mc}/{LOADER}/profile/json")["libraries"]:
        group, name, version = lib["name"].split(":")
        path = f"{group.replace('.', '/')}/{name}/{version}/{name}-{version}.jar"
        wanted.append((lib["url"] + path, CACHE / Path(path).name, lib.get("sha1")))
    download(wanted)
    jars = [w[1] for w in wanted]
    with zipfile.ZipFile(CACHE / f"fabric-loader-{LOADER}.jar") as loader:
        for name in loader.namelist():
            if name.startswith("META-INF/jars/mixinextras"):
                extras = CACHE / Path(name).name
                if not extras.exists():
                    extras.write_bytes(loader.read(name))
                jars.append(extras)
    if "client_mappings" in info["downloads"]:  # the names in this one are scrambled
        mojang = info["downloads"]["client_mappings"]
        download(
            [(FABRIC + path, CACHE / Path(path).name, sha1) for path, sha1 in TOOLS]
            + [(mojang["url"], CACHE / f"mojang-{mc}.txt", mojang["sha1"])]
        )
        with zipfile.ZipFile(CACHE / f"intermediary-{mc}.jar") as jar:
            (CACHE / f"intermediary-{mc}.tiny").write_bytes(jar.read("mappings/mappings.tiny"))
        readable = CACHE / f"minecraft-{mc}-named.jar"
        if not readable.exists():
            part = CACHE / f"part-{mc}.jar"
            part.unlink(missing_ok=True)
            remap(mc, "official", "named", game, part, [])
            part.replace(readable)
        jars[0] = readable
    return jars


def one_pass(shader: str, inputs: dict, output: str, block: str, name: str, kind: str, value) -> dict:
    return {
        "vertex_shader": "piclient:post/full",
        "fragment_shader": shader,
        "inputs": [{"sampler_name": sampler, "target": target, "bilinear": True} for sampler, target in inputs.items()],
        "output": output,
        "uniforms": {block: [{"name": name, "type": kind, "value": value}]},
    }


def copy(source: str) -> dict:
    return one_pass("minecraft:post/blit", {"In": source}, "minecraft:main", "BlitConfig", "ColorModulate", "vec4", [1.0] * 4)


def bloom_effect(strength: float, spread: int, start: float) -> str:
    def blur(source: str, output: str, x: float, y: float) -> dict:
        return one_pass("piclient:post/blur", {"In": source}, output, "GlowBlurConfig", "Step", "vec2", [x, y])

    passes = [one_pass("piclient:post/bright", {"In": "minecraft:main"}, "bright", "BrightConfig", "Start", "float", start)]
    # Each blur reaches twice as far as the one before. Bigger jumps would leave stripes
    source = "bright"
    for size in (2.0**i for i in range(spread)):
        output = "near" if size == 1 else "far"
        passes += [blur(source, "a", size, 0.0), blur("a", output, 0.0, size)]
        source = output
    glow = {"In": "minecraft:main", "Near": "near", "Far": "far"}
    passes += [
        one_pass("piclient:post/combine", glow, "full", "GlowConfig", "Strength", "float", strength),
        copy("full"),
    ]
    small = {"width": 160, "height": 90}  # the same work on every screen, however large
    targets = {"bright": {"width": 320, "height": 180}, "a": small, "near": small, "far": small, "full": {}}
    return json.dumps({"targets": targets, "passes": passes})


def blank_picture(w: int, h: int, shade: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data))

    row = b"\0" + bytes([shade, shade, shade, 255]) * w
    head = struct.pack("!IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(row * h)) + chunk(b"IEND", b"")


def shader_files(java: int) -> dict:
    files = {}
    for path in (CLIENT / "shaders").iterdir():
        text = path.read_text()
        if java < 25:  # 1.21.11 is on plain OpenGL 3.3
            text = re.sub(r"#extension .*\n|layout\(location = \d\) ", "", text).replace("gl_VertexIndex", "gl_VertexID")
        files[f"shaderpack/assets/piclient/shaders/post/{path.name}"] = text.encode()
    for (a, strength), (b, spread), (c, start) in itertools.product(*map(enumerate, (STRENGTH, SPREAD, START))):
        effect = bloom_effect(strength, spread, start)
        files[f"shaderpack/assets/piclient/post_effect/bloom_{a}_{b}_{c}.json"] = effect.encode()
    shrink = one_pass("minecraft:post/blit", {"In": "minecraft:main"}, "piclient:small", "BlitConfig", "ColorModulate", "vec4", [1.0] * 4)
    files["shaderpack/assets/piclient/post_effect/shrink.json"] = json.dumps({"targets": {}, "passes": [shrink]}).encode()
    for name, shade in [("plain", 255), *((str(slot), 40) for slot in range(8))]:  # Call.java writes the pictures of a call into these
        files[f"shaderpack/assets/piclient/textures/call/{name}.png"] = blank_picture(320, 180, shade)
    files["shaderpack/assets/piclient/textures/call/9.png"] = blank_picture(96, 96, 40)  # the cover of a song, from Music.java
    files["shaderpack/assets/piclient/textures/call/8.png"] = blank_picture(640, 360, 40)  # and Video.java into this one
    files["shaderpack/assets/piclient/textures/call/10.png"] = blank_picture(960, 540, 40)  # what someone shares, from GiftScreen.java
    files["shaderpack/assets/piclient/post_effect/stretch.json"] = json.dumps({"targets": {}, "passes": [copy("piclient:small")]}).encode()
    return files


def build(target: dict, manifest: dict, version: str, tmp: Path) -> str:
    folders = (CLIENT / "src", CLIENT / target["name"])
    sources = [str(p) for folder in folders for p in sorted(folder.rglob("*.java"))]
    built = []
    for mc in target["versions"]:
        with CACHE_LOCK:
            jars = classpath(mc, manifest)
        out = tmp / mc
        subprocess.run(
            [tool("javac"), "--release", str(target["java"]), "-proc:none", "-Xlint:deprecation"]
            + ["-cp", os.pathsep.join(map(str, jars)), "-d", str(out), *sources],
            check=True,
        )
        if (CACHE / f"mojang-{mc}.txt").exists():
            renamed = tmp / f"{mc}-intermediary"
            remap(mc, "named", "intermediary", out, renamed, jars)
            out = renamed
        built.append({p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*.class")})
    # Identical classes prove that every call the mod makes looks the same to each version, so one jar fits all
    for mc, classes in zip(target["versions"][1:], built[1:]):
        different = sorted(name for name in built[0] if classes.get(name) != built[0][name])
        if different:
            sys.exit(f"These would crash on Minecraft {mc}, they call something that changed: {', '.join(different)}")
    files = {**built[0], **shader_files(target["java"])}
    resources = CLIENT / "resources"
    files.update({p.relative_to(resources).as_posix(): p.read_bytes() for p in resources.rglob("*") if p.is_file()})
    info = files["fabric.mod.json"].decode()
    for name, value in {"version": version, "minecraft": target["accepts"], "java": str(target["java"])}.items():
        info = info.replace("${" + name + "}", value)
    files["fabric.mod.json"] = info.encode()
    mixins = json.loads(files["piclient.mixins.json"])
    mixins["client"] = sorted(Path(name).stem for name in built[0] if name.startswith("dev/piclient/mixin/"))
    files["piclient.mixins.json"] = json.dumps(mixins, indent=2).encode()
    output = OUTPUT / f"pi-client-{target['name']}.jar"
    part = output.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as jar:
        for name in sorted(files):
            jar.writestr(zipfile.ZipInfo(name), files[name], zipfile.ZIP_DEFLATED)  # fixed dates: same input, same jar
    part.replace(output)
    return f"{output} ({output.stat().st_size // 1024} KB), Minecraft {', '.join(target['versions'])}"


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    manifest = fetch_json(MANIFEST)
    version = sys.argv[1] if len(sys.argv) > 1 else __version__
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        with ThreadPoolExecutor(len(TARGETS)) as pool:
            for line in pool.map(lambda target: build(target, manifest, version, Path(tmp)), TARGETS):
                print(line)


if __name__ == "__main__":
    main()
