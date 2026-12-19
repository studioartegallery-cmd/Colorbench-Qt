# rev 1.4
"""
colorbench/core/colors.py

Qt migration step 4b. How a color row is created, numbered, logged and
deleted, with no Flask and no Qt. These are the functions that used to live in
app.py (which now keeps thin wrappers): one implementation, used by the web app
until step 5 and by the Qt pages.

  next_color_number / insert_color   brand-sequence ids ("10-52"): this
        brand's sort order plus the next free sequence; a number taken by
        another connection a moment earlier is retried (rev 1.0 of the retry
        came with step 2f);
  log_activity                       one activity_log row, on the caller's
        transaction so a rollback removes it too;
  basic_set_has_room / add_to_basic_set_if_room   the cap on the Palette,
        counted for each brand and medium on its own;
  uses_of / describe_uses            where colors are in use elsewhere: such a
        color is not deleted (the Library and Admin ask first);
  delete_colors / dependents_of      delete colors and everything that points
        at them; dependents_of counts what a delete would remove or detach, so
        a confirmation can say so before it happens.
"""

import json
import sqlite3
from datetime import datetime

import admin_maintenance as admin_ops
from colorbench.core.library import effective_medium
from colorbench.core.references import _walk, ingredient_reference_count, referenced_numbers

INSERT_NUMBER_RETRIES = 8


def format_munsell(munsell):
    """{hue, value, chroma} -> 'hue value/chroma', or None."""
    if not munsell:
        return None
    return f"{munsell['hue']} {munsell['value']}/{munsell['chroma']}"


def format_viscosity(visc):
    """(low, high) cps -> '1,000-2,000 cps', or None."""
    if not visc:
        return None
    low, high = visc
    return f"{low:,}-{high:,} cps"


def register_brand(conn, brand):
    """Make sure `brand` is in the brands table with a sort_order (the first
    half of every id). Safe to call every time, for any brand string."""
    brand = (brand or "").strip()
    if not brand:
        return
    conn.execute("INSERT OR IGNORE INTO brands (name) VALUES (?)", (brand,))
    row = conn.execute("SELECT sort_order FROM brands WHERE name = ?", (brand,)).fetchone()
    if row["sort_order"] is None:
        next_order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM brands").fetchone()[0]
        conn.execute("UPDATE brands SET sort_order = ? WHERE name = ?", (next_order, brand))


def next_color_number(conn, brand):
    """This brand's sort_order plus the next free sequence number in it,
    appended at the end (an ordinary insert is never re-sorted; only an explicit
    Renumber Library does that). A deleted color's number that a saved ingredient
    list still mentions is not given out again: the list would then mean the new
    color. A blank brand uses the sort_order-0 bucket and is not registered."""
    brand = (brand or "").strip()
    if brand:
        register_brand(conn, brand)
        sort_order = conn.execute("SELECT sort_order FROM brands WHERE name = ?", (brand,)).fetchone()["sort_order"]
        rows = conn.execute("SELECT number FROM colors WHERE brand = ?", (brand,)).fetchall()
    else:
        sort_order = 0
        rows = conn.execute("SELECT number FROM colors WHERE brand IS NULL OR brand = ''").fetchall()
    taken = [str(r["number"]) for r in rows]
    taken += [number for number in referenced_numbers(conn) if number.startswith(f"{sort_order}-")]
    max_seq = 0
    for number in taken:
        try:
            seq = int(number.rsplit("-", 1)[-1])
        except ValueError:
            continue
        max_seq = max(max_seq, seq)
    return f"{sort_order}-{max_seq + 1}"


