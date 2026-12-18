# rev 1.2
"""
import_daniel_smith_lines.py

A one-time script, not part of the running application: adds Daniel
Smith Extra Fine Watercolors (the 24-color dot card, 520650113) to the
library under its own brand.

The first REAL Watercolor import -- Watercolor already existed as a
medium (registered ahead of this by an earlier change), so unlike
import_winton_oil.py's own INSERT OR IGNORE for "Oil", there's no new
medium row to add here. Medium is still set to "Watercolor" explicitly
on every row (never left NULL/default) for the same reason Winton set
"Oil" explicitly: Mixer's own rule blocking two different media from
mixing in one recipe depends on every color's medium being recorded
accurately, not assumed.

Same shape as import_liquitex_lines.py / import_winton_oil.py -- see
those files' own docstrings for the fuller reasoning (reuses
_golden_entry_to_row() and _insert_row(), registers the brand in
Settings' own management table up front via _register_brand() so it's
never invisible there, safe to re-run, duplicate-checked on
name+brand together).

Usage (from the project folder, with colorbench.db already created by
a normal app run at least once):

    python3 import_daniel_smith_lines.py
"""

from colorbench.core import catalog, colors as core_colors, paths, schema

get_connection = schema.connect
_golden_entry_to_row = catalog.golden_entry_to_row
_insert_row = core_colors.insert_color
_register_brand = core_colors.register_brand
migrate_db, init_brands, init_mediums = schema.migrate_db, schema.init_brands, schema.init_mediums

from daniel_smith_data import DANIEL_SMITH_WATERCOLORS

BRAND = "Daniel Smith"
MEDIUM = "Watercolor"


def main(db_path=None):
    """Import into the library at `db_path` (default: the library in the data folder)."""
    schema.use_database(db_path or paths.db_path(paths.data_root()))
    migrate_db()
    init_brands()
    init_mediums()

    conn = get_connection()

    _register_brand(conn, BRAND)
    # The medium has to be in the mediums table too, or it is missing from the
    # Add form and Settings even though its colors exist.
    conn.execute("INSERT OR IGNORE INTO mediums (name) VALUES (?)", (MEDIUM,))

    existing = {
        (row["name"].strip().lower(), (row["brand"] or "").strip().lower())
        for row in conn.execute("SELECT name, brand FROM colors")
    }

    added = 0
    skipped = 0
    for entry in DANIEL_SMITH_WATERCOLORS:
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
