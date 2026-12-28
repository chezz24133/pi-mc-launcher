# PiMC Launcher

A lightweight Minecraft: Java Edition launcher for **Raspberry Pi, Linux PCs and Windows**. It has a native GTK4/Libadwaita interface on all of them. On Linux it falls back to a simpler Tkinter one if GTK4 isn't installed. No pip packages are needed.

## Features

**Playing**
- Vanilla, Fabric, Quilt, Forge, NeoForge and custom version JSONs, with separate folders for every profile.
- On ARM, the ARM builds of LWJGL are fetched automatically. Minecraft 1.13–1.18.2 is moved to LWJGL 3.2.3 where needed, the first release with ARM builds.
- The right Java is picked for each version, and Temurin is downloaded into the launcher's folder if you don't have it.
- On ARM, an optional x86 mode through box64 or FEX.
- Per-profile memory, window size, fullscreen, environment variables, wrapper command and JVM flags, with a tuner that suggests flags.
- **Repair** re-checks every file of a version and downloads damaged ones again.

**Mods and modpacks**
- Search, install and update mods from Modrinth (or CurseForge with an API key), including required dependencies.
- Browse and install Modrinth modpacks, import `.mrpack` files, and export a profile as `.mrpack`.
- Resource packs, shader packs, and the one-click Pi FPS Pack.
- A scanner that finds missing dependencies, duplicates, and mods made for another version or loader.

**Worlds**
- Back up, restore, import and open worlds, or jump straight into one (Minecraft 1.20 or newer).
- Browse screenshots.
- Snapshots of worlds and settings before each launch, with rollback. The state before a rollback is saved too.

**Servers and accounts**
- Server bookmarks and a server list with live status, including addresses that use SRV records.
- Offline accounts, Microsoft tokens, and import from Prism Launcher. Skin and cape preview and upload.

**Everything else**
- Console with search, and explanations for common crashes.
- Built-in updates: the launcher checks GitHub Releases at startup and can install a new version for you. Turn it off in Settings.
- Storage overview with clean-up, app-menu shortcuts for profiles, and trash instead of permanent deletion.

## Pi Client

Pi Client is a small mod that comes with the launcher. Turn on **Pi Client** in a Fabric profile for Minecraft 1.21.11, 26.3 or 26.4 and it is loaded when the game starts. Nothing is put in your mods folder, and turning the switch off removes it again.

In a world, open its menu with Right Shift (Right Ctrl if Meteor is installed) or with the button in the pause menu:

- **HUD:** FPS, coordinates, direction, ping, speed, clicks per second, clock, play time, memory, keystrokes, mouse buttons, armor and tool, potion effects, biome, day and time, and the block you look at. Drag each part where you want it and choose the size.
- **Look:** eight color themes for the menu and the HUD, and bloom, a glow around bright things. Set how strong it is, how far it reaches and what glows. Bloom costs some FPS (20 to 35% on a Pi 5).
- **Client:** zoom (scroll to change how close), always sprint, full brightness, no fire overlay, no damage shake, hide boss bars or the scoreboard, and a message with the place where you died. Both keys can be changed.
- **Performance:** hide particles, weather, clouds, shadows, texture animations, and far mobs and chests, or slow the game down in the background. Pick single switches or a preset.

It only changes what you see on your own screen, plus the sprint key. Some servers don't allow full brightness.

## Download

Get the latest version from the [Releases page](https://github.com/chezz24133/pi-mc-launcher/releases/latest).

| Your computer | File |
| --- | --- |
| Windows 10 or 11 (64-bit) | `PiMC-Launcher-*-windows-x86_64-setup.exe` |
| Linux on a PC (x86_64) | `PiMC-Launcher-*-x86_64.AppImage` |
| Raspberry Pi and other 64-bit ARM Linux | `PiMC-Launcher-*-aarch64.AppImage` |

- **Windows:** the installer needs no administrator password. There is also a `.zip` that runs without installing, but it can't update itself. The files aren't signed, so Windows may warn that the app is unknown.
- **AppImage:** nothing to install, and it also runs on older systems such as Debian 12 and Ubuntu 22.04. Make it executable (`chmod +x PiMC-Launcher-*.AppImage`), then open it.
- **.deb:** for PCs and Raspberry Pi with Debian 13, Ubuntu 24.04, Raspberry Pi OS (Trixie) or newer. Install it with `sudo apt install ./pimc-launcher_*_all.deb`.

Java is not included. The launcher uses the Java you have or downloads the right one.

## Run from source

On Debian, Ubuntu or Raspberry Pi OS, install these first:

```bash
sudo apt update
sudo apt install -y python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

For the Tkinter fallback, install `python3-tk` instead of the last three packages. The fallback has the basics: profiles, mods, versions, accounts and the console.

Then start it:

```bash
python3 launcher.py
```

Start a profile right away, by name or id:

```bash
python3 launcher.py --launch "My Profile"
```

The Pi Client mod is built separately. It needs JDK 25 and downloads Minecraft to compile against:

```bash
packaging/build_client.py
```

## Keyboard shortcuts

| Keys | Action |
| --- | --- |
| Ctrl+Enter | Play |
| Ctrl+1 to Ctrl+6 | Switch tab |
| Ctrl+, | Settings |
| F5 | Refresh |

## Data folder

Everything is stored in `~/.local/share/pi-mc-launcher`, or `%LOCALAPPDATA%\pi-mc-launcher` on Windows. Uninstalling the launcher keeps this folder. Set `PI_MC_DIR=/path/to/dir` to use another folder.

If `config.json` gets damaged, the launcher loads the last good copy (`config.json.bak`) and keeps the damaged file next to it.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Releases

Every push to `main` that changes more than documentation is tested on GitHub's arm64, x86_64 and Windows machines, then published as a new release with all packages. Starting the workflow by hand also opens Minecraft on Windows and x86_64 Linux. To pick the version number, change `__version__` in `src/pi_mc_launcher/__init__.py`. If that version is already released, the build number is added (for example `1.2.0-15`).

To build the packages yourself, run `packaging/build_client.py` once, then `packaging/build-deb.sh` or `packaging/build-appimage.sh`. The Windows app is built with `packaging/build_windows.py` in an MSYS2 UCRT64 shell, and `packaging/windows/setup.iss` makes the installer.

Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft.
