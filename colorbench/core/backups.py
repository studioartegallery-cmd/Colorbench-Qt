# rev 1.0
"""
colorbench/core/backups.py

Verified SQLite backups, retention and restore. Moved out of app.py with
explicit paths instead of module globals, so it has no web or GUI
dependency and can be tested against any folder.

rev 1.0: Retention is now kept per kind. Routine backups (the one taken at
every launch, manual ones) are limited to `retention`; protected backups --
the safety copies taken right before an Admin operation or a restore -- are
limited separately to `protected_retention`. Before, one shared limit of 10
meant about ten launches pushed out the very safety copies that exist to
undo a bad Admin operation.
"""
import logging
import os
import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_RETENTION = 10
DEFAULT_PROTECTED_RETENTION = 30

_NAME_PATTERN = re.compile(r"^colorbench-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_\d+-(?P<reason>.+)\.db$")


def database_integrity(path):
    """Returns SQLite's integrity result without creating a missing file."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        return "missing database"
    conn = sqlite3.connect(f"file:{resolved}?mode=ro", uri=True)
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            return result
        foreign_key_problem = conn.execute("PRAGMA foreign_key_check").fetchone()
        return "foreign key violation" if foreign_key_problem else "ok"
    finally:
        conn.close()


def backup_reason(path):
    """The reason label inside a backup's file name ('' if it is not one)."""
    match = _NAME_PATTERN.match(Path(path).name)
    return match.group("reason") if match else ""


def is_protected(path):
    """Safety copies taken before an Admin operation or a restore."""
    reason = backup_reason(path)
    return reason.startswith("admin-") or reason == "pre-restore"


def _newest_first(paths):
    return sorted(paths, key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)


def prune_backups(backups_dir, retention=DEFAULT_RETENTION,
                  protected_retention=DEFAULT_PROTECTED_RETENTION):
    """Deletes the oldest backups beyond each kind's limit."""
    backups = [p for p in Path(backups_dir).glob("colorbench-*.db")]
    routine = [p for p in backups if not is_protected(p)]
    protected = [p for p in backups if is_protected(p)]
    for group, limit in ((routine, retention), (protected, protected_retention)):
        for old_backup in _newest_first(group)[limit:]:
            old_backup.unlink()


def create_backup(db_path, backups_dir, reason="manual", retention=DEFAULT_RETENTION,
                  protected_retention=DEFAULT_PROTECTED_RETENTION):
    """Creates and verifies a consistent SQLite snapshot of db_path.

    SQLite's backup API is used rather than copying the file, so this
    stays safe if a short-lived reader happens to be open. A missing or
    empty database has nothing to protect and returns None. Only a simple
    sanitized reason label enters the file name.
    """
    db_path = Path(db_path)
    backups_dir = Path(backups_dir)
    if not db_path.is_file() or db_path.stat().st_size == 0:
        return None
    safe_reason = re.sub(r"[^a-z0-9-]+", "-", reason.lower()).strip("-") or "manual"
    backups_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
    destination = backups_dir / f"colorbench-{timestamp}-{safe_reason}.db"
    source = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    target = sqlite3.connect(destination)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    integrity = database_integrity(destination)
    if integrity != "ok":
        destination.unlink(missing_ok=True)
        raise RuntimeError(f"backup integrity check failed: {integrity}")
    prune_backups(backups_dir, retention, protected_retention)
    logger.info("Database backup created: %s (%s)", destination.name, reason)
    return destination


def list_backups(backups_dir):
    backups_dir = Path(backups_dir)
    backups_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in _newest_first(list(backups_dir.glob("colorbench-*.db"))):
        stat_result = path.stat()
        rows.append({
            "name": path.name,
            "created_at": datetime.fromtimestamp(stat_result.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "size_kb": max(1, round(stat_result.st_size / 1024)),
            "protected": is_protected(path),
        })
    return rows


def restore_backup(db_path, backups_dir, filename, retention=DEFAULT_RETENTION,
                   protected_retention=DEFAULT_PROTECTED_RETENTION):
    """Atomically restores one verified backup and returns its safety backup.

    The selected path must be a direct child of backups_dir. The live
    database is backed up first, and the selected snapshot is restored
    into a temporary database and integrity-checked before os.replace()
    makes it live in one atomic filesystem operation.
    """
    db_path = Path(db_path)
    backups_dir = Path(backups_dir)
    backup_path = (backups_dir / (filename or "")).resolve()
    if backup_path.parent != backups_dir.resolve() or not backup_path.is_file() or backup_path.suffix != ".db":
        raise ValueError("That backup does not exist.")
    integrity = database_integrity(backup_path)
    if integrity != "ok":
        raise ValueError(f"That backup failed its integrity check: {integrity}")

    backups_dir.mkdir(parents=True, exist_ok=True)
    staged_path = backups_dir / f".restore-{uuid.uuid4().hex}.db"
    source = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
    staged = sqlite3.connect(staged_path)
    try:
        source.backup(staged)
    finally:
        staged.close()
        source.close()
    try:
        staged_integrity = database_integrity(staged_path)
        if staged_integrity != "ok":
            raise RuntimeError(f"restored database failed its integrity check: {staged_integrity}")
        # Stage the chosen snapshot before creating the safety backup:
        # retention pruning must never be able to remove the selected
        # backup between validation and restore.
        safety_backup = create_backup(db_path, backups_dir, "pre-restore", retention, protected_retention)
        os.replace(staged_path, db_path)
    finally:
        staged_path.unlink(missing_ok=True)
    logger.warning("Database restored from %s; safety backup: %s", backup_path.name,
                   safety_backup.name if safety_backup else "none")
    return safety_backup
