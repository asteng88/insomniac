#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST_DIR="${1:-$ROOT_DIR/dist/insomniac}"
VERSION="${2:-1.0.0}"
RPM_ARCH="${3:-x86_64}"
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

TOPDIR="$WORK_DIR/rpmbuild"
mkdir -p "$TOPDIR"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}

cat > "$TOPDIR/SPECS/insomniac.spec" <<EOF
%global debug_package %{nil}
%global _build_id_links none
%global __brp_check_rpaths %{nil}
%global __brp_strip %{nil}
%global __brp_strip_comment_note %{nil}
%global __brp_strip_static_archive %{nil}
%global __brp_mangle_shebangs %{nil}
AutoReqProv:    no

Name:           insomniac
Version:        ${VERSION}
Release:        1
Summary:        Cross-platform system tray keep-awake utility
License:        MIT
URL:            https://github.com/asteng88/insomniac
Vendor:         Station 88
Requires:       hicolor-icon-theme

%description
Insomniac is a lightweight system tray utility that keeps your screen awake
and prevents your computer from going to sleep.

%install
install -d -m 0755 %{buildroot}/opt/insomniac
cp -a "${DIST_DIR}/." %{buildroot}/opt/insomniac/
chmod 0755 %{buildroot}/opt/insomniac/insomniac

install -d -m 0755 %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/insomniac <<'LAUNCHER'
#!/usr/bin/env bash
exec /opt/insomniac/insomniac --minimized "\$@"
LAUNCHER
chmod 0755 %{buildroot}%{_bindir}/insomniac

install -D -m 0644 "${LINUX_PKG_DIR}/insomniac.desktop" \
  %{buildroot}%{_datadir}/applications/insomniac.desktop
install -D -m 0644 "${LINUX_PKG_DIR}/io.github.asteng88.insomniac.metainfo.xml" \
  %{buildroot}%{_datadir}/metainfo/io.github.asteng88.insomniac.metainfo.xml

install -D -m 0644 "${ASSETS_DIR}/insomniac.svg" \
  %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/insomniac.svg
install -D -m 0644 "${ASSETS_DIR}/cup-empty.svg" \
  %{buildroot}%{_datadir}/icons/hicolor/scalable/status/insomniac-cup-empty.svg
install -D -m 0644 "${ASSETS_DIR}/cup-full-steam.svg" \
  %{buildroot}%{_datadir}/icons/hicolor/scalable/status/insomniac-cup-active.svg"

for sz in 16 24 32 48 64 128 256 512; do
  install -D -m 0644 "${ASSETS_DIR}/icons/insomniac-\${sz}.png" \
    "%{buildroot}%{_datadir}/icons/hicolor/\${sz}x\${sz}/apps/insomniac.png"
done

install -D -m 0644 "${ROOT_DIR}/LICENSE" %{buildroot}%{_datadir}/licenses/%{name}/LICENSE
install -D -m 0644 "${ROOT_DIR}/README.md" %{buildroot}%{_datadir}/doc/%{name}/README.md

%post
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q %{_datadir}/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t -q %{_datadir}/icons/hicolor || true
fi

%postun
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q %{_datadir}/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t -q %{_datadir}/icons/hicolor || true
fi

%files
%{_datadir}/licenses/%{name}/LICENSE
%{_datadir}/doc/%{name}/README.md
/opt/insomniac
%{_bindir}/insomniac
%{_datadir}/applications/insomniac.desktop
%{_datadir}/metainfo/io.github.asteng88.insomniac.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/insomniac.svg
%{_datadir}/icons/hicolor/scalable/status/insomniac-cup-empty.svg
%{_datadir}/icons/hicolor/scalable/status/insomniac-cup-active.svg
%{_datadir}/icons/hicolor/*/apps/insomniac.png
EOF

rpmbuild -bb \
  --define "_topdir ${TOPDIR}" \
  --target "${RPM_ARCH}" \
  "$TOPDIR/SPECS/insomniac.spec"

BUILT_RPM="$(find "$TOPDIR/RPMS" -name '*.rpm' | head -n1)"
OUT_FILE="$OUT_DIR/insomniac-${VERSION}-1.${RPM_ARCH}.rpm"
cp "$BUILT_RPM" "$OUT_FILE"
echo "Built RPM package: $OUT_FILE"
