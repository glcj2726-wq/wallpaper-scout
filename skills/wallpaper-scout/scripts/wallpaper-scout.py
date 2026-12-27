#!/usr/bin/env python3
"""Portable entry point. Keep this file next to the wallpaper_scout package."""
import sys

sys.dont_write_bytecode = True
if sys.version_info < (3, 9):
    raise SystemExit("Wallpaper Scout 需要 Python 3.9 或更高版本。")

from wallpaper_scout.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
