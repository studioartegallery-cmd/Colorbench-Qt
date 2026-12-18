# rev 1.1
"""
colorbench/core/housekeeping.py

Removes leftover temporary files. Staged Inspect photos, half-finished
uploads and interrupted restores are normally cleaned up by the code that
made them, but a crash or an abandoned session used to leave them behind
forever (hundreds of MB in photos/).

Only dot-files matching the exact temporary-name patterns below are touched,
and only when they are older than the stated age -- never a real photo, card
or backup.
"""
import fnmatch
import logging
import time
from pathlib import Path

logger = logging.getLogger(__name__)

HOUR = 3600
DAY = 24 * HOUR

# (folder attribute, glob pattern, minimum age in seconds)
PHOTO_TEMP_RULES = [
    (".inspect_*", DAY),            # Inspect sessions expire after a day
    (".*.uploading*", HOUR),        # interrupted calibration/verify uploads
    (".warmup_probe.*", HOUR),
]
BACKUP_TEMP_RULES = [
    (".restore-*.db", HOUR),        # interrupted restore staging file
]


def sweep(directory, rules, now=None):
    """Delete stale temp files in `directory`; returns the paths removed."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    now = time.time() if now is None else now
    removed = []
    for path in directory.iterdir():
        if not path.is_file() or not path.name.startswith("."):
            continue
        for pattern, max_age in rules:
            if fnmatch.fnmatchcase(path.name, pattern):
                try:
                    if now - path.stat().st_mtime >= max_age:
                        path.unlink()
                        removed.append(path)
                except OSError:
                    logger.warning("Could not remove temp file %s", path, exc_info=True)
                break
    if removed:
        logger.info("Removed %d stale temp file(s) from %s", len(removed), directory)
    return removed


def sweep_app_folders(photos_dir, calibration_dir, backups_dir, now=None):
    removed = []
    removed += sweep(photos_dir, PHOTO_TEMP_RULES, now)
    removed += sweep(calibration_dir, PHOTO_TEMP_RULES, now)
    removed += sweep(backups_dir, BACKUP_TEMP_RULES, now)
    return removed


def prune_activity_log(conn, now=None, days=30):
    """Automatic housekeeping at start: delete activity-log rows older than a rolling `days`-day window (a plain
    YYYY-MM-DD comparison, as created_at is always an ISO timestamp). Returns the number deleted."""
    from datetime import datetime, timedelta
    cutoff = ((now or datetime.now()) - timedelta(days=days)).strftime("%Y-%m-%d")
    return conn.execute("DELETE FROM activity_log WHERE substr(created_at, 1, 10) < ?", (cutoff,)).rowcount
