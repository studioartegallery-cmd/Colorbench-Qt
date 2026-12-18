# rev 1.3
"""
import_winton_oil.py

rev 1.2: Project rename, ColorAtlas -> ColorBench, per goal_rename_
coloratlas_to_colorbench.md -- the usage-comment reference to the
database file now says colorbench.db. No other trace of the old name
here.

rev 1.1: brand registration now goes through app.py's own
_register_brand() (goal_color_id_and_admin_page.md) instead of a bare
"INSERT OR IGNORE INTO brands (name)" -- that raw insert left
sort_order NULL forever, since nothing else ever revisited an
already-registered brand row to backfill it. _register_brand() is
idempotent, so a brand this script already registered on a prior run
just gets its sort_order backfilled (still "next free position" at
whatever point this runs) rather than re-registered from scratch.

A one-time script, not part of the running application: adds Winsor &
Newton Winton Oil Colour to the library under its own brand.

The first REAL Oil import -- everything in the library before this was
Acrylic. Medium is set to "Oil" explicitly on every row (never left
NULL/default), which matters here specifically: Mixer's own rule
blocking two different media from being mixed together in one recipe
depends on every color's medium being recorded accurately, not
assumed. Get this wrong and Winton colors would silently mix with
Golden/Liquitex acrylics as if they were the same physical substance.

Same shape as import_liquitex_lines.py -- see that file's own
docstring for the fuller reasoning (reuses _golden_entry_to_row() and
_insert_row(), registers the brand in Settings' own management table
up front so it's never invisible there the way the first Liquitex
import was, safe to re-run, duplicate-checked on name+brand together).

Usage (from the project folder, with colorbench.db already created by
a normal app run at least once):

    python3 import_winton_oil.py
"""

from colorbench.core import catalog, colors as core_colors, paths, schema

get_connection = schema.connect
_golden_entry_to_row = catalog.golden_entry_to_row
_insert_row = core_colors.insert_color
_register_brand = core_colors.register_brand
migrate_db, init_brands, init_mediums = schema.migrate_db, schema.init_brands, schema.init_mediums

from winton_oil_data import WINTON_OIL

BRAND = "Winsor & Newton Winton Oil"
MEDIUM = "Oil"


def main(db_path=None):
    """Import into the library at `db_path` (default: the library in the data folder)."""
    schema.use_database(db_path or paths.db_path(paths.data_root()))
    migrate_db()
    init_brands()
    init_mediums()

    conn = get_connection()

    # Oil didn't exist as a medium before this -- registered here the
    # same way Settings' own "Add" button would, so it shows up in
    # Medium management immediately, not just on the colors themselves.
    conn.execute("INSERT OR IGNORE INTO mediums (name) VALUES (?)", (MEDIUM,))
    _register_brand(conn, BRAND)

    existing = {
        (row["name"].strip().lower(), (row["brand"] or "").strip().lower())
        for row in conn.execute("SELECT name, brand FROM colors")
    }

    added = 0
    skipped = 0
    for entry in WINTON_OIL:
        key = (entry["name"].strip().lower(), BRAND.strip().lower())
        if key in existing:
            skipped += 1
            continue
        row = _golden_entry_to_row(entry, brand=BRAND)
        row["medium"] = MEDIUM
        _insert_row(conn, row)
        existing.add(key)
        added += 1

    conn.commit()
    conn.close()
    print(f"{BRAND}: {added} added, {skipped} skipped (already in library)")


if __name__ == "__main__":
    main()
