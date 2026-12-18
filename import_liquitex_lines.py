# rev 1.5
"""
import_liquitex_lines.py

rev 1.3: Project rename, ColorAtlas -> ColorBench, per goal_rename_
coloratlas_to_colorbench.md -- the usage-comment reference to the
database file now says colorbench.db. No other trace of the old name
here.

rev 1.2: brand registration now goes through app.py's own
_register_brand() (goal_color_id_and_admin_page.md) instead of a bare
"INSERT OR IGNORE INTO brands (name)" -- that raw insert left
sort_order NULL forever, since nothing else ever revisited an
already-registered brand row to backfill it. _register_brand() is
idempotent, so a brand this script already registered on a prior run
just gets its sort_order backfilled (still "next free position" at
whatever point this runs) rather than re-registered from scratch.

A one-time script, not part of the running application: adds all five
Liquitex product lines pulled from Liquitex's own leaflets to the
library in a single pass, each under its own brand.

Deliberately reuses app.py's own _golden_entry_to_row() and
_insert_row() -- the exact same functions seed_colors() uses for
Golden Heavy Body and import_golden_lines.py uses for the other three
Golden lines -- so a bulk-imported Liquitex color is stored byte-for-
byte the same way a hand-typed one would be: same family rule
(catalog_family), same hex conversion (lab_to_hex), same column
mapping. Nothing new is invented here; this only supplies five new
data sources and five new brand names to logic that already exists.
"_golden_entry_to_row" is a slightly stale name at this point -- it
was written for Golden data first, but it never actually assumes
anything Golden-specific; it just maps whatever dict shape
golden_fluid_data.py established onto a library row.

Medium is set to "Acrylic" explicitly on every row, same as
import_golden_lines.py does for its four lines -- every one of these
five Liquitex lines is a water-based acrylic product (including
Acrylic Ink; it's still acrylic medium, just the thinnest viscosity
Liquitex makes), so there's no ambiguity to leave for
effective_medium()'s NULL-as-Acrylic fallback to resolve later.

Safe to re-run: duplicate checking is on (name, brand) together,
exactly like seed_colors() and import_golden_lines.py, so running this
twice adds nothing the second time. Note that duplicate checking is
per BRAND, not per name alone -- "Cadmium Yellow Light Hue" exists
under both Liquitex Basics Acrylic and Liquitex Heavy Body (and
others) on purpose; these are meaningfully different products (a
Basics-quality version and a Professional-quality version of a
similarly-named color), not the same color double-counted.

rev 1.1 fix -- Enrico noticed none of the five Liquitex brands showed
up in Settings' Brand management after running this the first time.
Cause: brands (and mediums) are their own real management table, not
just "whatever's in colors.brand" -- Settings' own Add button inserts
a row there; the ordinary /add form does too, the moment a color under
a name not already in that table gets saved. This script went straight
to colors, bypassing that step entirely, so the five brand names were
real and correct on every color but invisible in Settings, with no way
to delete-once-empty since Settings didn't know they existed. Fixed by
registering each brand up front, unconditionally, before that line's
colors are even looked at -- so re-running this exact file (no new
data needed) self-heals an already-imported database, not just a
fresh one. Same latent gap existed in import_golden_lines.py the whole
time for its four lines; fixed there too, same shape.

Usage (from the project folder, with colorbench.db already created by
a normal app run at least once):

    python3 import_liquitex_lines.py
"""

from colorbench.core import catalog, colors as core_colors, paths, schema

get_connection = schema.connect
_golden_entry_to_row = catalog.golden_entry_to_row
_insert_row = core_colors.insert_color
_register_brand = core_colors.register_brand
migrate_db, init_brands, init_mediums = schema.migrate_db, schema.init_brands, schema.init_mediums

from liquitex_basics_data import LIQUITEX_BASICS_ACRYLIC, LIQUITEX_BASICS_ACRYLIC_FLUID
from liquitex_heavybody_data import LIQUITEX_HEAVY_BODY
from liquitex_ink_data import LIQUITEX_ACRYLIC_INK
from liquitex_softbody_data import LIQUITEX_SOFT_BODY

LINES = [
    ("Liquitex Basics Acrylic", LIQUITEX_BASICS_ACRYLIC),
    ("Liquitex Basics Acrylic Fluid", LIQUITEX_BASICS_ACRYLIC_FLUID),
    ("Liquitex Heavy Body", LIQUITEX_HEAVY_BODY),
    ("Liquitex Acrylic Ink", LIQUITEX_ACRYLIC_INK),
    ("Liquitex Soft Body", LIQUITEX_SOFT_BODY),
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
    # Same idea for the brands/mediums tables themselves -- init_brands()
    # is also what creates the table the very first time, same as a
    # normal app startup would; harmless to call again if it already
    # exists. init_mediums() is called too, purely for symmetry and to
    # guarantee "Acrylic" is registered even on a database old enough
    # to predate the Medium feature -- every one of these five lines
    # is Acrylic medium, so nothing here should ever need a NEW medium
    # registered, but there's no reason not to be sure.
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
