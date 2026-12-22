"""Where N.I.X. Economy finds its files.

As a Python script, everything is in the folder of the .py files.
As a packaged .exe (PyInstaller), the bundled files (languages, charts, interface files) are unpacked by
PyInstaller, while the player's own files (economy.db, config.json, history pages) are kept next to the .exe.
"""
import os
import sys

FROZEN = getattr(sys, "frozen", False)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# bundled, read-only files: lang/, vendor/, gen/
RESOURCE_DIR = getattr(sys, "_MEIPASS", SCRIPT_DIR)
# the player's own data
DATA_DIR = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else SCRIPT_DIR
