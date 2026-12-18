# rev 1.4
"""
colorbench/core/settings.py

Qt migration step 4e. Everything the Settings page edits, without Flask or Qt:
the one settings row (username, Mixer slot percentages, maximum Palette colors,
Prediction pool, welcome screen flag), the Family / Brand / Medium lists with
their in-use counts, Container presets, Screen profiles, and the activity log
(export to CSV, delete past days).

Rules as in the web Settings page, with these deliberate differences:
  * a preset percentage that is not a finite number in 0..100000 is rejected
    (the web page accepted "nan" and "inf");
  * a preset slot may only name a color that exists;
  * making a screen active that does not exist changes nothing (the web page
    left every screen inactive).
Operations raise SettingsError with a message meant to be shown as-is.
"""

import csv
from datetime import datetime

from colorbench.core import colors as core_colors
from colorbench.core.validation import finite_float

DEFAULT_SLOT_PERCENTAGES = [50, 50, 25, 25, 12.5]
DEFAULT_BASIC_SET_MAX = 500
DEFAULT_PREDICTION_POOL = "basic"
POOLS = ("basic", "library")
GAMUT_MODES = ("srgb", "display-p3", "a98-rgb")
GAMUT_LABELS = {"srgb": "sRGB", "display-p3": "Display P3", "a98-rgb": "Adobe RGB (1998)"}
PRESET_SLOTS = 5
PERCENT_MAX = 100000


class SettingsError(ValueError):
    """A refused change; str(error) is the message to show."""


# ----- the settings row ---------------------------------------------------------
def get_settings(conn):
    row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    return {
        "username": row["username"] or "",
        "percentages": [row[f"slot{i}_pct"] for i in range(1, 6)],
        "max_basic_colors": row["max_basic_colors"] or DEFAULT_BASIC_SET_MAX,
        "prediction_pool": row["prediction_pool"] or DEFAULT_PREDICTION_POOL,
        "welcome_at_launch": bool(row["welcome_at_launch"]),
    }


def save_settings(conn, username, percentages, max_basic_colors, prediction_pool):
    """Save the "defaults" form. `username=None` leaves the stored name alone
    (the Qt page has no such field). Values may be text or numbers. An unreadable or
    out-of-range percentage becomes 0; a maximum that is not a whole number above
    zero, or a pool that is not basic/library, leaves the stored value alone."""
    if username is not None:
        conn.execute("UPDATE settings SET username = ? WHERE id = 1", (username.strip(),))
    save_slot_percentages(conn, percentages)
    try:
        parsed = int(str(max_basic_colors).strip())
    except ValueError:
        parsed = 0
    if parsed > 0:
        conn.execute("UPDATE settings SET max_basic_colors = ? WHERE id = 1", (parsed,))
    pool = str(prediction_pool or "").strip()
    if pool in POOLS:
        conn.execute("UPDATE settings SET prediction_pool = ? WHERE id = 1", (pool,))


def save_slot_percentages(conn, values):
    """Remember the Mixer's five slot percentages (it saves them as you type).
    An unreadable or out-of-range one is stored as 0."""
    pcts = []
    for raw in list(values)[:5]:
        try:
            pcts.append(finite_float(str(raw).strip(), 0, PERCENT_MAX))
        except ValueError:
            pcts.append(0)
    while len(pcts) < 5:
        pcts.append(0)
    conn.execute("UPDATE settings SET slot1_pct = ?, slot2_pct = ?, slot3_pct = ?, slot4_pct = ?, slot5_pct = ? WHERE id = 1",
                 tuple(pcts))


def set_welcome_at_launch(conn, show):
    conn.execute("UPDATE settings SET welcome_at_launch = ? WHERE id = 1", (int(bool(show)),))


def admin_warning_dismissed(conn):
    row = conn.execute("SELECT admin_warning_dismissed FROM settings WHERE id = 1").fetchone()
    return bool(row and row["admin_warning_dismissed"])


def dismiss_admin_warning(conn):
    """The Admin page's danger notice is not shown again ("Don't show this again")."""
    conn.execute("UPDATE settings SET admin_warning_dismissed = 1 WHERE id = 1")


# ----- families, brands, mediums ----------------------------------------------------
def _plural(n):
    return f"{n} color{'s' if n != 1 else ''}"


def families(conn):
    rows = conn.execute("""
        SELECT f.name AS name, COUNT(c.number) AS color_count
        FROM families f LEFT JOIN colors c ON c.family = f.name
        GROUP BY f.name ORDER BY f.name""").fetchall()
    return [{"name": r["name"], "color_count": r["color_count"]} for r in rows]


