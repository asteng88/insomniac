#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST_DIR="${1:-$ROOT_DIR/dist/insomniac}"
VERSION="${2:-1.0.0}"
ARCH="${3:-x86_64}"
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

APPDIR="$WORK_DIR/Insomniac.AppDir"
mkdir -p \
  "$APPDIR/usr/bin" \
  "$APPDIR/usr/lib/insomniac" \
  "$APPDIR/usr/share/applications" \
  "$APPDIR/usr/share/metainfo" \
  "$APPDIR/usr/share/icons/hicolor/scalable/apps" \
  "$APPDIR/usr/share/icons/hicolor/scalable/status"

cp -a "$DIST_DIR/." "$APPDIR/usr/lib/insomniac/"
ln -s ../lib/insomniac/insomniac "$APPDIR/usr/bin/insomniac"

# Desktop & AppStream metadata
cp "$LINUX_PKG_DIR/insomniac.desktop" "$APPDIR/insomniac.desktop"
cp "$LINUX_PKG_DIR/insomniac.desktop" "$APPDIR/usr/share/applications/insomniac.desktop"
cp "$LINUX_PKG_DIR/io.github.asteng88.insomniac.metainfo.xml" \
   "$APPDIR/usr/share/metainfo/io.github.asteng88.insomniac.metainfo.xml"
cp "$LINUX_PKG_DIR/io.github.asteng88.insomniac.metainfo.xml" \
   "$APPDIR/usr/share/metainfo/insomniac.appdata.xml"

# High-resolution icons (AppImage root icon + .DirIcon + full hicolor theme)
cp "$ASSETS_DIR/icons/insomniac-256.png" "$APPDIR/insomniac.png"
cp "$ASSETS_DIR/icons/insomniac-256.png" "$APPDIR/.DirIcon"
cp "$ASSETS_DIR/insomniac.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/insomniac.svg"
cp "$ASSETS_DIR/cup-empty.svg" "$APPDIR/usr/share/icons/hicolor/scalable/status/insomniac-cup-empty.svg"
cp "$ASSETS_DIR/cup-full-steam.svg" "$APPDIR/usr/share/icons/hicolor/scalable/status/insomniac-cup-active.svg"

for sz in 16 24 32 48 64 128 256 512; do
  install -D -m 0644 \
    "$ASSETS_DIR/icons/insomniac-${sz}.png" \
    "$APPDIR/usr/share/icons/hicolor/${sz}x${sz}/apps/insomniac.png"
done

cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "$HERE/usr/lib/insomniac/insomniac" --minimized "$@"
EOF
chmod +x "$APPDIR/AppRun"

APPIMAGETOOL="${APPIMAGETOOL:-appimagetool}"
OUT_FILE="$OUT_DIR/Insomniac-${VERSION}-linux-${ARCH}.AppImage"
rm -f "$OUT_FILE"

APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$ARCH" "$APPIMAGETOOL" "$APPDIR" "$OUT_FILE"
chmod +x "$OUT_FILE"
echo "Built Linux AppImage: $OUT_FILE"
