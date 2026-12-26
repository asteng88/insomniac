from __future__ import annotations

import os
import platform
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

SUPPORTED_PLATFORMS = ("windows", "macos", "linux")
GNOME_APPINDICATOR_UUID = "appindicatorsupport@rgcjonas.gmail.com"


class UnsupportedEnvironmentError(RuntimeError):
    """Raised when Insomniac is launched on an unsupported operating system."""


@dataclass(frozen=True)
class EnvironmentInfo:
    os_id: str
    os_name: str
    os_version: str
    desktop: str  # e.g. "Windows", "macOS", "KDE", "GNOME", "XFCE", "Linux"
    session_type: str  # "win32", "aqua", "wayland", "x11", or "unknown"

    @property
    def platform_family(self) -> str:
        if self.os_id == "windows":
            return "windows"
        if self.os_id == "macos":
            return "macos"
        return "linux"

    @property
    def desktop_label(self) -> str:
        labels = {
            "KDE": "KDE Plasma",
            "GNOME": "GNOME",
            "XFCE": "Xfce",
            "CINNAMON": "Cinnamon",
            "MATE": "MATE",
            "LXQT": "LXQt",
            "HYPRLAND": "Hyprland",
            "SWAY": "Sway",
            "Windows": "Windows",
            "macOS": "macOS",
            "Linux": "Linux Desktop",
        }
        return labels.get(self.desktop, self.desktop)

    @property
    def summary(self) -> str:
        version_part = f" {self.os_version}" if self.os_version else ""
        if self.platform_family in ("windows", "macos"):
            return f"{self.os_name}{version_part}"
        session_part = (
            f" ({self.session_type})"
            if self.session_type and self.session_type != "unknown"
            else ""
        )
        return f"{self.os_name}{version_part} • {self.desktop_label}{session_part}"


def parse_os_release(os_release_path: Optional[Path] = None) -> dict[str, str]:
    """Reads /etc/os-release (or /usr/lib/os-release) into a key-value dictionary."""
    candidates = (
        [os_release_path]
        if os_release_path is not None
        else [
            Path("/etc/os-release"),
            Path("/usr/lib/os-release"),
        ]
    )
    data: dict[str, str] = {}
    for path in candidates:
        if path is not None and path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                    value = value[1:-1]
                data[key.strip()] = value
            break
    return data


def _classify_desktop_token(raw_value: str) -> Optional[str]:
    for part in raw_value.split(":"):
        token = Path(part.strip()).stem.lower()
        if not token:
            continue
        if token in ("kde", "plasma", "plasmawayland", "plasmax11") or token.startswith(
            ("kde-", "plasma-", "plasma")
        ):
            return "KDE"
        if token == "gnome" or token.startswith("gnome-") or token == "ubuntu":
            return "GNOME"
        if token == "xfce" or token.startswith("xfce"):
            return "XFCE"
        if "cinnamon" in token:
            return "CINNAMON"
        if token == "mate" or token.startswith("mate-"):
            return "MATE"
        if token == "lxqt":
            return "LXQt"
        if token == "hyprland":
            return "HYPRLAND"
        if token == "sway":
            return "SWAY"
    return None


def detect_desktop_environment(
    env: Optional[Mapping[str, str]] = None,
    *,
    platform_name: Optional[str] = None,
) -> Optional[str]:
    """Detects the active desktop environment on Linux, Windows, or macOS."""
    plat = (platform_name if platform_name is not None else sys.platform).lower()
    if plat.startswith("win"):
        return "Windows"
    if plat == "darwin":
        return "macOS"

    environ = env if env is not None else os.environ

    for var in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION"):
        raw = environ.get(var, "")
        if raw:
            detected = _classify_desktop_token(raw)
            if detected is not None:
                return detected

    if environ.get("KDE_FULL_SESSION", "").lower() in ("true", "1", "yes"):
        return "KDE"
    if environ.get("GNOME_DESKTOP_SESSION_ID"):
        return "GNOME"

    # Preserve raw desktop name if set on another Linux desktop environment
    fallback = (
        environ.get("XDG_CURRENT_DESKTOP")
        or environ.get("XDG_SESSION_DESKTOP")
        or environ.get("DESKTOP_SESSION")
        or ""
    ).strip()
    if fallback:
        return fallback.split(":")[0].strip()

    return None


def validate_environment(
    *,
    platform_name: Optional[str] = None,
    os_release_path: Optional[Path] = None,
    env: Optional[Mapping[str, str]] = None,
) -> EnvironmentInfo:
    """Detects and validates the host environment (Windows, macOS, or Linux)."""
    plat = (platform_name if platform_name is not None else sys.platform).lower()

    if plat.startswith("win"):
        win_ver = ""
        try:
            win_ver = platform.release() or platform.version()
        except Exception:
            win_ver = ""
        return EnvironmentInfo(
            os_id="windows",
            os_name="Windows",
            os_version=win_ver.strip(),
            desktop="Windows",
            session_type="win32",
        )

    if plat == "darwin":
        mac_ver = ""
        try:
            mac_ver = platform.mac_ver()[0] or platform.release()
        except Exception:
            mac_ver = ""
        return EnvironmentInfo(
            os_id="macos",
            os_name="macOS",
            os_version=mac_ver.strip(),
            desktop="macOS",
            session_type="aqua",
        )

    if plat.startswith("linux"):
        os_info = parse_os_release(os_release_path)
        os_id = os_info.get("ID", "").strip().lower() or "linux"
        os_name = os_info.get("NAME") or os_info.get("PRETTY_NAME") or "Linux"
        os_version = os_info.get("VERSION_ID", "").strip()

        environ = env if env is not None else os.environ
        desktop = detect_desktop_environment(environ, platform_name=plat) or "Linux"
        session_type = (environ.get("XDG_SESSION_TYPE") or "unknown").strip().lower()
        return EnvironmentInfo(
            os_id=os_id,
            os_name=os_name,
            os_version=os_version,
            desktop=desktop,
            session_type=session_type,
        )

    raise UnsupportedEnvironmentError(
        f"Insomniac supports Windows, macOS, and Linux (detected platform: {plat})."
    )
