# rev 1.0
"""
colorbench/qt/gamut.py

The screen's gamut for every swatch (Qt migration step 4t). One setting, read from the active screen when a page is
shown (and when screens change in Settings), so a swatch only has to ask `display_hex(color)`.
"""

import sqlite3

from colorbench.core import database, gamut as core

_mode = None


def mode():
    return _mode


def set_mode(value):
    global _mode
    _mode = value or None


def reload(db_path):
    """Read the active screen's gamut. A database problem leaves swatches in sRGB."""
    try:
        with database.connection(db_path) as conn:
            set_mode(core.active_mode(conn))
    except sqlite3.Error:
        set_mode(None)
    return _mode


def wide_function():
    return core.wide_function(_mode)


def display_hex(color):
    """The hex a swatch for this color (a dict with hex_value and, ideally, its Lab columns) should be drawn with."""
    if _mode:
        wide = core.row_wide_hex(color, _mode)
        if wide:
            return wide
    return color.get("hex_value")
