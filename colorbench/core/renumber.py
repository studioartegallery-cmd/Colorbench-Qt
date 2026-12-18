# rev 1.0
"""
colorbench/core/renumber.py

Qt migration step 4q. Renumber Library (the Admin action) and the shared "change color identifiers" step, moved out of
app.py unchanged: every color gets "<brand order>-<sequence>" from brand, family and name, and every table that holds
a color number (plus the numbers inside saved recipe snapshots) is updated in the same pass.
"""

from colorbench.core.references import remap_snapshot_numbers

FAMILY_SEQUENCE_ORDER = [
    "whites", "greys", "yellows", "greens", "blues",
    "reds", "oranges", "violets", "browns", "blacks",
]


def family_sequence_rank(family):
    """Where `family` falls in Renumber Library's fixed grouping order
    (FAMILY_SEQUENCE_ORDER) -- anything not in that list (a NULL/blank
    family, or a leftover tag like "magentas" Enrico hasn't reassigned
    yet) sorts after every real entry, by returning an index one past
    the end of the list."""
    family = (family or "").strip().lower()
    try:
        return FAMILY_SEQUENCE_ORDER.index(family)
    except ValueError:
        return len(FAMILY_SEQUENCE_ORDER)


MAPPING_TARGETS = [
    ("colors", "number"),
    ("recipes", "color_number"),
    ("card_exports", "color_number"),
    ("project_colors", "color_number"),
    ("extraction_swatches", "library_color_number"),
    ("shades_exports", "start_number"),
    ("shades_exports", "end_number"),
    ("presets", "slot1_num"),
    ("presets", "slot2_num"),
    ("presets", "slot3_num"),
    ("presets", "slot4_num"),
    ("presets", "slot5_num"),
    ("settings", "compare_slot_1"),
    ("settings", "compare_slot_2"),
]


def apply_mapping(conn, mapping):
    """Applies `mapping` (old identifier string -> new identifier
    string) to colors.number and every table that stores a raw
    reference to it (MAPPING_TARGETS above). Goes through a
    guaranteed-unique temporary value first, then the real new value,
    so reassigning an identifier that some other color currently
    already holds (e.g. Renumber Library compacting a gap: color
    "3-50" moving down to "3-42", a slot another color currently
    occupies) can never trip a UNIQUE/PRIMARY KEY collision partway
    through -- safe regardless of update ordering. Shared by both the
    Admin page's explicit Renumber Library action and the one-time
    _migrate_colors_number_format() schema migration.

    Foreign keys are turned off for the duration: SQLite checks a
    parent-key UPDATE against every child row still referencing the
    OLD value at that exact statement, not just the final state once
    every table is done -- with PRAGMA foreign_keys ON (every
    connection's default, see get_connection()), renaming colors.
    number out from under a still-unrenamed card_exports/recipes/etc.
    row raises a FOREIGN KEY constraint failure immediately, no matter
    which table this function touches first. Off is only safe here
    because every reference this function ever writes is immediately
    re-validated against real data (the temp-then-final two-phase
    update above, applied consistently to every table in
    MAPPING_TARGETS) -- by the time this function returns,
    every reference points at a real, current colors.number row again.
    PRAGMA foreign_keys can't be toggled mid-transaction, so this
    commits first (durable, whatever the caller had pending) and
    commits again before turning it back on."""
    changed = {old: new for old, new in mapping.items() if old != new}
    if not changed:
        return
    temp_of = {old: f"__renumber_tmp__{old}" for old in changed}

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        existing_tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        existing_columns = {
            table: {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            for table in existing_tables
        }
        for table, column in MAPPING_TARGETS:
            if table not in existing_tables or column not in existing_columns[table]:
                continue
            conn.executemany(
                f"UPDATE {table} SET {column} = ? WHERE {column} = ?",
                [(temp_of[old], old) for old in changed],
            )
        for table, column in MAPPING_TARGETS:
            if table not in existing_tables or column not in existing_columns[table]:
                continue
            conn.executemany(
                f"UPDATE {table} SET {column} = ? WHERE {column} = ?",
                [(new, temp_of[old]) for old, new in changed.items()],
            )
        # The saved ingredient lists (recipes, card snapshots, extraction
        # swatches) carry color numbers inside JSON, not in real columns --
        # remap those too, or cards keep printing old numbers and the next
        # export sees a changed snapshot (colorbench/core/references.py).
        remap_snapshot_numbers(conn, changed)
        conn.commit()
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def renumber_library(conn):
    """
    Renumber Library, the Admin page's own action -- recalculates
    every existing color's identifier from scratch, following the
    brand/family/alphabetical rule in goal_color_id_and_admin_page.md
    section 1. Colors are grouped by brand (ordered by brands.
    sort_order; a color with no brand or an unregistered one falls
    into the sort_order-0 bucket, same as _next_color_number()'s own
    fallback), then within each brand by family (FAMILY_SEQUENCE_
    ORDER's fixed order; anything outside that list sorts after it --
    see family_sequence_rank()), then alphabetically by name. Every
    table holding a raw color_number reference is updated in the same
    pass (apply_mapping) so nothing is left pointing at a
    stale identifier. Never deletes any data. The caller owns the
    transaction (commit/rollback) and runs this only from the explicit
    Admin route -- never automatically.
    """
    brand_sort_order = {
        r["name"]: (r["sort_order"] if r["sort_order"] is not None else 0)
        for r in conn.execute("SELECT name, sort_order FROM brands").fetchall()
    }

    colors = conn.execute("SELECT number, name, brand, family FROM colors").fetchall()

    def sort_key(row):
        brand = (row["brand"] or "").strip()
        return (
            brand_sort_order.get(brand, 0),
            family_sequence_rank(row["family"]),
            (row["name"] or "").strip().lower(),
        )

    colors = sorted(colors, key=sort_key)

    mapping = {}
    seq_by_order = {}
    for row in colors:
        brand = (row["brand"] or "").strip()
        order = brand_sort_order.get(brand, 0)
        seq_by_order[order] = seq_by_order.get(order, 0) + 1
        mapping[row["number"]] = f"{order}-{seq_by_order[order]}"

    apply_mapping(conn, mapping)
    return {"colors_renumbered": len(colors)}


def reset_empty_counters(conn):
    """Resets sqlite_sequence's counter to 0 for every AUTOINCREMENT
    table that's currently empty -- the other half of the Admin page's
    Renumber Library action, per goal_color_id_and_admin_page.md: a
    table Enrico has fully cleared out by hand (deleting every row
    himself, exactly as he already does) starts counting from 1 again
    next time something's added to it, instead of the numbering
    "keeps climbing across resets" drift the goal describes. Dynamic,
    not a hardcoded table list -- whatever SQLite itself is tracking
    in sqlite_sequence (colors is naturally absent from this now that
    its own primary key isn't an AUTOINCREMENT integer any more --
    renumber_library() above is what resets its numbering instead).
    Never touches a table that still has rows in it. Returns the list
    of table names actually reset."""
    reset = []
    for row in conn.execute("SELECT name FROM sqlite_sequence").fetchall():
        table = row["name"]
        count = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
        if count == 0:
            conn.execute("UPDATE sqlite_sequence SET seq = 0 WHERE name = ?", (table,))
            reset.append(table)
    return reset
