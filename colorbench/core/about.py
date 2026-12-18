# rev 1.3
"""
colorbench/core/about.py

Qt migration step 4r. What the About page reports, read fresh each time: the application version, every revisioned
source file with its current revision, and the installed version of each dependency. No Flask, no Qt.
"""

import platform
import re
import sqlite3
from importlib import metadata as importlib_metadata
from pathlib import Path

from colorbench.core.version import APP_VERSION

TITLE = "ColorBench"
SUBTITLE = "A personal color library, mixing simulator and colorimetric sensing software"
DESCRIPTION = ("A personal working environment for building a measured color library, exploring paint mixtures, predicting "
               "recipes, comparing colors, generating harmonies and gradients, and incorporating colors extracted from "
               "physical and photographic sources.")
AUTHOR = "StudioArte by Enrico Malatesta"
COPYRIGHT = "Copyright © 2026\nStudioArte · Enrico Malatesta"
LICENSE_NAME = "MIT License"
LICENSE_TEXT = ("ColorBench is released under the MIT License: anyone may use, copy, change and share it, as long as the "
                "copyright and license notice stay with it. The Mixbox mixing engine (CC BY-NC, non-commercial) and the "
                "paint and reference color data keep their own terms.")

# One-time import scripts that are not part of the running program.
ROOT_PY_EXCLUSIONS = {"import_golden_lines.py", "import_liquitex_lines.py", "import_winton_oil.py", "import_daniel_smith_lines.py"}
_REVISION_PATTERN = re.compile(r"rev\s+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)


def read_revision(path):
    """The revision on a source file's first line (second line after a shebang); '?' when there is none."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            first = f.readline()
            candidate = f.readline() if first.startswith("#!") else first
    except OSError:
        return "?"
    match = _REVISION_PATTERN.search(candidate)
    return match.group(1) if match else "?"


def tracked_sources(root):
    """(relative name, path) of every revisioned program file under root, sorted by name: the top-level .py/.sh files and
    everything in the colorbench package."""
    root = Path(root)
    paths = [p for p in root.glob("*.py") if p.name not in ROOT_PY_EXCLUSIONS]
    paths += root.glob("*.sh")
    paths += (root / "colorbench").rglob("*.py")
    paths = [p for p in paths if "__pycache__" not in p.parts]
    return [(p.relative_to(root).as_posix(), p) for p in sorted(set(paths), key=lambda p: p.relative_to(root).as_posix())]


def file_revisions(root):
    return [{"file": name, "revision": read_revision(path)} for name, path in tracked_sources(root)]


def _pkg_version(*names):
    for name in names:
        try:
            return importlib_metadata.version(name)
        except importlib_metadata.PackageNotFoundError:
            continue
    return None


def dependency_versions():
    """The installed version of every third-party package the program relies on (plus Python and SQLite);
    "unknown" when a package cannot be found."""
    try:
        import mixbox
        mixbox_version = _pkg_version("mixbox", "pymixbox") or getattr(mixbox, "__version__", None)
    except ImportError:
        mixbox_version = None
    entries = [
        ("Python", platform.python_version()),
        ("PySide6 (Qt)", _pkg_version("PySide6", "pyside6")),
        ("Pillow", _pkg_version("pillow", "Pillow")),
        ("ReportLab", _pkg_version("reportlab")),
        ("Mixbox", mixbox_version),
        ("NumPy", _pkg_version("numpy")),
        ("Colour Science", _pkg_version("colour-science", "colour")),
        ("SciPy", _pkg_version("scipy")),
        ("SQLite", sqlite3.sqlite_version),
    ]
    return [{"name": name, "version": version or "unknown"} for name, version in entries]


def summary(root):
    revisions = file_revisions(root)
    deps = dependency_versions()
    return {"version": APP_VERSION, "revisions": revisions, "dependencies": deps}
