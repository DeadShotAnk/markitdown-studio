"""PyInstaller-friendly entry script for MarkItDown Studio."""

import sys
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parent / "src")
if not getattr(sys, "frozen", False) and _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from markitdown_app.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
