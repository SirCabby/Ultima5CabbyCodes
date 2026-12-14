#!/usr/bin/env python3
"""Ultima V Save Editor - launcher.

    python3 u5editor.py [SAVE_FOLDER]

Needs Python 3.9+ and PySide6 (or PyQt6):  pip install PySide6
"""

import os
import sys

sys.dont_write_bytecode = True          # keep the save folder free of __pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if sys.version_info < (3, 9):
    sys.exit("Python 3.9 or newer is required.")

try:
    from u5gui.app import main
except ImportError as exc:
    if "PySide6" in str(exc) or "PyQt6" in str(exc):
        sys.exit("The editor needs Qt for Python. Install it with:\n\n    python3 -m pip install PySide6\n")
    raise

if __name__ == "__main__":
    sys.exit(main())
