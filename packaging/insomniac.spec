# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller specification for Insomniac (Windows, macOS, Linux)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

SPEC_DIR = Path(SPECPATH).resolve()
ROOT_DIR = SPEC_DIR.parent
ASSETS_DIR = ROOT_DIR / "insomniac" / "assets"

init_text = (ROOT_DIR / "insomniac" / "__init__.py").read_text(encoding="utf-8")
ver_match = re.search(r'__version__\s*=\s*"([^"]+)"', init_text)
APP_VERSION = ver_match.group(1) if ver_match else "1.0.0"

IS_WINDOWS = sys.platform.startswith("win")
IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

if IS_WINDOWS:
    APP_ICON = str(ASSETS_DIR / "insomniac.ico")
    EXE_NAME = "Insomniac"
    VERSION_FILE = str(SPEC_DIR / "windows" / "version_info.txt")
elif IS_MACOS:
    APP_ICON = str(ASSETS_DIR / "insomniac.icns")
    EXE_NAME = "Insomniac"
    VERSION_FILE = None
else:
    APP_ICON = str(ASSETS_DIR / "insomniac.png")
    EXE_NAME = "insomniac"
    VERSION_FILE = None

# Bundle all icon and SVG assets into insomniac/assets inside the frozen application
datas = [
    (str(ASSETS_DIR / "insomniac.png"), "insomniac/assets"),
    (str(ASSETS_DIR / "insomniac.ico"), "insomniac/assets"),
    (str(ASSETS_DIR / "insomniac.icns"), "insomniac/assets"),
    (str(ASSETS_DIR / "insomniac.svg"), "insomniac/assets"),
    (str(ASSETS_DIR / "cup-empty.svg"), "insomniac/assets"),
    (str(ASSETS_DIR / "cup-full-steam.svg"), "insomniac/assets"),
    (str(ASSETS_DIR / "icons"), "insomniac/assets/icons"),
]

hiddenimports = [
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
    "PySide6.QtWidgets",
]
if IS_LINUX:
    hiddenimports.append("dbus")

a = Analysis(
    [str(ROOT_DIR / "main.py")],
    pathex=[str(ROOT_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "test"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe_kwargs = dict(
    name=EXE_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=APP_ICON,
)
if VERSION_FILE and Path(VERSION_FILE).is_file():
    exe_kwargs["version"] = VERSION_FILE

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    **exe_kwargs,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=EXE_NAME,
)

if IS_MACOS:
    app = BUNDLE(
        coll,
        name="Insomniac.app",
        icon=APP_ICON,
        bundle_identifier="io.github.asteng88.insomniac",
        version=APP_VERSION,
        info_plist={
            "CFBundleName": "Insomniac",
            "CFBundleDisplayName": "Insomniac",
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "CFBundlePackageType": "APPL",
            "CFBundleIconFile": "insomniac.icns",
            "NSHighResolutionCapable": True,
            "LSUIElement": True,
            "LSMinimumSystemVersion": "12.0",
            "NSHumanReadableCopyright": "Copyright © Station 88 (asteng88). MIT License.",
        },
    )