def insert_color(conn, row):
    """Insert one color and return its new number. Every column of the colors
    table is written (NULL when `row` does not carry it); created_at is stamped
    unless supplied; `number` is always computed here, never accepted."""
    columns = [r[1] for r in conn.execute("PRAGMA table_info(colors)")]
    if not row.get("created_at"):
        row = {**row, "created_at": datetime.now().isoformat(timespec="seconds")}
    placeholders = ", ".join("?" for _ in columns)
    # The next number is read and then inserted; another connection can take it
    # in between. The insert then fails on the primary key, so read again and
    # retry instead of reporting an error for a perfectly savable color. A failed
    # single INSERT undoes only itself, so the caller's earlier work is kept.
    for attempt in range(INSERT_NUMBER_RETRIES):
        number = next_color_number(conn, row.get("brand"))
        values = [number if c == "number" else row.get(c) for c in columns]
        try:
            conn.execute(f"INSERT INTO colors ({', '.join(columns)}) VALUES ({placeholders})", values)
        except sqlite3.IntegrityError as exc:
            if "colors.number" not in str(exc) or attempt == INSERT_NUMBER_RETRIES - 1:
                raise
            continue
        return number


def log_activity(conn, event_type, label):
    conn.execute(
        "INSERT INTO activity_log (event_type, label, created_at) VALUES (?, ?, ?)",
        (event_type, label, datetime.now().isoformat(timespec="seconds")),
    )


def basic_set_has_room(conn, medium, brand):
    """True if the Palette can take one more color of this brand and medium under
    the max_basic_colors cap (Acrylic counts a NULL medium as itself)."""
    cap = conn.execute("SELECT max_basic_colors FROM settings WHERE id = 1").fetchone()
    max_basic = cap["max_basic_colors"] if cap else None
    if max_basic is None:
        return False
    medium = effective_medium(medium)
    in_medium = "(medium = ? OR medium IS NULL)" if medium.lower() == "acrylic" else "medium = ?"
    count = conn.execute(
        f"SELECT COUNT(*) AS n FROM colors WHERE is_basic = 1 AND {in_medium} AND COALESCE(brand, '') = ?",
        (medium, brand or "")).fetchone()["n"]
    return count < max_basic


def add_to_basic_set_if_room(conn, number, medium):
    """Flag a color as part of the Palette unless its brand's cap for that medium
    is full (then silently not: the color exists either way). True if added."""
    row = conn.execute("SELECT brand FROM colors WHERE number = ?", (number,)).fetchone()
    if basic_set_has_room(conn, medium, row["brand"] if row else None):
        conn.execute("UPDATE colors SET is_basic = 1 WHERE number = ?", (number,))
        return True
    return False


