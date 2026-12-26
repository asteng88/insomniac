#!/usr/bin/env python3
from __future__ import annotations

import sys

from insomniac.tray_app import run_app


def main() -> int:
    return run_app(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
