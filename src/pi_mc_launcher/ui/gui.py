"""GUI entrypoint: prefers native Ubuntu GTK4/Libadwaita UI, falls back to Tkinter."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

from ..core.config import LauncherPaths
from ..core.running import ask


def launch_gui(data_dir: Optional[Path] = None, launch_profile: str = "", background: bool = False, quit_running: bool = False, order: Optional[Dict[str, str]] = None) -> int:
    """Launch native GTK4/Libadwaita GUI if PyGObject/Adw is installed, else Tkinter fallback."""
    what = "quit" if quit_running else "launch" if launch_profile else "" if background else "show"
    token = os.environ.get("XDG_ACTIVATION_TOKEN") or os.environ.get("DESKTOP_STARTUP_ID") or ""
    if ask(LauncherPaths(data_dir).root, {"do": what, "profile": launch_profile, "token": token, **(order or {})}) or quit_running:
        return 0
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
    except (ImportError, ValueError):
        if background:
            return 0  # that window can't hide
        from .gui_tk import launch_gui as _launch_tk

        return _launch_tk(data_dir=data_dir, launch_profile=launch_profile)

    from .gui_gtk import launch_gui as _launch_gtk

    return _launch_gtk(data_dir=data_dir, launch_profile=launch_profile, background=background, order=order)
