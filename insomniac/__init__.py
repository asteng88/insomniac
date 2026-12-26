"""Insomniac — Cross-platform system tray utility for Windows, macOS, and Linux to keep your screen awake and prevent sleep."""

from __future__ import annotations

import sys

__version__ = "1.0.0"
__author__ = "asteng88"
__website__ = "https://station88retro.com"


def main() -> int:
    from .tray_app import run_app

    return run_app(sys.argv[1:])
