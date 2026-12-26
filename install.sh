#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "Error: install.sh is for Linux source installs. Use the Windows (.exe) or macOS (.dmg) installer from GitHub Releases." >&2
  exit 1
fi

# Verify Python runtime dependencies
MISSING_MODS=()
python3 -c "import PySide6" >/dev/null 2>&1 || MISSING_MODS+=("PySide6")
if [[ "${#MISSING_MODS[@]}" -gt 0 ]]; then
  echo "Warning: Missing Python modules: ${MISSING_MODS[*]}" >&2
  echo "Install via your distro package manager (e.g. 'sudo dnf install -y python3-pyside6 python3-dbus' on Fedora, or 'pip install PySide6')." >&2
fi

DESKTOP_ENV="${XDG_CURRENT_DESKTOP:-${XDG_SESSION_DESKTOP:-${DESKTOP_SESSION:-}}}"
DESKTOP_LOWER="${DESKTOP_ENV,,}"
if [[ "$DESKTOP_LOWER" == *gnome* ]] || command -v gnome-shell >/dev/null 2>&1; then
  APPINDICATOR_UUID="appindicatorsupport@rgcjonas.gmail.com"
  if [[ -d "/usr/share/gnome-shell/extensions/$APPINDICATOR_UUID" || -d "$HOME/.local/share/gnome-shell/extensions/$APPINDICATOR_UUID" ]]; then
    if command -v gnome-extensions >/dev/null 2>&1; then
      gnome-extensions enable "$APPINDICATOR_UUID" 2>/dev/null || true
    fi
  else
    echo "Note (GNOME): To display the coffee cup icon in the GNOME top bar, install and enable AppIndicator:" >&2
    echo "  gnome-extensions enable $APPINDICATOR_UUID" >&2
  fi
fi

mkdir -p "$HOME/.local/bin" \
         "$HOME/.local/share/applications" \
         "$HOME/.local/share/icons/hicolor/scalable/apps" \
         "$HOME/.local/share/icons/hicolor/scalable/status"

cat > "$HOME/.local/bin/insomniac" <<EOF
#!/usr/bin/env bash
exec python3 "$REPO_DIR/main.py" --minimized "\$@"
EOF
chmod +x "$HOME/.local/bin/insomniac"

# Install high-resolution PNG icons (16..512) + scalable SVG + tray status SVGs
for sz in 16 24 32 48 64 128 256 512; do
  if [[ -f "$REPO_DIR/insomniac/assets/icons/insomniac-${sz}.png" ]]; then
    mkdir -p "$HOME/.local/share/icons/hicolor/${sz}x${sz}/apps"
    cp "$REPO_DIR/insomniac/assets/icons/insomniac-${sz}.png" \
       "$HOME/.local/share/icons/hicolor/${sz}x${sz}/apps/insomniac.png"
  fi
done

cp "$REPO_DIR/insomniac/assets/insomniac.svg" \
   "$HOME/.local/share/icons/hicolor/scalable/apps/insomniac.svg"
cp "$REPO_DIR/insomniac/assets/cup-empty.svg" \
   "$HOME/.local/share/icons/hicolor/scalable/status/insomniac-cup-empty.svg"
cp "$REPO_DIR/insomniac/assets/cup-full-steam.svg" \
   "$HOME/.local/share/icons/hicolor/scalable/status/insomniac-cup-active.svg"

cat > "$HOME/.local/share/applications/insomniac.desktop" <<EOF
[Desktop Entry]
Name=Insomniac
Comment=Keep your screen awake and prevent your computer from going to sleep
GenericName=Keep Awake Utility
Exec=python3 "$REPO_DIR/main.py" --minimized
Icon=insomniac
Type=Application
Terminal=false
Categories=Utility;
Keywords=caffeine;awake;sleep;screen;coffee;inhibit;
StartupNotify=false
StartupWMClass=insomniac
EOF

update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
kbuildsycoca6 2>/dev/null || true

echo "Installed Insomniac for Linux!"
echo "Launch from Utilities -> Insomniac or run: insomniac (always starts minimized in the system tray)"
