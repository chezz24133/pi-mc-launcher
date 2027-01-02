#!/usr/bin/env python3
"""Start Minecraft through a finished package and wait until it has loaded. Not part of the unit tests.

Usage: game_check.py [--gl FOLDER] SCREENSHOT COMMAND...
--gl: a folder with Mesa's opengl32.dll, for Windows computers without a graphics card
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from pi_mc_launcher.core.config import LauncherPaths, Profile, load_config, save_config  # noqa: E402

LOADED = re.compile(r"Sound engine started|Created: .*blocks\.png-atlas")


def screenshot(dest: str) -> None:
    if sys.platform != "win32":
        subprocess.run(["import", "-window", "root", dest], check=False)
        return
    script = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
        "$b=[Windows.Forms.SystemInformation]::VirtualScreen;"
        "$i=New-Object Drawing.Bitmap $b.Width,$b.Height;"
        "[Drawing.Graphics]::FromImage($i).CopyFromScreen($b.Location,[Drawing.Point]::Empty,$b.Size);"
        "$i.Save($env:SHOT)"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "SHOT": dest}, check=False)


def main() -> int:
    args = sys.argv[1:]
    gl_folder = args[1] if args[0] == "--gl" else ""
    shot, *command = args[2:] if gl_folder else args
    shot = os.path.abspath(shot)
    root = Path(tempfile.mkdtemp(prefix="pimc game ü "))  # a space and a letter that isn't ASCII, like many user names
    os.environ["PI_MC_DIR"] = str(root)
    paths = LauncherPaths(root)
    paths.ensure()
    cfg = load_config(paths)
    cfg.profiles = [Profile(id="check", name="Check", mc_version="1.21.11", loader="fabric", ram_mb=2048)]
    cfg.profiles[0].pi_client = True
    cfg.active_profile_id = "check"
    save_config(paths, cfg)
    if gl_folder:
        from pi_mc_launcher.content.extras import install_native_java

        java = install_native_java(paths, 21)
        for dll in Path(gl_folder).glob("*.dll"):
            shutil.copy(dll, java.parent)

    print("Opening the launcher:", command, flush=True)
    launcher = subprocess.Popen(command)
    time.sleep(12)
    screenshot(shot.replace(".png", "-launcher.png"))
    # Ending the process would leave an AppImage's launcher running, and the next start would go to that one
    running = root / "running.json"
    if not running.is_file():
        print("The launcher does not listen for a second start")
        return 1
    subprocess.run([*command, "--quit"], check=True, timeout=60)
    launcher.wait(30)
    if running.exists():
        print("--quit did not end the launcher")
        return 1

    print("Starting the game", flush=True)
    launcher = subprocess.Popen([*command, "--launch", "check"])
    log = root / "instances/check/logs/latest.log"
    text, start = "", time.monotonic()
    while time.monotonic() - start < 240 and launcher.poll() is None:
        text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
        if LOADED.search(text):
            break
        time.sleep(2)
    time.sleep(15)
    screenshot(shot)
    ok = bool(LOADED.search(text)) and "piclient" in text
    print(f"Loaded: {ok}, after {time.monotonic() - start:.0f} s\n{text[-3000:]}")
    print("Graphics:", re.findall(r"(?:OpenGL|Backend|llvmpipe|GL Caps).*", text)[:4])
    for crash in [*root.glob("instances/check/hs_err*"), *root.glob("instances/check/crash-reports/*")]:
        print(crash.name, crash.read_text(encoding="utf-8", errors="replace")[:4000])
    if ok:
        ok = close_game(log)
    launcher.terminate()
    return 0 if ok else 1


def close_game(log: Path) -> bool:
    """Close it the way the launcher's Stop button does. Minecraft writes 'Stopping!' only if it can save."""
    from pi_mc_launcher.core.system import ask_to_close

    if sys.platform == "win32":
        query = "(Get-CimInstance Win32_Process -Filter \"name='java.exe'\" | ? CommandLine -like '*KnotClient*').ProcessId"
        pids = subprocess.run(["powershell", "-NoProfile", "-Command", query], capture_output=True, text=True).stdout
    else:
        pids = subprocess.run(["pgrep", "-f", "[K]notClient"], capture_output=True, text=True).stdout

    class Game:
        pid = int(pids.split()[0])

        def terminate(self) -> None:
            os.kill(self.pid, 15)

    ask_to_close(Game())  # type: ignore[arg-type]
    for _ in range(20):
        time.sleep(1)
        if "Stopping!" in log.read_text(encoding="utf-8", errors="replace"):
            print("The game closed properly")
            return True
    if sys.platform != "win32":
        return True  # on Linux, Minecraft saves without writing this
    print("The game did not close properly")
    return False


if __name__ == "__main__":
    raise SystemExit(main())
