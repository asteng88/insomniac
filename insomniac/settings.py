from __future__ import annotations

import json
import os
import plistlib
import shlex
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

MACOS_LAUNCH_AGENT_LABEL = "io.github.asteng88.insomniac"
WINDOWS_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WINDOWS_RUN_VALUE = "Insomniac"


def get_default_config_path(platform_name: Optional[str] = None) -> Path:
    plat = (platform_name if platform_name is not None else sys.platform).lower()
    if plat.startswith("win"):
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "Insomniac" / "settings.json"
    if plat == "darwin":
        return Path.home() / "Library" / "Application Support" / "Insomniac" / "settings.json"
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else Path.home() / ".config"
    return base / "insomniac" / "settings.json"


def get_default_autostart_path(platform_name: Optional[str] = None) -> Path:
    plat = (platform_name if platform_name is not None else sys.platform).lower()
    if plat == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / f"{MACOS_LAUNCH_AGENT_LABEL}.plist"
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else Path.home() / ".config"
    return base / "autostart" / "insomniac.desktop"


DEFAULT_CONFIG_PATH = get_default_config_path()
DEFAULT_AUTOSTART_PATH = get_default_autostart_path()


def _format_exec_arg(value: str) -> str:
    if any(ch in value for ch in (" ", "\t", '"', "'", "\\")):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def build_default_exec_args() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--minimized"]
    main_script = Path(__file__).resolve().parent.parent / "main.py"
    return [sys.executable, str(main_script), "--minimized"]


def build_default_exec_command() -> str:
    return " ".join(_format_exec_arg(part) for part in build_default_exec_args())


@dataclass
class InsomniacSettings:
    start_active: bool = False
    show_notifications: bool = True


class SettingsManager:
    """Manages Insomniac settings and cross-platform boot autostart (Windows, macOS, Linux)."""

    def __init__(
        self,
        config_path: Optional[Path] = None,
        autostart_path: Optional[Path] = None,
        exec_command: Optional[str] = None,
        platform_name: Optional[str] = None,
    ) -> None:
        self.platform_name = (platform_name if platform_name is not None else sys.platform).lower()
        self.config_path = config_path or get_default_config_path(self.platform_name)
        self.autostart_path = autostart_path or get_default_autostart_path(self.platform_name)
        if exec_command is not None:
            parts = shlex.split(exec_command, posix=not self.platform_name.startswith("win"))
            if "--minimized" not in parts:
                self.exec_command = f"{exec_command} --minimized"
                self.exec_args = [*parts, "--minimized"]
            else:
                self.exec_command = exec_command
                self.exec_args = parts
        else:
            self.exec_args = build_default_exec_args()
            self.exec_command = " ".join(_format_exec_arg(part) for part in self.exec_args)
        self.settings = self.load()

    def load(self) -> InsomniacSettings:
        if not self.config_path.is_file():
            return InsomniacSettings()
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return InsomniacSettings(
                    start_active=bool(raw.get("start_active", False)),
                    show_notifications=bool(raw.get("show_notifications", True)),
                )
        except Exception:
            pass
        return InsomniacSettings()

    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps(asdict(self.settings), indent=2) + "\n", encoding="utf-8")

    # --- Windows registry autostart --------------------------------------

    def _is_windows_autostart_enabled(self) -> bool:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, WINDOWS_RUN_VALUE)
                return bool(str(value).strip())
        except Exception:
            return False

    def _set_windows_autostart_enabled(self, enabled: bool) -> bool:
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                if enabled:
                    winreg.SetValueEx(key, WINDOWS_RUN_VALUE, 0, winreg.REG_SZ, self.exec_command)
                else:
                    try:
                        winreg.DeleteValue(key, WINDOWS_RUN_VALUE)
                    except FileNotFoundError:
                        pass
        except Exception:
            return False
        return self._is_windows_autostart_enabled()

    # --- macOS LaunchAgent autostart -------------------------------------

    def _is_macos_autostart_enabled(self) -> bool:
        if not self.autostart_path.is_file():
            return False
        try:
            data = plistlib.loads(self.autostart_path.read_bytes())
            return bool(data.get("RunAtLoad", False)) and not bool(data.get("Disabled", False))
        except Exception:
            return False

    def _set_macos_autostart_enabled(self, enabled: bool) -> bool:
        if enabled:
            self.autostart_path.parent.mkdir(parents=True, exist_ok=True)
            plist_data = {
                "Label": MACOS_LAUNCH_AGENT_LABEL,
                "ProgramArguments": self.exec_args,
                "RunAtLoad": True,
                "KeepAlive": False,
                "ProcessType": "Interactive",
            }
            self.autostart_path.write_bytes(plistlib.dumps(plist_data))
            try:
                self.autostart_path.chmod(0o644)
            except OSError:
                pass
        else:
            if self.autostart_path.exists():
                self.autostart_path.unlink()
        return self._is_macos_autostart_enabled()

    # --- Linux XDG autostart ---------------------------------------------

    def _is_linux_autostart_enabled(self) -> bool:
        if not self.autostart_path.is_file():
            return False
        try:
            text = self.autostart_path.read_text(encoding="utf-8", errors="replace")
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                k = key.strip().lower()
                v = value.strip().lower()
                if (k == "hidden" and v == "true") or (k == "x-gnome-autostart-enabled" and v == "false"):
                    return False
        except OSError:
            return False
        return True

    def _set_linux_autostart_enabled(self, enabled: bool) -> bool:
        if enabled:
            self.autostart_path.parent.mkdir(parents=True, exist_ok=True)
            content = f"""[Desktop Entry]
Type=Application
Name=Insomniac
Comment=Keep screen awake and prevent system sleep
Exec={self.exec_command}
Icon=insomniac
Terminal=false
StartupNotify=false
Hidden=false
Categories=Utility;
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=3
X-KDE-autostart-after=panel
"""
            self.autostart_path.write_text(content, encoding="utf-8")
            try:
                self.autostart_path.chmod(0o644)
            except OSError:
                pass
        else:
            if self.autostart_path.exists():
                self.autostart_path.unlink()
        return self._is_linux_autostart_enabled()

    # --- Public autostart API --------------------------------------------

    def is_autostart_enabled(self) -> bool:
        if self.platform_name.startswith("win"):
            return self._is_windows_autostart_enabled()
        if self.platform_name == "darwin":
            return self._is_macos_autostart_enabled()
        return self._is_linux_autostart_enabled()

    def set_autostart_enabled(self, enabled: bool) -> bool:
        if self.platform_name.startswith("win"):
            return self._set_windows_autostart_enabled(enabled)
        if self.platform_name == "darwin":
            return self._set_macos_autostart_enabled(enabled)
        return self._set_linux_autostart_enabled(enabled)
