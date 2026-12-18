# rev 1.2
"""
colorbench/core/paths.py

Where ColorBench keeps its files (Qt migration step 5). Everything lives under one data folder: the database next to
`photos`, `cards`, `swatches`, `shades`, `calibration`, `exports`, `backups` and `logs`.
"""

import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]          # the source tree (tutorial images, fonts, ...)
FOLDERS = ("photos", "cards", "swatches", "shades", "calibration", "exports", "backups", "logs")
DB_NAME = "colorbench.db"


def data_root():
    """The folder holding the library and its files: $COLORBENCH_DATA when set (tests, a second library), else
    ColorBench's own folder in the XDG data directory (~/.local/share/colorbench)."""
    override = os.environ.get("COLORBENCH_DATA")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_DATA_HOME")
    base = Path(base) if base and Path(base).is_absolute() else Path.home() / ".local" / "share"
    return base / "colorbench"


def db_path(root):
    return Path(root) / DB_NAME


def folder(root, name):
    return Path(root) / name


def ensure_folders(root):
    """Create the data folder and every folder below it. Safe to call on every start."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for name in FOLDERS:
        (root / name).mkdir(exist_ok=True)
