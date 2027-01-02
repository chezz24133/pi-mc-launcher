#!/usr/bin/env python3
"""Build the Windows app in build/PiMC-Launcher from MSYS2's Python and GTK.

Run it in an MSYS2 UCRT64 shell; .github/workflows/release.yml lists the packages it needs.
Usage: build_windows.py [VERSION]
"""

from __future__ import annotations

import compileall
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from py_compile import PycInvalidationMode

ROOT = Path(__file__).resolve().parents[1]
APP_ID = "dev.local.PiMcLauncher"
PYTHON = f"python{sys.version_info[0]}.{sys.version_info[1]}"
TYPELIBS = (
    "Gtk-4.0 Gdk-4.0 GdkWin32-4.0 Gsk-4.0 Adw-1 GdkPixbuf-2.0 Gio-2.0 GioWin32-2.0 GLib-2.0 GLibWin32-2.0 GObject-2.0 "
    "GModule-2.0 Gst-1.0 Graphene-1.0 Pango-1.0 PangoCairo-1.0 HarfBuzz-0.0 cairo-1.0 freetype2-2.0"
).split()
NEEDED_TYPELIBS = {"Gtk-4.0", "Gst-1.0", "Adw-1", "GdkPixbuf-2.0", "Pango-1.0"}


def run(*cmd: object, cwd: Path | None = None) -> str:
    return subprocess.run([str(c) for c in cmd], check=True, stdout=subprocess.PIPE, text=True, cwd=cwd).stdout