def brands(conn):
    rows = conn.execute("""
        SELECT b.name AS name, COUNT(c.number) AS color_count
        FROM brands b LEFT JOIN colors c ON c.brand = b.name
        GROUP BY b.name ORDER BY b.name COLLATE NOCASE""").fetchall()
    return [{"name": r["name"], "color_count": r["color_count"]} for r in rows]


def mediums(conn):
    """Acrylic also counts every color whose medium was never written (NULL)."""
    rows = conn.execute("""
        SELECT b.name AS name, COUNT(c.number) AS color_count
        FROM mediums b
        LEFT JOIN colors c ON c.medium = b.name OR (LOWER(b.name) = 'acrylic' AND c.medium IS NULL)
        GROUP BY b.name ORDER BY b.name COLLATE NOCASE""").fetchall()
    return [{"name": r["name"], "color_count": r["color_count"]} for r in rows]


def add_family(conn, name):
    """Families are stored lower case so 'Metallics' and 'metallics' are one."""
    name = (name or "").strip().lower()
    if not name:
        raise SettingsError("A family needs a name.")
    if conn.execute("SELECT 1 FROM families WHERE name = ?", (name,)).fetchone():
        raise SettingsError(f'"{name}" is already in the list.')
    conn.execute("INSERT INTO families (name) VALUES (?)", (name,))
    return name


def delete_family(conn, name):
    n = conn.execute("SELECT COUNT(*) FROM colors WHERE family = ?", (name,)).fetchone()[0]
    if n > 0:
        raise SettingsError(f'"{name}" is still on {_plural(n)} -- reassign them first.')
    conn.execute("DELETE FROM families WHERE name = ?", (name,))


def add_brand(conn, name):
    """Stored as typed; uniqueness ignores case."""
    name = (name or "").strip()
    if not name:
        raise SettingsError("A brand needs a name.")
    if conn.execute("SELECT 1 FROM brands WHERE LOWER(name) = LOWER(?)", (name,)).fetchone():
        raise SettingsError(f'"{name}" is already in the list.')
    core_colors.register_brand(conn, name)
    return name


def delete_brand(conn, name):
    n = conn.execute("SELECT COUNT(*) FROM colors WHERE brand = ?", (name,)).fetchone()[0]
    if n > 0:
        raise SettingsError(f'"{name}" is still on {_plural(n)} -- reassign them first.')
    projects = conn.execute("SELECT COUNT(*) FROM projects WHERE brand = ?", (name,)).fetchone()[0]
    if projects:
        raise SettingsError(f'"{name}" still has {projects} project{"" if projects == 1 else "s"} -- delete '
                            f'{"it" if projects == 1 else "them"} first.')
    conn.execute("DELETE FROM brands WHERE name = ?", (name,))


def add_medium(conn, name):
    name = (name or "").strip()
    if not name:
        raise SettingsError("A medium needs a name.")
    if conn.execute("SELECT 1 FROM mediums WHERE LOWER(name) = LOWER(?)", (name,)).fetchone():
        raise SettingsError(f'"{name}" is already in the list.')
    conn.execute("INSERT INTO mediums (name) VALUES (?)", (name,))
    return name


def delete_medium(conn, name):
    if name.strip().lower() == "acrylic":
        n = conn.execute("SELECT COUNT(*) FROM colors WHERE medium = ? OR medium IS NULL", (name,)).fetchone()[0]
    else:
        n = conn.execute("SELECT COUNT(*) FROM colors WHERE medium = ?", (name,)).fetchone()[0]
    if n > 0:
        raise SettingsError(f'"{name}" is still on {_plural(n)} -- reassign them first.')
    conn.execute("DELETE FROM mediums WHERE name = ?", (name,))


# ----- container presets ------------------------------------------------------------
PRESET_COLUMNS = ["name"] + [f"slot{i}_{part}" for i in range(1, 6) for part in ("num", "pct")]


