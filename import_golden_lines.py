# rev 1.6
"""
import_golden_lines.py

rev 1.4: Project rename, ColorAtlas -> ColorBench, per goal_rename_
coloratlas_to_colorbench.md -- the usage-comment reference to the
database file now says colorbench.db. No other trace of the old name
here.

rev 1.3: brand registration now goes through app.py's own
_register_brand() (goal_color_id_and_admin_page.md) instead of a bare
"INSERT OR IGNORE INTO brands (name)" -- that raw insert left
sort_order NULL forever, since nothing else ever revisited an
already-registered brand row to backfill it. _register_brand() is
idempotent, so a brand this script already registered on a prior run
just gets its sort_order backfilled (still "next free position" at
whatever point this runs) rather than re-registered from scratch.

A one-time script, not part of the running application: adds Golden
Fluid Acrylics, Golden OPEN, Golden SoFlat Matte, and Golden High Flow
to the library in a single pass, each under its own brand.

rev 1.2 fix -- discovered while tracking down the identical bug in
import_liquitex_lines.py: none of these four brands ever got
registered in Settings' own Brand management table. Cause: brands (and
mediums) are their own real management table, not just "whatever's in
colors.brand" -- Settings' own Add button inserts a row there; the
ordinary /add form does too, the moment a color under a name not
already in that table gets saved. This script went straight to
colors, bypassing that step entirely, so all four brand names were
real and correct on every color but invisible in Settings, with no way
to delete-once-empty since Settings didn't know they existed. Fixed by
registering each brand up front, unconditionally, before that line's
colors are even looked at -- so re-running this exact file (no new
data needed) self-heals an already-imported database, not just a
fresh one.

rev 1.1: added Golden High Flow. Golden doesn't publish a CSV export
for this line the way the other three have -- golden_highflow_data.py
was transcribed from the live Studio Assistant chart page instead
(pasted in by Enrico), same field set, same exclusion rules.

Deliberately reuses app.py's own _golden_entry_to_row() and
_insert_row() -- the exact same functions seed_colors() already uses
for Golden Heavy Body -- so a bulk-imported color is stored byte-for-
byte the same way a hand-typed one would be: same family rule
(catalog_family), same hex conversion (lab_to_hex), same column
mapping. Nothing new is invented here; this only supplies three new
data sources and three new brand names to logic that already exists.

Medium is set to "Acrylic" explicitly on every row (not left NULL to
fall back on effective_medium(), the way the pre-Medium-system Heavy
Body seed still does) -- these colors are being added after the
Medium feature exists, so there's no reason not to record it directly.

Safe to re-run: duplicate checking is on (name, brand) together,
exactly like seed_colors(), so running this twice adds nothing the
second time.

Usage (from the project folder, with colorbench.db already created by
a normal app run at least once):

    python3 import_golden_lines.py
"""

from colorbench.core import catalog, colors as core_colors, paths, schema

get_connection = schema.connect
_golden_entry_to_row = catalog.golden_entry_to_row
_insert_row = core_colors.insert_color
_register_brand = core_colors.register_brand
migrate_db, init_brands, init_mediums = schema.migrate_db, schema.init_brands, schema.init_mediums

from golden_fluid_data import GOLDEN_FLUID
from golden_open_data import GOLDEN_OPEN
from golden_soflat_data import GOLDEN_SOFLAT
from golden_highflow_data import GOLDEN_HIGHFLOW

LINES = [
    ("Golden Fluid Acrylics", GOLDEN_FLUID),
    ("Golden OPEN", GOLDEN_OPEN),
    ("Golden SoFlat Matte", GOLDEN_SOFLAT),
    ("Golden High Flow", GOLDEN_HIGHFLOW),
]


def import_line(conn, brand, entries, existing):
    # Registered unconditionally, before the add/skip loop below --
    # this must happen even on a re-run where every color in this line
    # is about to be skipped as a duplicate, since the whole point is
    # for the brand to end up in Settings whether or not any color
    # insert actually happens this time.
    _register_brand(conn, brand)

    added = 0
    skipped = 0
    for entry in entries:
        key = (entry["name"].strip().lower(), brand.strip().lower())
        if key in existing:
            skipped += 1
            continue
        row = _golden_entry_to_row(entry, brand=brand)
        row["medium"] = "Acrylic"
        _insert_row(conn, row)
        existing.add(key)
        added += 1
    return added, skipped


def main(db_path=None):
    """Import into the library at `db_path` (default: the library in the data folder)."""
    schema.use_database(db_path or paths.db_path(paths.data_root()))
    # Make sure the database already has every column this needs
    # (medium, opacity, pigment_code, and so on) before inserting --
    # harmless and near-instant if a normal app run already did this.
    migrate_db()
    # Same idea for the brands/mediums tables themselves -- harmless
    # to call again if they already exist; guarantees "Acrylic" and
    # the brands table itself are there even on an older database.
    init_brands()
    init_mediums()

    conn = get_connection()
    existing = {
        (row["name"].strip().lower(), (row["brand"] or "").strip().lower())
        for row in conn.execute("SELECT name, brand FROM colors")
    }

    total_added = 0
    for brand, entries in LINES:
        added, skipped = import_line(conn, brand, entries, existing)
        total_added += added
        print(f"{brand}: {added} added, {skipped} skipped (already in library)")

    conn.commit()
    conn.close()
    print(f"Done -- {total_added} colors added in total.")


if __name__ == "__main__":
    main()
