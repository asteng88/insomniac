# Insomniac

A lightweight native Qt 6 (`PySide6`) system tray keep-awake utility for **Windows**, **macOS**, and **Linux**. Insomniac **always runs minimized** in your system tray / menu bar to keep your screen awake and prevent your computer from going to sleep.

## Supported Platforms
- **Windows:** Windows 10 & Windows 11 (x64)
- **macOS:** macOS 12+ (Apple Silicon `arm64` & Intel `x86_64`)
- **Linux:** KDE Plasma, GNOME, Xfce, Cinnamon, MATE, and other FreeDesktop environments (Wayland & X11)

## What It Does

Insomniac places a high-contrast vector coffee cup icon in your system tray / menu bar so it stays clearly visible on both dark and light panels:

- **Empty coffee cup (Inactive)** — screen timeout, screen lock, and system sleep behave normally.
- **Filled steaming coffee cup (Active)** — actively keeps your screen on and prevents your computer from going to sleep.

Under the hood, Insomniac uses native OS power-management locks while active (and cleanly releases them when toggled off or exited):

- **Windows:** Win32 `kernel32.SetThreadExecutionState` (`ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED`)
- **macOS:** Built-in `/usr/bin/caffeinate -d -i -m -s -w <pid>`
- **Linux:**
  1. `org.gnome.SessionManager` Session D-Bus `Inhibit` (GNOME suspend & idle/screen-blanking inhibition)
  2. `org.freedesktop.ScreenSaver` Session D-Bus `Inhibit` (KDE Plasma / FreeDesktop screen dimming & lock inhibition)
  3. `org.freedesktop.PowerManagement.Inhibit` Session D-Bus `Inhibit` (PowerDevil / Xfce sleep inhibition)
  4. `systemd-inhibit --what=idle:sleep` (`systemd-logind` idle and sleep lock)

## Controls
- **Always Minimized:** Launching Insomniac never opens a main window — it always starts minimized directly in your system tray / menu bar with the coffee cup visible.
- **Windows & Linux (KDE Plasma):** Left-click or middle-click the coffee cup icon to toggle between Inactive and Active; right-click to open the menu.
- **macOS & Linux (GNOME):** Click the coffee cup icon to open the menu (middle-click also toggles on Linux).
- **Tray Menu:**
  - **Turn On / Turn Off** — toggle keep-awake state
  - **Settings**
    - **Run on System Boot** — configures native autostart (Windows Registry `HKCU\...\Run`, macOS `~/Library/LaunchAgents/io.github.asteng88.insomniac.plist`, or Linux `~/.config/autostart/insomniac.desktop`)
    - **Start Active on Launch** — optionally activate keep-awake immediately on launch
    - **All Settings...** — preferences dialog
  - **About Insomniac** — version, environment, and author info (`asteng88` / [station88retro.com](https://station88retro.com))
  - **Quit** — cleanly releases all locks and exits

Includes a single-instance guard so launching Insomniac while it is already running refreshes tray icon visibility without creating duplicate icons.

## Installation (Pre-built Installers via GitHub Actions)

Tagged releases (`v*`) automatically compile and publish signed-ready native installers with Insomniac's high-resolution icon bundled for every OS via [`.github/workflows/build-release.yml`](.github/workflows/build-release.yml):

| Platform | Packages Built | Embedded High-Resolution Icon |
| :--- | :--- | :--- |
| **Windows (x64)** | `Insomniac-<ver>-windows-x64-setup.exe` (Inno Setup)<br>`Insomniac-<ver>-windows-x64-portable.zip` | Multi-resolution `insomniac.ico` (16–256px) in installer, `Insomniac.exe`, shortcuts, taskbar & Apps list |
| **macOS (arm64 & x64)** | `Insomniac-<ver>-macos-arm64.dmg`<br>`Insomniac-<ver>-macos-x86_64.dmg` | Apple HIG `insomniac.icns` (16–1024px Retina) in `Insomniac.app` & mounted `.dmg` volume |
| **Linux (x64)** | `Insomniac-<ver>-linux-x86_64.AppImage`<br>`insomniac_<ver>_amd64.deb`<br>`insomniac-<ver>-1.x86_64.rpm` | `insomniac.png` (16–512px hicolor + 1024px runtime) & `insomniac.svg` scalable icon |

### Creating a Release
```bash
git tag v1.0.0
git push origin v1.0.0
```
GitHub Actions will run tests across Windows, macOS, and Linux, compile all installers, generate `SHA256SUMS.txt`, and attach them to the GitHub Release.

## Installing from Source (Linux)

```bash
# Fedora:
sudo dnf install -y python3-pyside6 python3-dbus
# Optional on GNOME so top-bar tray icons are shown:
sudo dnf install -y gnome-shell-extension-appindicator
gnome-extensions enable appindicatorsupport@rgcjonas.gmail.com

git clone https://github.com/asteng88/insomniac.git
cd insomniac
./install.sh
```

Launch **Insomniac** from your application menu (**Utilities → Insomniac**) or run:
```bash
insomniac
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Author & License

Written by **asteng88** ([station88retro.com](https://station88retro.com)).
Released under the [MIT License](LICENSE) — free for everyone to use, modify, and share.
