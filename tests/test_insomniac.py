from __future__ import annotations

import os
import plistlib
import struct
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from insomniac.inhibitor import ES_CONTINUOUS, ES_DISPLAY_REQUIRED, ES_SYSTEM_REQUIRED, WakeInhibitor
from insomniac.platform_check import (
    EnvironmentInfo,
    UnsupportedEnvironmentError,
    detect_desktop_environment,
    validate_environment,
)
from insomniac.settings import SettingsManager

try:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QLabel, QSystemTrayIcon

    from insomniac.tray_app import (
        APP_ICON_SIZES,
        ASSETS_DIR,
        TRAY_ICON_SIZES,
        AboutDialog,
        InsomniacTrayApp,
        SettingsDialog,
        load_app_icon,
        parse_args,
        render_svg_icon,
    )

    HAS_PYSIDE6 = True
except ImportError:
    HAS_PYSIDE6 = False
    ASSETS_DIR = Path(__file__).resolve().parent.parent / "insomniac" / "assets"

ROOT_DIR = Path(__file__).resolve().parent.parent


def _read_png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(f"Not a valid PNG file: {path}")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


class TestHighResolutionIconAssets(unittest.TestCase):
    def test_master_png_and_hicolor_sizes(self) -> None:
        master = ASSETS_DIR / "insomniac.png"
        self.assertTrue(master.is_file(), "Master 1024x1024 PNG icon is missing")
        self.assertEqual(_read_png_dimensions(master), (1024, 1024))

        for sz in (16, 24, 32, 48, 64, 128, 256, 512):
            p = ASSETS_DIR / "icons" / f"insomniac-{sz}.png"
            self.assertTrue(p.is_file(), f"Missing hicolor PNG: {p}")
            self.assertEqual(_read_png_dimensions(p), (sz, sz))

    def test_windows_ico_contains_multi_resolution_entries(self) -> None:
        ico_path = ASSETS_DIR / "insomniac.ico"
        self.assertTrue(ico_path.is_file(), "Windows .ico icon is missing")
        data = ico_path.read_bytes()
        reserved, img_type, count = struct.unpack_from("<HHH", data, 0)
        self.assertEqual(reserved, 0)
        self.assertEqual(img_type, 1)
        self.assertGreaterEqual(count, 7)

        sizes = set()
        for idx in range(count):
            w, h, _colors, _res, _planes, bpp, byte_len, offset = struct.unpack_from(
                "<BBBBHHII", data, 6 + idx * 16
            )
            dim_w = 256 if w == 0 else w
            dim_h = 256 if h == 0 else h
            self.assertEqual(dim_w, dim_h)
            self.assertEqual(bpp, 32)
            self.assertGreater(byte_len, 0)
            self.assertLessEqual(offset + byte_len, len(data))
            sizes.add(dim_w)

        for required in (16, 24, 32, 48, 64, 128, 256):
            self.assertIn(required, sizes)

    def test_macos_icns_contains_retina_1024_entry(self) -> None:
        icns_path = ASSETS_DIR / "insomniac.icns"
        self.assertTrue(icns_path.is_file(), "macOS .icns icon is missing")
        data = icns_path.read_bytes()
        magic, total_len = struct.unpack_from(">4sI", data, 0)
        self.assertEqual(magic, b"icns")
        self.assertEqual(total_len, len(data))

        chunk_types: dict[bytes, bytes] = {}
        pos = 8
        while pos < len(data):
            ctype, clen = struct.unpack_from(">4sI", data, pos)
            self.assertGreater(clen, 8)
            chunk_types[ctype] = data[pos + 8 : pos + clen]
            pos += clen

        for required_type in (b"icp4", b"icp5", b"icp6", b"ic07", b"ic08", b"ic09", b"ic10"):
            self.assertIn(required_type, chunk_types)
            self.assertTrue(chunk_types[required_type].startswith(b"\x89PNG\r\n\x1a\n"))

        w, h = struct.unpack(">II", chunk_types[b"ic10"][16:24])
        self.assertEqual((w, h), (1024, 1024))

    def test_svg_assets_are_valid_xml(self) -> None:
        for name in ("insomniac.svg", "cup-empty.svg", "cup-full-steam.svg"):
            svg_path = ASSETS_DIR / name
            self.assertTrue(svg_path.is_file())
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            self.assertTrue(root.tag.endswith("svg"))

    def test_packaging_files_and_workflow_exist(self) -> None:
        expected_files = [
            ROOT_DIR / "packaging" / "insomniac.spec",
            ROOT_DIR / "packaging" / "windows" / "insomniac.iss",
            ROOT_DIR / "packaging" / "windows" / "version_info.txt",
            ROOT_DIR / "packaging" / "macos" / "build_dmg.sh",
            ROOT_DIR / "packaging" / "linux" / "insomniac.desktop",
            ROOT_DIR / "packaging" / "linux" / "io.github.asteng88.insomniac.metainfo.xml",
            ROOT_DIR / "packaging" / "linux" / "build_appimage.sh",
            ROOT_DIR / "packaging" / "linux" / "build_deb.sh",
            ROOT_DIR / "packaging" / "linux" / "build_rpm.sh",
            ROOT_DIR / ".github" / "workflows" / "build-release.yml",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"Expected packaging file missing: {path}")


