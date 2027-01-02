#!/usr/bin/env bash
# Build dist/pimc-launcher_VERSION_all.deb
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
PKG="$(mktemp -d "$ROOT/build/deb.XXXXXX")"
chmod 755 "$PKG"
install_app "$PKG"
mkdir -p "$PKG/DEBIAN" "$PKG/usr/bin" "$PKG/usr/share/doc/pimc-launcher"
install -m644 "$ROOT/README.md" "$PKG/usr/share/doc/pimc-launcher/"

cat > "$PKG/usr/bin/pimc-launcher" <<'SH'
#!/bin/sh
exec /usr/bin/python3 /usr/share/pimc-launcher/launcher.py "$@"
SH
chmod 755 "$PKG/usr/bin/pimc-launcher"

cat > "$PKG/DEBIAN/control" <<CTL
Package: pimc-launcher
Version: $VERSION
Section: games
Priority: optional
Architecture: all
Maintainer: chezz24133 <237133980+chezz24133@users.noreply.github.com>
Installed-Size: $(du -sk "$PKG/usr" | cut -f1)
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, python3-cairo, python3-cryptography, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.5), gir1.2-gdkpixbuf-2.0, ca-certificates
Recommends: librsvg2-common, webp-pixbuf-loader, xdg-utils, gir1.2-gstreamer-1.0, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, gstreamer1.0-plugins-bad, gstreamer1.0-libav, gstreamer1.0-pipewire
Suggests: yt-dlp
Homepage: https://github.com/chezz24133/pi-mc-launcher
Description: Minecraft: Java Edition launcher for Raspberry Pi and other computers
 Runs Vanilla, Fabric, Quilt, Forge and NeoForge on ARM and x86 Linux, with profiles,
 mods and modpacks from Modrinth, world backups and snapshots.
 .
 Not an official Minecraft product. Not approved by or associated with Mojang
 or Microsoft.
CTL

cat > "$PKG/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    python3 -m compileall -q /usr/share/pimc-launcher/src || true
fi
SH
cat > "$PKG/DEBIAN/prerm" <<'SH'
#!/bin/sh
set -e
find /usr/share/pimc-launcher -name '*.pyc' -delete
find /usr/share/pimc-launcher -name __pycache__ -type d -empty -delete
SH
chmod 755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/prerm"

dpkg-deb --root-owner-group --build "$PKG" "$DIST/pimc-launcher_${VERSION}_all.deb"
