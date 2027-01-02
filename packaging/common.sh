# Shared by the build scripts. Usage: build-*.sh [VERSION]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ID=dev.local.PiMcLauncher
VERSION="${1:-$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/src/pi_mc_launcher/__init__.py")}"
[[ "$VERSION" =~ ^[0-9][0-9A-Za-z.+~-]*$ ]] || { echo "Bad version: $VERSION" >&2; exit 1; }
DIST="$ROOT/dist"
mkdir -p "$DIST" "$ROOT/build"
umask 022

# Copy the program into $1/usr/share/pimc-launcher, with its desktop entry and icon
install_app() {
    local app="$1/usr/share/pimc-launcher"
    mkdir -p "$app/src/pi_mc_launcher" "$1/usr/share/applications" "$1/usr/share/icons/hicolor/scalable/apps"
    install -m755 "$ROOT/launcher.py" "$app/launcher.py"
    (cd "$ROOT/src" && find pi_mc_launcher -name '*.py' -exec install -Dm644 {} "$app/src/{}" \;)
    local jar
    for jar in pi-client-mc26.jar pi-client-mc1.21.11.jar; do
        [[ -f "$ROOT/src/pi_mc_launcher/$jar" ]] || { echo "Run packaging/build_client.py first" >&2; exit 1; }
        install -m644 "$ROOT/src/pi_mc_launcher/$jar" "$app/src/pi_mc_launcher/"
    done
    sed -i "s/^__version__ = .*/__version__ = \"$VERSION\"/" "$app/src/pi_mc_launcher/__init__.py"
    install -m644 "$ROOT/packaging/$APP_ID.desktop" "$1/usr/share/applications/"
    install -m644 "$ROOT/packaging/$APP_ID.svg" "$1/usr/share/icons/hicolor/scalable/apps/"
}
