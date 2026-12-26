#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_BUNDLE="${1:-$ROOT_DIR/dist/Insomniac.app}"
VERSION="${2:-1.0.0}"
ARCH="${3:-$(uname -m)}"
OUT_DIR="${4:-$ROOT_DIR/release-artifacts}"

ICNS_PATH="$ROOT_DIR/insomniac/assets/insomniac.icns"

if [[ ! -d "$APP_BUNDLE" ]]; then
  echo "Error: macOS app bundle not found at $APP_BUNDLE" >&2
  exit 1
fi

APP_BUNDLE="$(cd "$APP_BUNDLE" && pwd)"

if [[ ! -f "$ICNS_PATH" ]]; then
  echo "Error: High-resolution macOS icon not found at $ICNS_PATH" >&2
  exit 1
fi

# Ensure high-res .icns is embedded inside the .app bundle Resources
mkdir -p "$APP_BUNDLE/Contents/Resources"
cp "$ICNS_PATH" "$APP_BUNDLE/Contents/Resources/insomniac.icns"

# Ad-hoc codesign so macOS Gatekeeper / local installs work cleanly
if command -v codesign >/dev/null 2>&1; then
  codesign --force --deep --sign - "$APP_BUNDLE" || true
fi

mkdir -p "$OUT_DIR"
DMG_NAME="Insomniac-${VERSION}-macos-${ARCH}.dmg"
DMG_PATH="$OUT_DIR/$DMG_NAME"
rm -f "$DMG_PATH"

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

cp -R "$APP_BUNDLE" "$STAGE_DIR/Insomniac.app"
ln -s /Applications "$STAGE_DIR/Applications"

if command -v create-dmg >/dev/null 2>&1; then
  create-dmg \
    --volname "Insomniac ${VERSION}" \
    --volicon "$ICNS_PATH" \
    --window-pos 200 120 \
    --window-size 600 400 \
    --icon-size 128 \
    --icon "Insomniac.app" 165 185 \
    --hide-extension "Insomniac.app" \
    --app-drop-link 435 185 \
    --no-internet-enable \
    "$DMG_PATH" \
    "$STAGE_DIR"
else
  # Reliable fallback using native hdiutil with custom volume icon
  cp "$ICNS_PATH" "$STAGE_DIR/.VolumeIcon.icns"
  if command -v SetFile >/dev/null 2>&1; then
    SetFile -c icnC "$STAGE_DIR/.VolumeIcon.icns" || true
  fi
  hdiutil create \
    -volname "Insomniac ${VERSION}" \
    -srcfolder "$STAGE_DIR" \
    -ov \
    -format UDZO \
    "$DMG_PATH"
fi

echo "Built macOS DMG: $DMG_PATH"