class TestPlatformChecks(unittest.TestCase):
    def _write_os_release(self, root: Path, content: str) -> Path:
        path = root / "os-release"
        path.write_text(content, encoding="utf-8")
        return path

    def test_accepts_linux_distros_and_desktops(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fedora_rel = self._write_os_release(
                Path(td),
                'NAME="Fedora Linux"\nID=fedora\nVERSION_ID=45\n',
            )
            kde_info = validate_environment(
                platform_name="linux",
                os_release_path=fedora_rel,
                env={"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"},
            )
            self.assertEqual(kde_info.platform_family, "linux")
            self.assertEqual(kde_info.os_id, "fedora")
            self.assertEqual(kde_info.desktop, "KDE")
            self.assertEqual(kde_info.desktop_label, "KDE Plasma")

            ubuntu_rel = self._write_os_release(
                Path(td),
                'NAME="Ubuntu"\nID=ubuntu\nVERSION_ID="24.04"\n',
            )
            ubuntu_info = validate_environment(
                platform_name="linux",
                os_release_path=ubuntu_rel,
                env={"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "XDG_SESSION_TYPE": "wayland"},
            )
            self.assertEqual(ubuntu_info.platform_family, "linux")
            self.assertEqual(ubuntu_info.os_id, "ubuntu")
            self.assertEqual(ubuntu_info.desktop, "GNOME")

            self.assertEqual(
                detect_desktop_environment({"XDG_CURRENT_DESKTOP": "GNOME-Classic:GNOME"}, platform_name="linux"),
                "GNOME",
            )
            self.assertEqual(
                detect_desktop_environment(
                    {"DESKTOP_SESSION": "/usr/share/wayland-sessions/plasma.desktop"},
                    platform_name="linux",
                ),
                "KDE",
            )

    def test_accepts_windows_and_macos(self) -> None:
        win_info = validate_environment(platform_name="win32")
        self.assertEqual(win_info.platform_family, "windows")
        self.assertEqual(win_info.os_id, "windows")
        self.assertEqual(win_info.desktop, "Windows")

        mac_info = validate_environment(platform_name="darwin")
        self.assertEqual(mac_info.platform_family, "macos")
        self.assertEqual(mac_info.os_id, "macos")
        self.assertEqual(mac_info.desktop, "macOS")

    def test_rejects_unknown_os(self) -> None:
        with self.assertRaises(UnsupportedEnvironmentError):
            validate_environment(platform_name="freebsd14")


class TestCrossPlatformSettingsAndInhibitor(unittest.TestCase):
    def test_linux_settings_and_boot_autostart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mgr = SettingsManager(
                config_path=root / "settings.json",
                autostart_path=root / "autostart/insomniac.desktop",
                exec_command="/usr/bin/python3 /opt/insomniac/main.py",
                platform_name="linux",
            )
            self.assertFalse(mgr.is_autostart_enabled())
            self.assertTrue(mgr.set_autostart_enabled(True))

            desktop_file = root / "autostart/insomniac.desktop"
            self.assertTrue(desktop_file.is_file())
            content = desktop_file.read_text(encoding="utf-8")
            self.assertIn("Name=Insomniac", content)
            self.assertIn("Icon=insomniac", content)
            self.assertIn("X-KDE-autostart-after=panel", content)
            self.assertIn("X-GNOME-Autostart-enabled=true", content)
            self.assertIn("--minimized", content)

            self.assertFalse(mgr.set_autostart_enabled(False))
            self.assertFalse(desktop_file.exists())

    def test_macos_launch_agent_autostart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plist_path = root / "LaunchAgents" / "io.github.asteng88.insomniac.plist"
            mgr = SettingsManager(
                config_path=root / "settings.json",
                autostart_path=plist_path,
                exec_command="/Applications/Insomniac.app/Contents/MacOS/Insomniac",
                platform_name="darwin",
            )
            self.assertFalse(mgr.is_autostart_enabled())
            self.assertTrue(mgr.set_autostart_enabled(True))
            self.assertTrue(plist_path.is_file())

            data = plistlib.loads(plist_path.read_bytes())
            self.assertEqual(data["Label"], "io.github.asteng88.insomniac")
            self.assertTrue(data["RunAtLoad"])
            self.assertIn("--minimized", data["ProgramArguments"])

            self.assertFalse(mgr.set_autostart_enabled(False))
            self.assertFalse(plist_path.exists())

    def test_windows_registry_autostart(self) -> None:
        store: dict[str, str] = {}

        class FakeKey:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        fake_winreg = types.SimpleNamespace(
            HKEY_CURRENT_USER=object(),
            KEY_READ=1,
            KEY_SET_VALUE=2,
            REG_SZ=1,
            OpenKey=lambda *_args: FakeKey(),
            QueryValueEx=lambda _k, name: (store[name], 1),
            SetValueEx=lambda _k, name, _r, _t, val: store.__setitem__(name, val),
            DeleteValue=lambda _k, name: store.pop(name),
        )

        with tempfile.TemporaryDirectory() as td, mock.patch.dict(sys.modules, {"winreg": fake_winreg}):
            mgr = SettingsManager(
                config_path=Path(td) / "settings.json",
                exec_command=r'"C:\Program Files\Insomniac\Insomniac.exe"',
                platform_name="win32",
            )
            self.assertFalse(mgr.is_autostart_enabled())
            self.assertTrue(mgr.set_autostart_enabled(True))
            self.assertIn("--minimized", store["Insomniac"])
            self.assertFalse(mgr.set_autostart_enabled(False))
            self.assertNotIn("Insomniac", store)

    def test_inhibitor_linux_gnome_dbus(self) -> None:
        calls: list[tuple] = []

        class FakeInterface:
            def __init__(self, _obj, iface_name: str) -> None:
                self.iface_name = iface_name

            def Inhibit(self, *args):
                calls.append(("Inhibit", self.iface_name, args))
                return 42

            def Uninhibit(self, cookie):
                calls.append(("Uninhibit", self.iface_name, cookie))

            def UnInhibit(self, cookie):
                calls.append(("UnInhibit", self.iface_name, cookie))

        class FakeBus:
            def get_object(self, service: str, path: str):
                return (service, path)

        fake_dbus = types.SimpleNamespace(
            SessionBus=lambda: FakeBus(),
            Interface=FakeInterface,
            UInt32=lambda v: int(v),
        )

        with mock.patch.dict(sys.modules, {"dbus": fake_dbus}), mock.patch("shutil.which", return_value=None):
            gnome_inh = WakeInhibitor(desktop="GNOME", platform_name="linux")
            gnome_inh.activate()
            self.assertTrue(gnome_inh.is_active)
            self.assertIn("GNOME SessionManager D-Bus", gnome_inh.active_backends)
            gnome_inh.deactivate()
            self.assertFalse(gnome_inh.is_active)

        self.assertIn(
            ("Inhibit", "org.gnome.SessionManager", ("insomniac", 0, WakeInhibitor.REASON, 12)),
            calls,
        )
        self.assertIn(("Uninhibit", "org.gnome.SessionManager", 42), calls)

    def test_inhibitor_windows_execution_state(self) -> None:
        flags_called: list[int] = []

        class FakeKernel32:
            def SetThreadExecutionState(self, flags: int) -> int:
                flags_called.append(flags)
                return ES_CONTINUOUS

        fake_ctypes = types.SimpleNamespace(
            windll=types.SimpleNamespace(kernel32=FakeKernel32())
        )
        with mock.patch.dict(sys.modules, {"ctypes": fake_ctypes}):
            inh = WakeInhibitor(platform_name="win32")
            inh.activate()
            self.assertTrue(inh.is_active)
            self.assertIn("Windows SetThreadExecutionState", inh.active_backends)
            inh.deactivate()
            self.assertFalse(inh.is_active)

        self.assertEqual(
            flags_called,
            [ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED, ES_CONTINUOUS],
        )

    def test_inhibitor_macos_caffeinate(self) -> None:
        fake_proc = mock.MagicMock()
        fake_proc.poll.return_value = None

        with (
            mock.patch("shutil.which", return_value="/usr/bin/caffeinate"),
            mock.patch("subprocess.Popen", return_value=fake_proc) as popen_mock,
        ):
            inh = WakeInhibitor(platform_name="darwin")
            inh.activate()
            self.assertTrue(inh.is_active)
            self.assertIn("macOS caffeinate", inh.active_backends)
            cmd = popen_mock.call_args[0][0]
            self.assertEqual(cmd[:5], ["/usr/bin/caffeinate", "-d", "-i", "-m", "-s"])
            self.assertEqual(cmd[5], "-w")

            inh.deactivate()
            self.assertFalse(inh.is_active)
            fake_proc.terminate.assert_called_once()


@unittest.skipUnless(HAS_PYSIDE6, "PySide6 is not installed in this Python environment")
class TestInsomniacQt(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_high_res_app_icon_and_svg_tray_icons_render(self) -> None:
        empty_icon = render_svg_icon(ASSETS_DIR / "cup-empty.svg")
        active_icon = render_svg_icon(ASSETS_DIR / "cup-full-steam.svg")
        app_icon = load_app_icon(ASSETS_DIR)
        svg_app_icon = render_svg_icon(ASSETS_DIR / "insomniac.svg")

        for sz in TRAY_ICON_SIZES:
            for mode in (QIcon.Mode.Normal, QIcon.Mode.Active):
                for state in (QIcon.State.Off, QIcon.State.On):
                    self.assertFalse(empty_icon.pixmap(sz, sz, mode, state).isNull())
                    self.assertFalse(active_icon.pixmap(sz, sz, mode, state).isNull())

        for sz in APP_ICON_SIZES:
            pm = app_icon.pixmap(sz, sz)
            self.assertFalse(pm.isNull())
            self.assertEqual(pm.width(), sz)
            self.assertEqual(pm.height(), sz)

        empty_img = empty_icon.pixmap(64, 64).toImage()
        active_img = active_icon.pixmap(64, 64).toImage()
        app_img = app_icon.pixmap(128, 128).toImage()
        svg_img = svg_app_icon.pixmap(64, 64).toImage()

        self.assertFalse(empty_img.isNull())
        self.assertFalse(active_img.isNull())
        self.assertFalse(app_img.isNull())
        self.assertFalse(svg_img.isNull())

        def opaque_pixels(img, alpha_threshold: int = 20) -> int:
            count = 0
            for y in range(img.height()):
                for x in range(img.width()):
                    if img.pixelColor(x, y).alpha() > alpha_threshold:
                        count += 1
            return count

        self.assertGreater(opaque_pixels(empty_img, alpha_threshold=120), 600)
        self.assertGreater(
            opaque_pixels(active_img, alpha_threshold=200),
            opaque_pixels(empty_img, alpha_threshold=200) + 400,
        )

    def test_tray_controller_always_minimized_and_dialogs(self) -> None:
        self.assertTrue(parse_args([]).minimized)
        self.assertTrue(parse_args(["--minimized"]).minimized)

        env_info = EnvironmentInfo(
            os_id="fedora",
            os_name="Fedora Linux",
            os_version="45",
            desktop="KDE",
            session_type="wayland",
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mgr = SettingsManager(
                config_path=root / "settings.json",
                autostart_path=root / "autostart/insomniac.desktop",
                platform_name="linux",
            )
            mgr.settings.show_notifications = False
            ctrl = InsomniacTrayApp(
                self.app,
                inhibitor=WakeInhibitor(desktop="KDE", platform_name="linux"),
                settings_mgr=mgr,
                env_info=env_info,
            )
            try:
                visible_windows = [w for w in self.app.topLevelWidgets() if w.isVisible()]
                self.assertEqual(visible_windows, [])
                self.assertFalse(ctrl.tray.icon().isNull())

                self.assertFalse(ctrl.inhibitor.is_active)
                self.assertIn("Inactive", ctrl.status_action.text())

                if sys.platform != "darwin":
                    ctrl._on_tray_activated(QSystemTrayIcon.ActivationReason.Trigger)
                    self.assertTrue(ctrl.inhibitor.is_active)
                    self.assertIn("Active", ctrl.status_action.text())
                    self.assertTrue(ctrl.toggle_action.isChecked())

                    ctrl._on_tray_activated(QSystemTrayIcon.ActivationReason.MiddleClick)
                    self.assertFalse(ctrl.inhibitor.is_active)
                    self.assertFalse(ctrl.toggle_action.isChecked())

                ctrl.on_autostart_toggled(True)
                self.assertTrue(mgr.is_autostart_enabled())
                self.assertTrue(ctrl.autostart_action.isChecked())

                dlg = SettingsDialog(mgr, app_icon=ctrl.icon_app, env_info=env_info)
                self.assertIn("boot", dlg.autostart_cb.text().lower())
                dlg.autostart_cb.setChecked(False)
                dlg.start_active_cb.setChecked(True)
                dlg.apply()
                dlg.close()
                self.assertFalse(mgr.is_autostart_enabled())

                about = AboutDialog(ctrl.icon_app, env_info=env_info)
                all_text = " ".join(lbl.text() for lbl in about.findChildren(QLabel))
                self.assertIn("Insomniac", all_text)
                self.assertIn("Windows", all_text)
                self.assertIn("macOS", all_text)
                self.assertIn("Linux", all_text)
                self.assertIn("asteng88", all_text)
                self.assertIn("station88retro.com", all_text)
                about.close()
            finally:
                ctrl.cleanup()


if __name__ == "__main__":
    unittest.main()
