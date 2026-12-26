from __future__ import annotations

import argparse
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction, QFont, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSystemTrayIcon,
    QVBoxLayout,
)

from . import __author__, __version__, __website__
from .inhibitor import WakeInhibitor
from .platform_check import (
    GNOME_APPINDICATOR_UUID,
    EnvironmentInfo,
    UnsupportedEnvironmentError,
    validate_environment,
)
from .settings import SettingsManager

APP_USER_MODEL_ID = "io.github.asteng88.insomniac"
INSTANCE_SOCKET_NAME = "insomniac-single-instance-v1"
TRAY_ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256)
APP_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)


def get_assets_dir() -> Path:
    """Resolves the bundled assets directory both from source and inside PyInstaller builds."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass_assets = Path(sys._MEIPASS) / "insomniac" / "assets"
        if meipass_assets.is_dir():
            return meipass_assets
    return Path(__file__).resolve().parent / "assets"


ASSETS_DIR = get_assets_dir()


def render_svg_icon(svg_path: Path, sizes: tuple[int, ...] = TRAY_ICON_SIZES) -> QIcon:
    """Renders an SVG file into a multi-resolution QIcon for crisp HiDPI tray display."""
    if not svg_path.is_file():
        raise FileNotFoundError(f"Insomniac icon asset missing: {svg_path}")
    icon = QIcon()
    svg_bytes = QByteArray(svg_path.read_bytes())
    renderer = QSvgRenderer(svg_bytes)
    if not renderer.isValid():
        raise ValueError(f"Invalid SVG icon asset: {svg_path}")
    for sz in sizes:
        pm = QPixmap(sz, sz)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter)
        painter.end()
        # Populate Normal/Active modes & Off/On states so KDE Plasma SNI, GNOME AppIndicator,
        # Windows system tray, and macOS menu bar always receive a valid non-empty pixmap.
        icon.addPixmap(pm, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(pm, QIcon.Mode.Normal, QIcon.State.On)
        icon.addPixmap(pm, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(pm, QIcon.Mode.Active, QIcon.State.On)
    return icon


def load_app_icon(assets_dir: Optional[Path] = None) -> QIcon:
    """Loads the high-resolution multi-size Insomniac application icon (up to 1024x1024)."""
    root = assets_dir or get_assets_dir()
    master_png = root / "insomniac.png"
    icons_dir = root / "icons"

    if master_png.is_file():
        master_pm = QPixmap(str(master_png))
        if not master_pm.isNull():
            icon = QIcon()
            for sz in APP_ICON_SIZES:
                sized_file = icons_dir / f"insomniac-{sz}.png"
                if sized_file.is_file():
                    pm = QPixmap(str(sized_file))
                elif sz == master_pm.width() and sz == master_pm.height():
                    pm = master_pm
                else:
                    pm = master_pm.scaled(
                        sz,
                        sz,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                if not pm.isNull():
                    icon.addPixmap(pm, QIcon.Mode.Normal, QIcon.State.Off)
                    icon.addPixmap(pm, QIcon.Mode.Normal, QIcon.State.On)
                    icon.addPixmap(pm, QIcon.Mode.Active, QIcon.State.Off)
                    icon.addPixmap(pm, QIcon.Mode.Active, QIcon.State.On)
            if not icon.isNull():
                return icon

    return render_svg_icon(root / "insomniac.svg", sizes=(32, 64, 128, 256, 512))


def _set_windows_app_user_model_id() -> None:
    """Sets Windows AppUserModelID so taskbar, Start menu, and toasts show Insomniac's icon."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def _notify_gnome_tray_hint() -> None:
    """Sends a non-intrusive desktop notification on GNOME when AppIndicator tray support is unavailable."""
    hint = (
        "Install and enable 'gnome-shell-extension-appindicator' so the Insomniac "
        "coffee cup icon appears in the GNOME top bar."
    )
    print(f"Insomniac: {hint}", file=sys.stderr)
    if shutil.which("notify-send"):
        try:
            subprocess.Popen(
                [
                    "notify-send",
                    "--app-name=Insomniac",
                    "--icon=insomniac",
                    "Insomniac — Enable GNOME Top Bar Tray",
                    (
                        "Install AppIndicator and enable: "
                        f"gnome-extensions enable {GNOME_APPINDICATOR_UUID}"
                    ),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings_mgr: SettingsManager,
        app_icon: Optional[QIcon] = None,
        env_info: Optional[EnvironmentInfo] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.settings_mgr = settings_mgr
        self.setWindowTitle("Insomniac Settings")
        if app_icon is not None:
            self.setWindowIcon(app_icon)
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.autostart_cb = QCheckBox("Run when system boots up (minimized to system tray)")
        self.autostart_cb.setChecked(self.settings_mgr.is_autostart_enabled())
        layout.addWidget(self.autostart_cb)

        self.start_active_cb = QCheckBox("Keep screen awake immediately when launched")
        self.start_active_cb.setChecked(self.settings_mgr.settings.start_active)
        layout.addWidget(self.start_active_cb)

        self.notify_cb = QCheckBox("Show tray notification when toggling on or off")
        self.notify_cb.setChecked(self.settings_mgr.settings.show_notifications)
        layout.addWidget(self.notify_cb)

        minimized_note = QLabel("Insomniac always runs minimized in the system tray.")
        minimized_note.setStyleSheet("color: gray; font-size: 11px;")
        minimized_note.setWordWrap(True)
        layout.addWidget(minimized_note)

        if env_info is not None:
            env_label = QLabel(f"Environment: {env_info.summary}")
            env_label.setStyleSheet("color: gray; font-size: 11px;")
            env_label.setWordWrap(True)
            layout.addWidget(env_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self) -> None:
        self.settings_mgr.set_autostart_enabled(self.autostart_cb.isChecked())
        self.settings_mgr.settings.start_active = self.start_active_cb.isChecked()
        self.settings_mgr.settings.show_notifications = self.notify_cb.isChecked()
        self.settings_mgr.save()


class AboutDialog(QDialog):
    def __init__(
        self,
        app_icon: QIcon,
        env_info: Optional[EnvironmentInfo] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("About Insomniac")
        self.setWindowIcon(app_icon)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(18, 18, 18, 16)

        header = QHBoxLayout()
        icon_label = QLabel()
        # Render crisp 2x pixmap for HiDPI/Retina sharpness at 64x64 logical size
        pm = app_icon.pixmap(128, 128)
        pm.setDevicePixelRatio(2.0)
        icon_label.setPixmap(pm)
        icon_label.setFixedSize(64, 64)
        header.addWidget(icon_label)

        title_col = QVBoxLayout()
        title = QLabel("Insomniac")
        tf = QFont()
        tf.setPointSize(16)
        tf.setBold(True)
        title.setFont(tf)
        title_col.addWidget(title)

        ver = QLabel(f"Version {__version__}")
        ver.setStyleSheet("color: gray;")
        title_col.addWidget(ver)
        header.addLayout(title_col, stretch=1)
        layout.addLayout(header)

        desc = QLabel(
            "Cross-platform system tray keep-awake utility for Windows, macOS, and Linux.\n"
            "Always runs minimized in the system tray to keep your screen awake "
            "and prevent your computer from going to sleep.\n\n"
            "• Empty coffee cup: normal screen timeout & sleep\n"
            "• Steaming filled coffee cup: actively keeping screen on & preventing sleep\n\n"
            "Windows & Linux (KDE): Left-click or middle-click the coffee cup to toggle; right-click for menu.\n"
            "macOS & Linux (GNOME): Click the coffee cup for menu (middle-click to toggle on Linux)."
        )
        desc.setWordWrap(True)
        layout.addWidget(desc)

        if env_info is not None:
            env_label = QLabel(f"Running on: {env_info.summary}")
            env_label.setStyleSheet("color: gray; font-size: 11px;")
            layout.addWidget(env_label)

        credit = QLabel(
            f'Written by <b>{__author__}</b> (<a href="{__website__}">station88retro.com</a>)'
        )
        credit.setOpenExternalLinks(True)
        credit.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(credit)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class InsomniacTrayApp:
    """
    Main controller for the Insomniac system tray icon and context menu.

    Always runs minimized in the system tray (never opens a main window on launch)
    and watches for system tray readiness so the coffee cup icon stays visible on
    Windows, macOS, and Linux desktops.
    """

    def __init__(
        self,
        app: QApplication,
        inhibitor: Optional[WakeInhibitor] = None,
        settings_mgr: Optional[SettingsManager] = None,
        env_info: Optional[EnvironmentInfo] = None,
    ) -> None:
        self.app = app
        self.env_info = env_info
        desktop = env_info.desktop if env_info is not None else None
        self.inhibitor = inhibitor or WakeInhibitor(desktop=desktop)
        self.settings_mgr = settings_mgr or SettingsManager()

        assets = get_assets_dir()
        self.icon_empty = render_svg_icon(assets / "cup-empty.svg")
        self.icon_active = render_svg_icon(assets / "cup-full-steam.svg")
        self.icon_app = load_app_icon(assets)

        self.app.setWindowIcon(self.icon_app)

        self.tray = QSystemTrayIcon(self.icon_empty, self.app)
        self.menu = QMenu()
        self._build_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_tray_activated)

        if self.settings_mgr.settings.start_active:
            self.inhibitor.activate()

        # Show tray first, then sync icon & tooltip so SNI emits NewIcon/NewToolTip cleanly.
        self.tray.show()
        self.sync_ui()

        self._settings_dialog: Optional[SettingsDialog] = None
        self._about_dialog: Optional[AboutDialog] = None
        self._tray_was_available = QSystemTrayIcon.isSystemTrayAvailable()
        self._gnome_hint_sent = False
        self._watchdog_ticks = 0

        # Deferred post-startup refresh + watchdog ensures the coffee cup appears reliably
        # even when launched on system boot before the desktop panel/AppIndicator finishes starting.
        QTimer.singleShot(250, self._initial_visibility_refresh)
        self._tray_watchdog = QTimer(self.app)
        self._tray_watchdog.setInterval(2000)
        self._tray_watchdog.timeout.connect(self._check_tray_visibility)
        self._tray_watchdog.start()

    def _current_icon(self) -> QIcon:
        return self.icon_active if self.inhibitor.is_active else self.icon_empty

    def _initial_visibility_refresh(self) -> None:
        self.ensure_tray_visible(force_refresh=True)

    def ensure_tray_visible(self, *, force_refresh: bool = False) -> bool:
        """Ensures the coffee cup tray icon is visible and refreshed."""
        available = QSystemTrayIcon.isSystemTrayAvailable()
        if not available:
            self._tray_was_available = False
            return False

        needs_rebind = force_refresh or (not self._tray_was_available) or (not self.tray.isVisible())
        if needs_rebind:
            self.tray.setIcon(self._current_icon())
            self.tray.setContextMenu(self.menu)
            if not self.tray.isVisible():
                self.tray.show()
            elif force_refresh:
                # Re-applying icon after show() forces KStatusNotifierItem / QDBusTrayIcon
                # to push updated IconPixmap + Active status to the panel.
                self.tray.setIcon(self._current_icon())
            self.sync_ui()

        self._tray_was_available = True
        return self.tray.isVisible()

    def _check_tray_visibility(self) -> None:
        self._watchdog_ticks += 1
        available = QSystemTrayIcon.isSystemTrayAvailable()
        if available:
            if not self._tray_was_available or not self.tray.isVisible():
                self.ensure_tray_visible(force_refresh=True)
            if self._tray_watchdog.interval() != 10000:
                self._tray_watchdog.setInterval(10000)
        else:
            self._tray_was_available = False
            if self._tray_watchdog.interval() != 2000:
                self._tray_watchdog.setInterval(2000)
            if (
                not self._gnome_hint_sent
                and self._watchdog_ticks >= 3
                and self.env_info is not None
                and self.env_info.platform_family == "linux"
                and self.env_info.desktop == "GNOME"
            ):
                self._gnome_hint_sent = True
                _notify_gnome_tray_hint()

    def _build_menu(self) -> None:
        self.status_action = QAction("Status: Inactive", self.menu)
        self.status_action.setEnabled(False)
        bold = QFont()
        bold.setBold(True)
        self.status_action.setFont(bold)
        self.menu.addAction(self.status_action)

        self.toggle_action = QAction("Turn On (Keep Screen Awake)", self.menu)
        self.toggle_action.setCheckable(True)
        self.toggle_action.triggered.connect(self.on_toggle_action)
        self.menu.addAction(self.toggle_action)

        self.menu.addSeparator()

        self.settings_menu = self.menu.addMenu("Settings")

        self.autostart_action = QAction("Run on System Boot", self.settings_menu)
        self.autostart_action.setCheckable(True)
        self.autostart_action.setChecked(self.settings_mgr.is_autostart_enabled())
        self.autostart_action.triggered.connect(self.on_autostart_toggled)
        self.settings_menu.addAction(self.autostart_action)

        self.start_active_action = QAction("Start Active on Launch", self.settings_menu)
        self.start_active_action.setCheckable(True)
        self.start_active_action.setChecked(self.settings_mgr.settings.start_active)
        self.start_active_action.triggered.connect(self.on_start_active_toggled)
        self.settings_menu.addAction(self.start_active_action)

        self.settings_menu.addSeparator()

        self.open_settings_action = QAction("All Settings...", self.settings_menu)
        self.open_settings_action.triggered.connect(self.show_settings_dialog)
        self.settings_menu.addAction(self.open_settings_action)

        self.about_action = QAction("About Insomniac", self.menu)
        self.about_action.triggered.connect(self.show_about_dialog)
        self.menu.addAction(self.about_action)

        self.menu.addSeparator()

        self.quit_action = QAction("Quit", self.menu)
        self.quit_action.triggered.connect(self.quit_app)
        self.menu.addAction(self.quit_action)

    def sync_ui(self) -> None:
        active = self.inhibitor.is_active
        self.tray.setIcon(self._current_icon())
        self.toggle_action.blockSignals(True)
        self.toggle_action.setChecked(active)
        self.toggle_action.blockSignals(False)

        if active:
            self.status_action.setText("Insomniac: Active (Awake)")
            self.toggle_action.setText("Turn Off (Allow Sleep)")
            self.tray.setToolTip(
                "Insomniac — Active\n"
                "Keeping screen on and preventing sleep.\n"
                "Click coffee cup or use menu to turn off."
            )
        else:
            self.status_action.setText("Insomniac: Inactive")
            self.toggle_action.setText("Turn On (Keep Screen Awake)")
            self.tray.setToolTip(
                "Insomniac — Inactive\n"
                "Screen and sleep settings are normal.\n"
                "Click coffee cup or use menu to keep screen awake."
            )

        self.autostart_action.blockSignals(True)
        self.autostart_action.setChecked(self.settings_mgr.is_autostart_enabled())
        self.autostart_action.blockSignals(False)

        self.start_active_action.blockSignals(True)
        self.start_active_action.setChecked(self.settings_mgr.settings.start_active)
        self.start_active_action.blockSignals(False)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # On macOS, clicking a menu bar icon opens the context menu directly.
        if sys.platform == "darwin" and reason == QSystemTrayIcon.ActivationReason.Trigger:
            return
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.MiddleClick,
        ):
            self.toggle_state()

    def on_toggle_action(self, checked: bool) -> None:
        self.set_state(checked)

    def toggle_state(self) -> bool:
        return self.set_state(not self.inhibitor.is_active)

    def set_state(self, active: bool) -> bool:
        self.inhibitor.set_active(active)
        self.sync_ui()
        if self.settings_mgr.settings.show_notifications and self.tray.supportsMessages():
            if active:
                self.tray.showMessage(
                    "Insomniac Active",
                    "Keeping screen awake and preventing sleep.",
                    self.icon_active,
                    2500,
                )
            else:
                self.tray.showMessage(
                    "Insomniac Inactive",
                    "Normal screen timeout and sleep restored.",
                    self.icon_empty,
                    2500,
                )
        return self.inhibitor.is_active

    def on_autostart_toggled(self, checked: bool) -> None:
        self.settings_mgr.set_autostart_enabled(checked)
        self.sync_ui()

    def on_start_active_toggled(self, checked: bool) -> None:
        self.settings_mgr.settings.start_active = checked
        self.settings_mgr.save()
        self.sync_ui()

    def show_settings_dialog(self) -> None:
        if self._settings_dialog is not None and self._settings_dialog.isVisible():
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dlg = SettingsDialog(self.settings_mgr, app_icon=self.icon_app, env_info=self.env_info)
        self._settings_dialog = dlg
        try:
            if dlg.exec() == QDialog.DialogCode.Accepted:
                dlg.apply()
                self.sync_ui()
        finally:
            self._settings_dialog = None

    def show_about_dialog(self) -> None:
        if self._about_dialog is not None and self._about_dialog.isVisible():
            self._about_dialog.raise_()
            self._about_dialog.activateWindow()
            return
        dlg = AboutDialog(self.icon_app, env_info=self.env_info)
        self._about_dialog = dlg
        try:
            dlg.exec()
        finally:
            self._about_dialog = None

    def cleanup(self) -> None:
        self._tray_watchdog.stop()
        self.inhibitor.deactivate()
        self.tray.hide()

    def quit_app(self) -> None:
        self.cleanup()
        self.app.quit()


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="insomniac",
        description="Cross-platform system tray keep-awake utility for Windows, macOS, and Linux. Always runs minimized.",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        default=True,
        help="Run minimized to the system tray (always enabled).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"Insomniac {__version__}",
    )
    return parser.parse_args(argv)


