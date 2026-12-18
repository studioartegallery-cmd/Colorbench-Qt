# rev 1.0
"""
colorbench/core/filenames.py

Qt migration step 4h. Turning a color name into something safe to use as a file name.
"""

import re

_UNSAFE = re.compile(r'[\\/:*?"<>|]')


def sanitize_filename(name):
    """`name` without the characters a file name can't hold, or "Untitled"."""
    cleaned = _UNSAFE.sub("", name or "").strip()
    return cleaned if cleaned else "Untitled"
