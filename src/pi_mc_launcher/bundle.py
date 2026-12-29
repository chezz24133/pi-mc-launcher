"""Support for running from the AppImage or the Windows app, which carry their own Python and GTK."""

from __future__ import annotations

import atexit
import hashlib
import os
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from .system import IS_WINDOWS

# Values from before setup() changed them, so programs we start (Java, xdg-open) don't see ours
_original: Dict[str, Optional[str]] = {}
SYSTEM_CERTIFICATES = (
    "/etc/ssl/certs/ca-certificates.crt",  # Debian, Ubuntu, Arch
    "/etc/pki/tls/certs/ca-bundle.crt",  # Fedora
    "/etc/ssl/ca-bundle.pem",  # openSUSE
)


def _set(name: str, value: str) -> None:
    _original.setdefault(name, os.environ.get(name))
    os.environ[name] = value


def setup() -> None:
    """Point GTK at the bundled files. Must run before GTK is imported. Does nothing elsewhere."""
    bundle = os.environ.get("PIMC_BUNDLE")
    if bundle and IS_WINDOWS:
        # GTK finds its files next to its DLLs. Windows only knows the certificates it has needed before.
        _original["PIMC_BUNDLE"] = None
        if not os.environ.get("SSL_CERT_FILE"):
            _set("SSL_CERT_FILE", str(Path(bundle) / "share/ca-certificates.crt"))
        return
    if not bundle or not (Path(bundle) / "usr/lib/bundle").is_dir():
        return
    root = Path(bundle)
    share = root / "usr/share"
    _original["PIMC_BUNDLE"] = None
    _set("GI_TYPELIB_PATH", str(root / "usr/lib/girepository-1.0"))
    _set("XDG_DATA_DIRS", f"{share}:{os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'}")
    _set("GSETTINGS_SCHEMA_DIR", str(share / "glib-2.0/schemas"))
    # The system's GIO modules and OpenGL drivers may not match the bundled libraries
    _set("GIO_MODULE_DIR", str(root / "usr/lib/gio-modules"))
    _set("GST_PLUGIN_SYSTEM_PATH_1_0", str(root / "usr/lib/gstreamer-1.0"))
    _set("GST_PLUGIN_PATH_1_0", "")
    _set("GST_REGISTRY_FORK", "no")
    _set("GST_REGISTRY_1_0", _registry(root))
    if not os.environ.get("GSK_RENDERER"):
        _set("GSK_RENDERER", "cairo")
    if not os.environ.get("SSL_CERT_FILE"):
        # The bundled OpenSSL only looks where Debian keeps the certificates
        found = next((p for p in SYSTEM_CERTIFICATES if Path(p).is_file()), None)
        _set("SSL_CERT_FILE", found or str(share / "ca-certificates.crt"))

    template = root / "usr/lib/pixbuf-loaders.cache.in"
    if template.is_file():
        # The image format list needs absolute paths, and the AppImage mounts somewhere new each time
        fd, cache = tempfile.mkstemp(prefix="pimc-loaders-", suffix=".cache")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(template.read_text(encoding="utf-8").replace("@BUNDLE@", str(root)))
        atexit.register(lambda: Path(cache).unlink(missing_ok=True))
        _set("GDK_PIXBUF_MODULE_FILE", cache)


def _registry(root: Path) -> str:
    """Where GStreamer notes what its plugins can do. Not in the file of the system's own GStreamer."""
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "pi-mc-launcher"
    try:
        cache.mkdir(parents=True, exist_ok=True)
    except OSError:
        cache = Path(tempfile.gettempdir())
    return str(cache / f"gstreamer-{hashlib.sha256(str(root).encode()).hexdigest()[:8]}.bin")


def child_env() -> Dict[str, str]:
    """Environment for programs we start, without this app's own settings."""
    env = os.environ.copy()
    for name, value in _original.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    return env


def launch_command(launcher_py: Path) -> List[str]:
    """The command that starts this launcher again, for desktop shortcuts."""
    bundle = os.environ.get("PIMC_BUNDLE")
    if IS_WINDOWS and bundle:
        return [str(Path(bundle) / "bin" / "PiMC-Launcher.exe")]
    appimage = os.environ.get("APPIMAGE")
    if _original and appimage:
        return [appimage]
    return ["python3", str(launcher_py)]
