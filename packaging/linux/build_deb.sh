#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST_DIR="${1:-$ROOT_DIR/dist/insomniac}"
VERSION="${2:-1.0.0}"
DEB_ARCH="${3:-amd64}"
OUT_DIR="${4:-$ROOT_DIR/release-artifacts}"

ASSETS_DIR="$ROOT_DIR/insomniac/assets"
LINUX_PKG_DIR="$ROOT_DIR/packaging/linux"

if [[ ! -d "$DIST_DIR" ]]; then
  echo "Error: PyInstaller dist directory not found at $DIST_DIR" >&2
  exit 1
fi

DIST_DIR="$(cd "$DIST_DIR" && pwd)"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

PKG_ROOT="$WORK_DIR/insomniac_${VERSION}_${DEB_ARCH}"
mkdir -p \
  "$PKG_ROOT/DEBIAN" \
  "$PKG_ROOT/opt/insomniac" \
  "$PKG_ROOT/usr/bin" \
  "$PKG_ROOT/usr/share/applications" \
  "$PKG_ROOT/usr/share/metainfo" \
  "$PKG_ROOT/usr/share/doc/insomniac" \
  "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps" \
  "$PKG_ROOT/usr/share/icons/hicolor/scalable/status"

cp -a "$DIST_DIR/." "$PKG_ROOT/opt/insomniac/"
chmod 0755 "$PKG_ROOT/opt/insomniac/insomniac"

cat > "$PKG_ROOT/usr/bin/insomniac" <<'EOF'
#!/usr/bin/env bash
exec /opt/insomniac/insomniac --minimized "$@"
EOF
chmod 0755 "$PKG_ROOT/usr/bin/insomniac"

cp "$LINUX_PKG_DIR/insomniac.desktop" "$PKG_ROOT/usr/share/applications/insomniac.desktop"
cp "$LINUX_PKG_DIR/io.github.asteng88.insomniac.metainfo.xml" \
   "$PKG_ROOT/usr/share/metainfo/io.github.asteng88.insomniac.metainfo.xml"
cp "$ROOT_DIR/LICENSE" "$PKG_ROOT/usr/share/doc/insomniac/copyright"

# High-resolution PNG + scalable SVG icons in standard hicolor icon theme
cp "$ASSETS_DIR/insomniac.svg" "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/insomniac.svg"
cp "$ASSETS_DIR/cup-empty.svg" "$PKG_ROOT/usr/share/icons/hicolor/scalable/status/insomniac-cup-empty.svg"
cp "$ASSETS_DIR/cup-full-steam.svg" "$PKG_ROOT/usr/share/icons/hicolor/scalable/status/insomniac-cup-active.svg"

for sz in 16 24 32 48 64 128 256 512; do
  install -D -m 0644 \
    "$ASSETS_DIR/icons/insomniac-${sz}.png" \
    "$PKG_ROOT/usr/share/icons/hicolor/${sz}x${sz}/apps/insomniac.png"
done

INSTALLED_SIZE="$(du -sk "$PKG_ROOT" | awk '{print $1}')"

cat > "$PKG_ROOT/DEBIAN/control" <<EOF
Package: insomniac
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${DEB_ARCH}
Installed-Size: ${INSTALLED_SIZE}
Depends: libegl1, libgl1, libxkbcommon0, libdbus-1-3, hicolor-icon-theme
Maintainer: asteng88 <asteng88@msn.com>
Homepage: https://github.com/asteng88/insomniac
Description: Cross-platform system tray keep-awake utility
 Insomniac runs minimized in your system tray to keep your screen awake
 and prevent your computer from going to sleep.
EOF

cat > "$PKG_ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t -q /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "$PKG_ROOT/DEBIAN/postinst"

cat > "$PKG_ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t -q /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "$PKG_ROOT/DEBIAN/postrm"

OUT_FILE="$OUT_DIR/insomniac_${VERSION}_${DEB_ARCH}.deb"
rm -f "$OUT_FILE"
dpkg-deb --build --root-owner-group "$PKG_ROOT" "$OUT_FILE"
echo "Built Debian package: $OUT_FILE"
