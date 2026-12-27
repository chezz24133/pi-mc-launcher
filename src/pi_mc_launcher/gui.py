"""GUI entrypoint: prefers native Ubuntu GTK4/Libadwaita UI, falls back to Tkinter."""

from __future__ import annotations

from pathlib import Path
from typing import Optional


def launch_gui(data_dir: Optional[Path] = None, launch_profile: str = "") -> int:
    """Launch native GTK4/Libadwaita GUI if PyGObject/Adw is installed, else Tkinter fallback."""
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
    except (ImportError, ValueError):
        from .gui_tk import launch_gui as _launch_tk

        return _launch_tk(data_dir=data_dir, launch_profile=launch_profile)

    from .gui_gtk import launch_gui as _launch_gtk

    return _launch_gtk(data_dir=data_dir, launch_profile=launch_profile)
