# rev 1.0
"""
colorbench/core/welcome.py

Qt migration step 4r. The Welcome screen's data: the persistent activity log (newest first), its category names, and the
launch bookkeeping. The setting that turns the screen on or off at launch is in colorbench.core.settings.
"""

from datetime import datetime

# [event_type, display name]: the filter chips and the small tag on each row.
CATEGORIES = [
    ("color_added", "Colors added"),
    ("mix_saved", "Mixes saved"),
    ("card_created", "Cards created"),
    ("shade_exported", "Shades exported"),
    ("project_created", "Projects created"),
    ("color_added_to_project", "Colors added to projects"),
    ("color_deleted", "Colors deleted"),
    ("colors_bulk_deleted", "Colors bulk deleted"),
    ("project_deleted", "Projects deleted"),
    ("color_removed_from_project", "Colors removed from projects"),
    ("shade_deleted", "Shades deleted"),
]
CATEGORY_NAMES = dict(CATEGORIES)


def activity_entries(conn):
    """Every activity-log entry, newest first, as {"event_type", "label", "at"}; None when nothing has ever been logged."""
    rows = conn.execute("SELECT event_type, label, created_at FROM activity_log ORDER BY created_at DESC").fetchall()
    if not rows:
        return None
    return [{"event_type": r["event_type"], "label": r["label"], "at": r["created_at"].replace("T", " ")} for r in rows]


def launch_welcome(conn):
    """Called once per launch: whether the Welcome screen should open now (the launch setting is on). Records the launch
    time when it does."""
    row = conn.execute("SELECT welcome_at_launch FROM settings WHERE id = 1").fetchone()
    if not (row and row["welcome_at_launch"]):
        return False
    conn.execute("UPDATE settings SET last_launch_at = ? WHERE id = 1", (datetime.now().isoformat(timespec="seconds"),))
    return True