def presets(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM presets ORDER BY id").fetchall()]


def clean_preset(conn, name, slots):
    """`slots` is five (number, percentage) pairs of text or None. Blank means
    unused (NULL). A number must be an existing color; a percentage must be a
    finite number in 0..100000. Returns the column->value dict to store."""
    fields = {"name": (name or "").strip() or "Untitled"}
    slots = list(slots) + [("", "")] * (PRESET_SLOTS - len(slots))
    for i, (num, pct) in enumerate(slots[:PRESET_SLOTS], start=1):
        num = (str(num).strip() if num is not None else "") or None
        if num is not None and conn.execute("SELECT 1 FROM colors WHERE number = ?", (num,)).fetchone() is None:
            raise SettingsError(f"Slot {i}: there is no color numbered {num}.")
        pct_text = (str(pct).strip() if pct is not None else "")
        value = None
        if pct_text:
            try:
                value = finite_float(pct_text, 0, PERCENT_MAX)
            except ValueError:
                raise SettingsError(f"Slot {i}: the percentage must be a number from 0 to {PERCENT_MAX}.") from None
        fields[f"slot{i}_num"], fields[f"slot{i}_pct"] = num, value
    return fields


def add_preset(conn, name, slots):
    fields = clean_preset(conn, name, slots)
    cur = conn.execute(
        f"INSERT INTO presets ({', '.join(PRESET_COLUMNS)}) VALUES ({', '.join('?' for _ in PRESET_COLUMNS)})",
        [fields[c] for c in PRESET_COLUMNS])
    return cur.lastrowid


def update_preset(conn, preset_id, name, slots):
    fields = clean_preset(conn, name, slots)
    conn.execute(f"UPDATE presets SET {', '.join(c + ' = ?' for c in PRESET_COLUMNS)} WHERE id = ?",
                 [fields[c] for c in PRESET_COLUMNS] + [preset_id])


def delete_preset(conn, preset_id):
    conn.execute("DELETE FROM presets WHERE id = ?", (preset_id,))


# ----- screens -----------------------------------------------------------------------
def screens(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM screens ORDER BY id DESC").fetchall()]


def _screen_fields(name, model, gamut_mode):
    name = (name or "").strip()
    if not name:
        raise SettingsError("A screen needs a name.")
    gamut = (gamut_mode or "").strip()
    return name, (model or "").strip() or None, gamut if gamut in GAMUT_MODES else "srgb"


def add_screen(conn, name, model="", gamut_mode="srgb"):
    """The first screen ever added becomes the active one."""
    name, model, gamut = _screen_fields(name, model, gamut_mode)
    has_any = conn.execute("SELECT 1 FROM screens LIMIT 1").fetchone() is not None
    cur = conn.execute("INSERT INTO screens (name, model, gamut_mode, is_active) VALUES (?, ?, ?, ?)",
                       (name, model, gamut, 0 if has_any else 1))
    return cur.lastrowid


def update_screen(conn, screen_id, name, model, gamut_mode):
    """Never touches which screen is active."""
    name, model, gamut = _screen_fields(name, model, gamut_mode)
    conn.execute("UPDATE screens SET name = ?, model = ?, gamut_mode = ? WHERE id = ?", (name, model, gamut, screen_id))


def delete_screen(conn, screen_id):
    conn.execute("DELETE FROM screens WHERE id = ?", (screen_id,))


def set_active_screen(conn, screen_id):
    """Exactly one screen active. An unknown id changes nothing. Returns True if set."""
    if conn.execute("SELECT 1 FROM screens WHERE id = ?", (screen_id,)).fetchone() is None:
        return False
    conn.execute("UPDATE screens SET is_active = 0")
    conn.execute("UPDATE screens SET is_active = 1 WHERE id = ?", (screen_id,))
    return True


# ----- activity log ---------------------------------------------------------------------
def export_activity_log(conn, directory, now=None):
    """Write the whole log, oldest first, to activity_log_<date>_<time>.csv in
    `directory`. Returns (path, row_count). Raises SettingsError if it cannot be saved."""
    now = now or datetime.now()
    rows = conn.execute("SELECT event_type, label, created_at FROM activity_log ORDER BY created_at ASC").fetchall()
    path = directory / f"activity_log_{now.strftime('%Y-%m-%d_%H%M%S')}.csv"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["event_type", "label", "created_at"])
            for r in rows:
                writer.writerow([r["event_type"], r["label"], r["created_at"]])
    except OSError as exc:
        raise SettingsError(f"Could not save the CSV -- {exc}") from exc
    return path, len(rows)


def delete_past_activity(conn, now=None):
    """Delete every entry dated before today (today's are always kept). Returns the count."""
    today = (now or datetime.now()).strftime("%Y-%m-%d")
    return conn.execute("DELETE FROM activity_log WHERE substr(created_at, 1, 10) < ?", (today,)).rowcount


# ----- Ignore Custom Colors (set from any page that shows the box, remembered between runs) ----------------------------
def ignore_custom_colors(conn):
    row = conn.execute("SELECT ignore_custom_colors FROM settings WHERE id = 1").fetchone()
    return True if row is None or row["ignore_custom_colors"] is None else bool(row["ignore_custom_colors"])


def set_ignore_custom_colors(conn, value):
    conn.execute("UPDATE settings SET ignore_custom_colors = ? WHERE id = 1", (int(bool(value)),))