def make_icon(svg: Path, dest: Path, work: Path) -> None:
    """Write an .ico with uncompressed small sizes, which every Windows program can read."""
    import cairo

    images = []
    for size in (16, 24, 32, 48, 64, 256):
        png = work / f"icon-{size}.png"
        run("rsvg-convert", "-w", size, "-h", size, "-o", png, svg)
        if size == 256:
            images.append((size, png.read_bytes()))
            continue
        surface = cairo.ImageSurface.create_from_png(str(png))
        data, stride = bytes(surface.get_data()), surface.get_stride()
        rows = []
        for y in reversed(range(size)):
            row = bytearray(data[y * stride : y * stride + size * 4])
            for i in range(0, len(row), 4):  # cairo multiplies colors by alpha, icons don't
                alpha = row[i + 3]
                for c in range(3):
                    row[i + c] = min(255, row[i + c] * 255 // alpha) if alpha else 0
            rows.append(bytes(row))
        mask = bytes((size + 31) // 32 * 4 * size)
        header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
        images.append((size, header + b"".join(rows) + mask))
    offset = 6 + 16 * len(images)
    entries = b""
    for size, blob in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    dest.write_bytes(struct.pack("<HHH", 0, 1, len(images)) + entries + b"".join(blob for _, blob in images))


def copy_dlls(app: Path, prefix: Path) -> None:
    """Copy every MSYS2 DLL that the programs and modules in app need, and what those need."""
    todo = [p for p in app.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")]
    # Loaded by name through the typelibs
    names = ["libgtk-4-1.dll", "libadwaita-1-0.dll", "libcairo-gobject-2.dll", "libharfbuzz-gobject-0.dll"]
    names += ["libgstreamer-1.0-0.dll", "libsoup-3.0-0.dll"]
    available = {p.name.lower(): p for p in (prefix / "bin").glob("*.dll")}
    available.pop("opengl32.dll", None)  # Mesa's, which would be used instead of the graphics driver
    done: set[str] = set()
    while todo or names:
        if todo:
            batch, todo = todo[:40], todo[40:]
            names += re.findall(r"DLL Name: (\S+)", run("objdump", "-p", *batch))
        for name in names:
            source = available.get(name.lower())
            if source and source.name not in done:
                done.add(source.name)
                shutil.copy2(source, app / "bin" / source.name)
                todo.append(source)
        names = []
    if len(done) < 30:
        raise SystemExit("Too few DLLs found")
    if any(name.startswith(("libLLVM", "libgallium")) for name in done):
        raise SystemExit("A graphics driver got into the app")
    print(f"{len(done)} DLLs")


def main() -> None:
    prefix = Path(sys.prefix)
    version = sys.argv[1] if len(sys.argv) > 1 else ""
    init = (ROOT / "src/pi_mc_launcher/__init__.py").read_text(encoding="utf-8")
    version = version or re.search(r'^__version__ = "(.*)"', init, re.M).group(1)
    if not re.fullmatch(r"\d[\w.+~-]*", version):
        raise SystemExit(f"Bad version: {version}")

    app, work = ROOT / "build/PiMC-Launcher", ROOT / "build/windows"
    for folder in (app, work):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    for sub in ("bin", "lib/girepository-1.0", "share/glib-2.0/schemas", "share/icons/hicolor/scalable/apps"):
        (app / sub).mkdir(parents=True)

    print("== Launcher")
    code = app / "share/pimc-launcher"
    package = code / "src/pi_mc_launcher"
    package.mkdir(parents=True)
    shutil.copy(ROOT / "launcher.py", code)
    for source in (ROOT / "src/pi_mc_launcher").rglob("*.py"):
        target = package / source.relative_to(ROOT / "src/pi_mc_launcher")
        target.parent.mkdir(exist_ok=True)
        shutil.copy(source, target)
    for jar in ("pi-client-mc26.jar", "pi-client-mc1.21.11.jar"):
        shutil.copy(ROOT / "src/pi_mc_launcher" / jar, package)
    init = re.sub(r"^__version__ = .*", f'__version__ = "{version}"', init, flags=re.M)
    (package / "__init__.py").write_text(init, encoding="utf-8")
    svg = ROOT / f"packaging/{APP_ID}.svg"
    shutil.copy(svg, app / "share/icons/hicolor/scalable/apps")
    make_icon(svg, code / "icon.ico", work)

    print(f"== {PYTHON}")
    skip = ("__pycache__", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "pydoc_data", "site-packages")
    shutil.copytree(
        prefix / "lib" / PYTHON,
        app / "lib" / PYTHON,
        ignore=shutil.ignore_patterns(*skip, "config-*", "_tkinter*", "_test*", "EXTERNALLY-MANAGED"),
    )
    for file in (prefix / "lib" / PYTHON / "site-packages").glob("_cffi_backend*.pyd"):  # for cryptography
        (app / "lib" / PYTHON / "site-packages").mkdir(exist_ok=True)
        shutil.copy(file, app / "lib" / PYTHON / "site-packages")
    for name in ("gi", "cairo", "cryptography"):
        shutil.copytree(
            prefix / "lib" / PYTHON / "site-packages" / name,
            app / "lib" / PYTHON / "site-packages" / name,
            ignore=shutil.ignore_patterns("__pycache__", "include", "*.a"),
        )

    numbers = [int(n) for n in re.findall(r"\d+", version)] + [0, 0, 0, 0]
    commas = ",".join(map(str, numbers[:4]))
    (work / "app.rc").write_text(
        f'1 ICON "{(code / "icon.ico").as_posix()}"\n'
        f'1 24 "{(ROOT / "packaging/windows/launcher.manifest").as_posix()}"\n'
        f"1 VERSIONINFO FILEVERSION {commas} PRODUCTVERSION {commas}\n"
        'BEGIN BLOCK "StringFileInfo" BEGIN BLOCK "040904B0" BEGIN\n'
        'VALUE "FileDescription", "PiMC Launcher"\nVALUE "ProductName", "PiMC Launcher"\n'
        f'VALUE "ProductVersion", "{version}"\nVALUE "FileVersion", "{version}"\n'
        'END END BLOCK "VarFileInfo" BEGIN VALUE "Translation", 0x409, 1200 END END\n',
        encoding="utf-8",
    )
    run("windres", "app.rc", "-O", "coff", "-o", "app.res", cwd=work)
    run(
        "gcc", "-O2", "-Wall", "-municode", "-mwindows", ROOT / "packaging/windows/launcher.c", work / "app.res",
        f"-I{prefix.as_posix()}/include/{PYTHON}", f"-L{prefix.as_posix()}/lib", f"-l{PYTHON}", "-lshell32", "-luuid",
        "-o", app / "bin/PiMC-Launcher.exe",
    )  # fmt: skip

    print("== GTK")
    for name in TYPELIBS:
        typelib = prefix / f"lib/girepository-1.0/{name}.typelib"
        if typelib.is_file():
            shutil.copy(typelib, app / "lib/girepository-1.0")
        elif name in NEEDED_TYPELIBS:
            raise SystemExit(f"{name} is missing")
    schemas = app / "share/glib-2.0/schemas"
    for schema in (prefix / "share/glib-2.0/schemas").glob("org.gtk.gtk4.*.xml"):
        shutil.copy(schema, schemas)
    run("glib-compile-schemas", schemas)
    shutil.copytree(prefix / "share/icons/Adwaita", app / "share/icons/Adwaita", ignore=shutil.ignore_patterns("cursors"))
    shutil.copy(prefix / "share/icons/hicolor/index.theme", app / "share/icons/hicolor")
    shutil.copytree(prefix / "lib/gdk-pixbuf-2.0", app / "lib/gdk-pixbuf-2.0", ignore=shutil.ignore_patterns("*.a"))
    cache = next((app / "lib/gdk-pixbuf-2.0").glob("*/loaders.cache")).read_text(encoding="utf-8")
    if '"webp"' not in cache or re.search(r'^"[A-Za-z]:|^"/\w', cache, re.M):
        raise SystemExit(f"The image format list can't be used:\n{cache}")
    shutil.copy(prefix / "etc/ssl/cert.pem", app / "share/ca-certificates.crt")

    print("== Sound and video")
    (app / "lib/gstreamer-1.0").mkdir()
    for name in (ROOT / "packaging/gst-plugins.txt").read_text(encoding="utf-8").split():
        plugin = prefix / f"lib/gstreamer-1.0/libgst{name}.dll"
        if plugin.is_file():
            shutil.copy(plugin, app / "lib/gstreamer-1.0")
        elif name in ("playback", "soup", "openh264", "faad", "vpx", "isomp4", "hls", "jpeg", "mediafoundation"):
            raise SystemExit(f"The GStreamer plugin {name} is missing")
    (app / "lib/gio/modules").mkdir(parents=True)
    for module in (prefix / "lib/gio/modules").glob("*giognutls.dll"):
        shutil.copy(module, app / "lib/gio/modules")

    print("== DLLs")
    copy_dlls(app, prefix)
    compileall.compile_dir(app / "lib" / PYTHON, quiet=2, invalidation_mode=PycInvalidationMode.UNCHECKED_HASH)
    compileall.compile_dir(code / "src", quiet=2, invalidation_mode=PycInvalidationMode.UNCHECKED_HASH)
    size = sum(p.stat().st_size for p in app.rglob("*") if p.is_file())
    print(f"{app}: {size // 2**20} MB")
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
            env.write(f"APP_FOLDER={app}\n")


if __name__ == "__main__":
    main()