def _acquire_single_instance() -> Optional[QLocalServer]:
    probe = QLocalSocket()
    probe.connectToServer(INSTANCE_SOCKET_NAME)
    if probe.waitForConnected(200):
        probe.write(b"REFRESH_TRAY\n")
        probe.flush()
        probe.waitForBytesWritten(200)
        probe.disconnectFromServer()
        return None
    QLocalServer.removeServer(INSTANCE_SOCKET_NAME)
    server = QLocalServer()
    if server.listen(INSTANCE_SOCKET_NAME):
        return server
    return None


def run_app(argv: Optional[Sequence[str]] = None) -> int:
    parse_args(argv)

    try:
        env_info = validate_environment()
    except UnsupportedEnvironmentError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    _set_windows_app_user_model_id()

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Insomniac")
    app.setApplicationDisplayName("Insomniac")
    app.setOrganizationName("Station 88")
    app.setDesktopFileName("insomniac")
    # Always run minimized in the system tray; closing Settings/About never exits the app.
    app.setQuitOnLastWindowClosed(False)

    server = _acquire_single_instance()
    if server is None:
        print("Insomniac is already running minimized in the system tray.")
        return 0

    controller = InsomniacTrayApp(app, env_info=env_info)

    def _on_secondary_instance() -> None:
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            if conn is not None:
                conn.waitForReadyRead(100)
                conn.readAll()
                conn.disconnectFromServer()
                conn.deleteLater()
        # Keep running minimized; simply ensure the coffee cup tray icon is visible.
        controller.ensure_tray_visible(force_refresh=True)

    server.newConnection.connect(_on_secondary_instance)

    # Graceful shutdown on Ctrl+C / SIGTERM so sleep locks are always released
    def _handle_sig(_signum, _frame) -> None:
        controller.quit_app()

    signal.signal(signal.SIGINT, _handle_sig)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_sig)
    sig_timer = QTimer()
    sig_timer.start(250)
    sig_timer.timeout.connect(lambda: None)

    rc = app.exec()
    controller.inhibitor.deactivate()
    server.close()
    return rc
