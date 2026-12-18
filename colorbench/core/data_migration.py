# rev 1.0
"""
colorbench/core/data_migration.py

Qt migration step 6. Bringing an existing library (the database and its photos, cards, swatches, shades, calibration
pictures and exports) into ColorBench's own data folder.

It is a COPY: the source is opened read-only and is never changed, moved or deleted, so the old installation keeps
working exactly as it was. The database is copied with SQLite's backup API (a consistent snapshot even if the old
program is still open), then checked.

  library_in(folder)       True if `folder` holds a library (a colorbench.db)
  candidate_sources(...)   the folders worth offering on first run
  copy_library(src, dst)   do the copy; returns what was copied
"""

import shutil
import sqlite3
from pathlib import Path

from colorbench.core import paths

COPIED_FOLDERS = ("photos", "cards", "swatches", "shades", "calibration", "exports")


class MigrationError(ValueError):
    """A refusal with a message to show."""


def library_in(folder):
    return (Path(folder) / paths.DB_NAME).is_file()


def candidate_sources(project_dir, data_dir):
    """Folders that hold a library and are not the destination: the program's own folder, then a sibling folder
    called Code (where the web version lived)."""
    data_dir = Path(data_dir).resolve()
    found = []
    for folder in (Path(project_dir), Path(project_dir).parent / "Code"):
        try:
            resolved = folder.resolve()
        except OSError:
            continue
        if resolved != data_dir and library_in(resolved) and resolved not in found:
            found.append(resolved)
    return found


def _copy_database(src_db, dst_db):
    source = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
    try:
        target = sqlite3.connect(dst_db)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    check = sqlite3.connect(dst_db)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if result != "ok":
        raise MigrationError(f"the copy of the database did not pass its integrity check ({result})")


def copy_library(src, dst):
    """Copy the library in `src` into the (new or empty) folder `dst`. Returns {"colors", "files"}.
    Refuses when there is nothing to copy, when `dst` already holds a library, or when both are the same folder.
    If anything fails, what was written to `dst` is removed again and the source is untouched."""
    src, dst = Path(src), Path(dst)
    if not library_in(src):
        raise MigrationError(f"there is no ColorBench library in {src}")
    if src.resolve() == dst.resolve():
        raise MigrationError("the library is already there")
    if library_in(dst):
        raise MigrationError(f"{dst} already holds a library; it was left as it is")
    created = not dst.exists()
    dst.mkdir(parents=True, exist_ok=True)
    written = [dst / paths.DB_NAME]
    try:
        _copy_database(src / paths.DB_NAME, dst / paths.DB_NAME)
        files = 0
        for name in COPIED_FOLDERS:
            folder = src / name
            if not folder.is_dir():
                continue
            target = dst / name
            existed = target.exists()
            shutil.copytree(folder, target, dirs_exist_ok=True, symlinks=False)
            if not existed:
                written.append(target)
            files += sum(1 for p in folder.rglob("*") if p.is_file())
        with sqlite3.connect(dst / paths.DB_NAME) as conn:
            colors = conn.execute("SELECT COUNT(*) FROM colors").fetchone()[0]
    except Exception as exc:
        for item in reversed(written):
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
        if created:
            shutil.rmtree(dst, ignore_errors=True)
        if isinstance(exc, MigrationError):
            raise
        raise MigrationError(f"could not copy the library -- {exc}") from exc
    return {"colors": colors, "files": files}
