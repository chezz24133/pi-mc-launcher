#!/usr/bin/env bash
# Build dist/PiMC-Launcher-VERSION-MACHINE.AppImage from this system's Python and GTK.
# Meant for Debian 13 on arm64 or x86_64, for the same processor; .github/workflows/release.yml lists the packages it needs.
# RUNTIME: path to runtime-MACHINE from https://github.com/AppImage/type2-runtime
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
MACHINE="$(uname -m)"
case "$MACHINE" in
    aarch64) LOADER=/lib/ld-linux-aarch64.so.1 ;;
    x86_64) LOADER=/lib64/ld-linux-x86-64.so.2 ;;
    *) echo "This must run on arm64 or x86_64." >&2; exit 1 ;;
esac

APPDIR="$(mktemp -d "$ROOT/build/AppDir.XXXXXX")"
chmod 755 "$APPDIR"
LIBDIR=/usr/lib/$MACHINE-linux-gnu
PYVER="$(/usr/bin/python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
install_app "$APPDIR"
U="$APPDIR/usr"
B="$U/lib/bundle"
mkdir -p "$B" "$U/bin" "$U/lib/girepository-1.0" "$U/lib/gio-modules" "$U/lib/pixbuf-loaders" "$U/lib/gstreamer-1.0" \
    "$U/lib/python3/dist-packages" "$U/share/glib-2.0/schemas"

echo "== Python $PYVER"
install -m755 "$(readlink -f /usr/bin/python3)" "$U/bin/python3"
tar -C /usr/lib --exclude=__pycache__ --exclude='config-*' --exclude=EXTERNALLY-MANAGED --exclude=sitecustomize.py \
    --exclude="python$PYVER"/{test,idlelib,tkinter,turtledemo,ensurepip,pydoc_data} \
    -c "python$PYVER" | tar -C "$U/lib" -x
(cd /usr/lib/python3/dist-packages && tar --exclude=__pycache__ -hc gi cairo cryptography _cffi_backend.*.so) | tar -C "$U/lib/python3/dist-packages" -x

echo "== GTK data"
for t in Gtk-4.0 Gdk-4.0 Gsk-4.0 Adw-1 GdkPixbuf-2.0 Gio-2.0 GioUnix-2.0 GLib-2.0 GLibUnix-2.0 GObject-2.0 \
    GModule-2.0 Gst-1.0 Graphene-1.0 Pango-1.0 PangoCairo-1.0 HarfBuzz-0.0 cairo-1.0 freetype2-2.0; do
    for d in $LIBDIR/girepository-1.0 /usr/lib/girepository-1.0; do
        if [ -f "$d/$t.typelib" ]; then cp -L "$d/$t.typelib" "$U/lib/girepository-1.0/"; fi
    done
done
cp /usr/share/glib-2.0/schemas/org.gtk.gtk4.*.xml "$U/share/glib-2.0/schemas/"
COMPILE="$(command -v glib-compile-schemas || echo $LIBDIR/glib-2.0/glib-compile-schemas)"
"$COMPILE" "$U/share/glib-2.0/schemas"
tar -C /usr/share/icons --exclude=Adwaita/cursors -c Adwaita | tar -C "$U/share/icons" -x
cp /usr/share/icons/hicolor/index.theme "$U/share/icons/hicolor/"
cp -L /etc/ssl/certs/ca-certificates.crt "$U/share/ca-certificates.crt"

echo "== Image formats"
cp -L $LIBDIR/gdk-pixbuf-2.0/2.10.0/loaders/*.so "$U/lib/pixbuf-loaders/"
$LIBDIR/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders "$U"/lib/pixbuf-loaders/*.so |
    sed "s#$APPDIR#@BUNDLE@#g" > "$U/lib/pixbuf-loaders.cache.in"
grep -q '"webp"' "$U/lib/pixbuf-loaders.cache.in" || { echo "WebP support is missing" >&2; exit 1; }

echo "== Sound and video"
for p in $(cat "$ROOT/packaging/gst-plugins.txt"); do
    if [ -f "$LIBDIR/gstreamer-1.0/libgst$p.so" ]; then cp -L "$LIBDIR/gstreamer-1.0/libgst$p.so" "$U/lib/gstreamer-1.0/"; fi
done
for p in playback soup openh264 faad vpx isomp4 hls jpeg; do
    [ -f "$U/lib/gstreamer-1.0/libgst$p.so" ] || { echo "The GStreamer plugin $p is missing" >&2; exit 1; }
done
cp -L $LIBDIR/gio/modules/libgiognutls.so "$U/lib/gio-modules/"
cp -L $LIBDIR/libsoup-3.0.so.0 $LIBDIR/libgstreamer-1.0.so.0 "$B/" # loaded by name

echo "== Libraries"
# Everything the parts above link to, including libc, so it also runs on older systems
cp -L $LIBDIR/libgtk-4.so.1 $LIBDIR/libadwaita-1.so.0 "$B/"
find "$U" -type f \( -name '*.so' -o -name '*.so.*' -o -path '*/bin/python3' \) -print0 |
    xargs -0 -n1 ldd 2>/dev/null | awk '$2 == "=>" && $3 ~ /^\// {print $3}' | sort -u > "$ROOT/build/libs.txt" || true
[ "$(wc -l < "$ROOT/build/libs.txt")" -gt 40 ] || { echo "Too few libraries found" >&2; exit 1; }
while read -r lib; do
    [ -e "$B/$(basename "$lib")" ] || cp -L "$lib" "$B/"
done < "$ROOT/build/libs.txt"
install -m755 "$(readlink -f "$LOADER")" "$B/$(basename "$LOADER")"

PY="/usr/bin/python3 -m compileall -q --invalidation-mode unchecked-hash"
$PY "$U/lib/python$PYVER" "$U/lib/python3" "$U/share/pimc-launcher/src" || true

sed "s#@LOADER@#$(basename "$LOADER")#" "$ROOT/packaging/AppRun" > "$APPDIR/AppRun"
chmod 755 "$APPDIR/AppRun"
cp "$ROOT/packaging/$APP_ID.desktop" "$ROOT/packaging/$APP_ID.svg" "$APPDIR/"
ln -s "$APP_ID.svg" "$APPDIR/.DirIcon"
echo "X-AppImage-Version=$VERSION" >> "$APPDIR/$APP_ID.desktop"
du -sh "$APPDIR"

[ -n "${RUNTIME:-}" ] || { echo "RUNTIME is not set, so only $APPDIR was made."; exit 0; }
OUT="$DIST/PiMC-Launcher-$VERSION-$MACHINE.AppImage"
mksquashfs "$APPDIR" "$APPDIR.squashfs" -root-owned -noappend -comp zstd -Xcompression-level 19 -quiet -no-progress
cat "$RUNTIME" "$APPDIR.squashfs" > "$OUT"
chmod 755 "$OUT"
ls -lh "$OUT"
