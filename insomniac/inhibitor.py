from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
from typing import Optional

from .platform_check import detect_desktop_environment

# Windows SetThreadExecutionState flags
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


class WakeInhibitor:
    """
    Keeps the display on and prevents system sleep across Windows, macOS, and Linux.

    Platform backends:
    - Windows: kernel32.SetThreadExecutionState (ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
    - macOS: native `/usr/bin/caffeinate -d -i -m -s -w <pid>`
    - Linux:
      1. org.gnome.SessionManager D-Bus Inhibit (GNOME suspend + idle/screen blank inhibition)
      2. org.freedesktop.ScreenSaver D-Bus Inhibit (KDE Plasma / FreeDesktop screen dimming & lock)
      3. org.freedesktop.PowerManagement.Inhibit D-Bus Inhibit (KDE PowerDevil / Xfce sleep inhibition)
      4. systemd-inhibit --what=idle:sleep (systemd-logind idle & sleep lock)
    """

    APP_NAME = "Insomniac"
    APP_ID = "insomniac"
    REASON = "Keeping screen awake and preventing sleep"
    # GNOME SessionManager flags: 4 = suspend, 8 = idle (screen dimming/blank/lock)
    GNOME_INHIBIT_FLAGS = 4 | 8

    def __init__(
        self,
        desktop: Optional[str] = None,
        platform_name: Optional[str] = None,
    ) -> None:
        self.platform_name = (platform_name if platform_name is not None else sys.platform).lower()
        self.desktop = desktop or detect_desktop_environment(platform_name=self.platform_name)
        self._active = False
        self._gnome_cookie: Optional[int] = None
        self._screensaver_cookie: Optional[int] = None
        self._power_cookie: Optional[int] = None
        self._systemd_proc: Optional[subprocess.Popen] = None
        self._caffeinate_proc: Optional[subprocess.Popen] = None
        self._win_es_active = False
        self._backends: list[str] = []
        atexit.register(self.deactivate)

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def active_backends(self) -> list[str]:
        return list(self._backends)

    def set_active(self, active: bool) -> bool:
        if active:
            self.activate()
        else:
            self.deactivate()
        return self._active

    def toggle(self) -> bool:
        return self.set_active(not self._active)

    # --- Windows backend -------------------------------------------------

    def _activate_windows(self) -> None:
        try:
            import ctypes

            kernel32 = getattr(ctypes, "windll", None)
            if kernel32 is not None:
                res = kernel32.kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
                )
                if res:
                    self._win_es_active = True
                    self._backends.append("Windows SetThreadExecutionState")
        except Exception:
            self._win_es_active = False

    def _deactivate_windows(self) -> None:
        if not self._win_es_active:
            return
        try:
            import ctypes

            kernel32 = getattr(ctypes, "windll", None)
            if kernel32 is not None:
                kernel32.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        except Exception:
            pass
        self._win_es_active = False

    # --- macOS backend ---------------------------------------------------

    def _activate_macos(self) -> None:
        caffeinate_bin = shutil.which("caffeinate") or (
            "/usr/bin/caffeinate" if os.path.isfile("/usr/bin/caffeinate") else None
        )
        if not caffeinate_bin:
            return
        try:
            proc = subprocess.Popen(
                [caffeinate_bin, "-d", "-i", "-m", "-s", "-w", str(os.getpid())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if proc.poll() is None:
                self._caffeinate_proc = proc
                self._backends.append("macOS caffeinate")
        except Exception:
            self._caffeinate_proc = None

    def _deactivate_macos(self) -> None:
        if self._caffeinate_proc is None:
            return
        try:
            if self._caffeinate_proc.poll() is None:
                self._caffeinate_proc.terminate()
                try:
                    self._caffeinate_proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._caffeinate_proc.kill()
                    self._caffeinate_proc.wait(timeout=2)
        except Exception:
            pass
        self._caffeinate_proc = None

    # --- Linux backends --------------------------------------------------

    def _activate_gnome_session(self, bus, dbus_mod) -> None:
        try:
            sm_obj = bus.get_object("org.gnome.SessionManager", "/org/gnome/SessionManager")
            sm_iface = dbus_mod.Interface(sm_obj, "org.gnome.SessionManager")
            self._gnome_cookie = int(
                sm_iface.Inhibit(
                    self.APP_ID,
                    dbus_mod.UInt32(0),
                    self.REASON,
                    dbus_mod.UInt32(self.GNOME_INHIBIT_FLAGS),
                )
            )
            self._backends.append("GNOME SessionManager D-Bus")
        except Exception:
            self._gnome_cookie = None

    def _activate_kde_freedesktop(self, bus, dbus_mod) -> None:
        try:
            ss_obj = bus.get_object("org.freedesktop.ScreenSaver", "/ScreenSaver")
            ss_iface = dbus_mod.Interface(ss_obj, "org.freedesktop.ScreenSaver")
            self._screensaver_cookie = int(ss_iface.Inhibit(self.APP_NAME, self.REASON))
            self._backends.append("ScreenSaver D-Bus")
        except Exception:
            self._screensaver_cookie = None

        try:
            pm_obj = bus.get_object(
                "org.freedesktop.PowerManagement.Inhibit",
                "/org/freedesktop/PowerManagement/Inhibit",
            )
            pm_iface = dbus_mod.Interface(pm_obj, "org.freedesktop.PowerManagement.Inhibit")
            self._power_cookie = int(pm_iface.Inhibit(self.APP_NAME, self.REASON))
            self._backends.append("PowerManagement D-Bus")
        except Exception:
            self._power_cookie = None

    def _activate_linux(self) -> None:
        # Session D-Bus inhibitors (GNOME SessionManager & KDE/FreeDesktop ScreenSaver + PowerManagement)
        try:
            import dbus

            bus = dbus.SessionBus()

            if self.desktop == "GNOME":
                self._activate_gnome_session(bus, dbus)
                self._activate_kde_freedesktop(bus, dbus)
            else:
                self._activate_kde_freedesktop(bus, dbus)
                if self.desktop is None or self.desktop not in ("KDE",):
                    self._activate_gnome_session(bus, dbus)
        except Exception:
            pass

        # systemd-inhibit (idle + sleep) on systemd-logind Linux distributions
        if shutil.which("systemd-inhibit"):
            try:
                proc = subprocess.Popen(
                    [
                        "systemd-inhibit",
                        "--what=idle:sleep",
                        f"--who={self.APP_NAME}",
                        f"--why={self.REASON}",
                        "--mode=block",
                        "sleep",
                        "infinity",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if proc.poll() is None:
                    self._systemd_proc = proc
                    self._backends.append("systemd-inhibit")
            except Exception:
                self._systemd_proc = None

    def _deactivate_linux(self) -> None:
        if (
            self._gnome_cookie is not None
            or self._screensaver_cookie is not None
            or self._power_cookie is not None
        ):
            try:
                import dbus

                bus = dbus.SessionBus()
                if self._gnome_cookie is not None:
                    try:
                        sm_obj = bus.get_object("org.gnome.SessionManager", "/org/gnome/SessionManager")
                        sm_iface = dbus.Interface(sm_obj, "org.gnome.SessionManager")
                        sm_iface.Uninhibit(dbus.UInt32(self._gnome_cookie))
                    except Exception:
                        pass
                if self._screensaver_cookie is not None:
                    try:
                        ss_obj = bus.get_object("org.freedesktop.ScreenSaver", "/ScreenSaver")
                        ss_iface = dbus.Interface(ss_obj, "org.freedesktop.ScreenSaver")
                        ss_iface.UnInhibit(dbus.UInt32(self._screensaver_cookie))
                    except Exception:
                        pass
                if self._power_cookie is not None:
                    try:
                        pm_obj = bus.get_object(
                            "org.freedesktop.PowerManagement.Inhibit",
                            "/org/freedesktop/PowerManagement/Inhibit",
                        )
                        pm_iface = dbus.Interface(pm_obj, "org.freedesktop.PowerManagement.Inhibit")
                        pm_iface.UnInhibit(dbus.UInt32(self._power_cookie))
                    except Exception:
                        pass
            except Exception:
                pass
            self._gnome_cookie = None
            self._screensaver_cookie = None
            self._power_cookie = None

        if self._systemd_proc is not None:
            try:
                if self._systemd_proc.poll() is None:
                    self._systemd_proc.terminate()
                    try:
                        self._systemd_proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        self._systemd_proc.kill()
                        self._systemd_proc.wait(timeout=2)
            except Exception:
                pass
            self._systemd_proc = None

    # --- Public lifecycle ------------------------------------------------

    def activate(self) -> None:
        if self._active:
            return
        self._backends.clear()

        if self.platform_name.startswith("win"):
            self._activate_windows()
        elif self.platform_name == "darwin":
            self._activate_macos()
        else:
            self._activate_linux()

        self._active = True

    def deactivate(self) -> None:
        if (
            not self._active
            and not self._win_es_active
            and self._caffeinate_proc is None
            and self._systemd_proc is None
            and self._gnome_cookie is None
            and self._screensaver_cookie is None
            and self._power_cookie is None
        ):
            return

        if self.platform_name.startswith("win"):
            self._deactivate_windows()
        elif self.platform_name == "darwin":
            self._deactivate_macos()
        else:
            self._deactivate_linux()

        self._backends.clear()
        self._active = False