def _ingredient_numbers(raw):
    """The color numbers a saved ingredient list mentions."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return set()
    found = set()
    _walk(data, lambda entry: found.add(str(entry["number"])))
    return found


def uses_of(conn, numbers):
    """Where these colors are in use elsewhere: {number: [where, ...]}; a color in no
    use is absent. A color's own recipe and card records are part of it, not a use,
    and neither is a mark in the Palette or a Compare slot. A mix that is being
    deleted along with its ingredient does not hold it back."""
    going = {str(n) for n in numbers}
    found = {}

    def add(number, where):
        if str(number) in going and where not in found.setdefault(str(number), []):
            found[str(number)].append(where)

    for row in conn.execute("""SELECT r.color_number, r.ingredients_json, c.name FROM recipes r
                               JOIN colors c ON c.number = r.color_number ORDER BY r.id"""):
        if str(row["color_number"]) not in going:
            for number in _ingredient_numbers(row["ingredients_json"]):
                add(number, f"the recipe of {row['name']} (#{row['color_number']})")
    for row in conn.execute("""SELECT pc.color_number, p.name FROM project_colors pc
                               JOIN projects p ON p.id = pc.project_id ORDER BY p.name"""):
        add(row["color_number"], f"the project {row['name']}")
    for row in conn.execute("""SELECT s.recipe_json, p.name FROM extraction_swatches s
                               JOIN projects p ON p.id = s.project_id
                               WHERE s.added_to_library = 0 AND s.recipe_json IS NOT NULL"""):
        for number in _ingredient_numbers(row["recipe_json"]):
            add(number, f"an extracted color of the project {row['name']}")
    for row in conn.execute("SELECT start_number, start_name, end_number, end_name FROM shades_exports ORDER BY id"):
        where = f"the saved shade set {row['start_name']} → {row['end_name']}"
        add(row["start_number"], where)
        add(row["end_number"], where)
    for row in conn.execute("SELECT * FROM presets ORDER BY id"):
        for slot in range(1, 6):
            add(row[f"slot{slot}_num"], f"the Mixer preset {row['name']}")
    return {number: places for number, places in found.items() if places}


def describe_uses(places, limit=10):
    """The places as a bulleted list, cut short after `limit`."""
    lines = [f"  • {place}" for place in places[:limit]]
    if len(places) > limit:
        lines.append(f"  • and {len(places) - limit} more")
    return "\n".join(lines)


def dependents_of(conn, numbers):
    """What deleting these colors would remove or detach, by kind."""
    numbers = [str(n) for n in dict.fromkeys(numbers)]
    counts = admin_ops.dependent_counts(conn, numbers)
    counts["ingredient_references"] = ingredient_reference_count(conn, numbers) if numbers else 0
    return counts


def delete_colors(conn, numbers):
    """Delete colors and clean every raw-number relationship. The caller owns
    the transaction and the activity-log entry. Saved ingredient lists that
    mention a deleted color keep their frozen record by design (reported in
    dependents['ingredient_references'])."""
    numbers = [str(n) for n in dict.fromkeys(numbers)]
    if not numbers:
        return {"deleted": 0, "dependents": admin_ops.dependent_counts(conn, [])}
    dependents = dependents_of(conn, numbers)
    marks = ",".join("?" for _ in numbers)
    conn.execute(f"UPDATE extraction_swatches SET library_color_number=NULL WHERE library_color_number IN ({marks})", numbers)
    conn.execute(f"DELETE FROM recipes WHERE color_number IN ({marks})", numbers)
    conn.execute(f"DELETE FROM card_exports WHERE color_number IN ({marks})", numbers)
    conn.execute(f"DELETE FROM project_colors WHERE color_number IN ({marks})", numbers)
    conn.execute(f"DELETE FROM shades_exports WHERE start_number IN ({marks}) OR end_number IN ({marks})", numbers + numbers)
    for slot in range(1, 6):
        conn.execute(f"UPDATE presets SET slot{slot}_num=NULL WHERE slot{slot}_num IN ({marks})", numbers)
    for column in ("compare_slot_1", "compare_slot_2"):
        conn.execute(f"UPDATE settings SET {column}=NULL WHERE {column} IN ({marks})", numbers)
    cur = conn.execute(f"DELETE FROM colors WHERE number IN ({marks})", numbers)
    return {"deleted": cur.rowcount, "dependents": dependents}


_DEPENDENT_TEXT = [
    ("recipes", "{n} saved recipe(s) for this color"),
    ("card_exports", "{n} color card export record(s)"),
    ("project_memberships", "its place in {n} project(s)"),
    ("shade_sets", "{n} saved shade set(s) that start or end on it"),
    ("preset_slots", "{n} Mixer preset slot(s) that use it"),
    ("compare_slots", "{n} Compare slot(s) that hold it"),
]


def describe_dependents(counts):
    """(removed, kept) plain-language lines for a delete confirmation: what goes
    with the color, and what merely loses its link or keeps its own record."""
    removed = [text.format(n=counts.get(key, 0)) for key, text in _DEPENDENT_TEXT if counts.get(key, 0)]
    kept = []
    if counts.get("extraction_links"):
        kept.append(f"{counts['extraction_links']} extracted swatch(es) stay, no longer linked to a library color")
    if counts.get("ingredient_references"):
        kept.append(f"{counts['ingredient_references']} saved mix list(s) that used this color keep their own record of it")
    return removed, kept
