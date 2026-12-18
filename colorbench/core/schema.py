# rev 1.2
"""
colorbench/core/schema.py

Qt migration step 5. The database itself, moved out of app.py with the web app gone: every table, the column
migrations that bring an older database up to date, and the first-run setup (settings, families, brands, mediums,
presets, and the Golden Heavy Body catalog on an empty library).

`init_db(db_path, backups_dir)` is the one entry point and is safe to run on every start. It takes a safety backup
first. The helper functions open their own connections to the database named by `use_database()`.
"""

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from colorbench.core import backups as core_backups, catalog, database as core_database, paths, renumber, version
from colorbench.core.catalog import GOLDEN_BRAND
from color_guess import hex_to_family, lab_to_hex
from golden_data import GOLDEN_HEAVY_BODY
from golden_fluid_data import GOLDEN_FLUID
from golden_highflow_data import GOLDEN_HIGHFLOW
from golden_open_data import GOLDEN_OPEN
from golden_soflat_data import GOLDEN_SOFLAT
from liquitex_basics_data import LIQUITEX_BASICS_ACRYLIC, LIQUITEX_BASICS_ACRYLIC_FLUID
from liquitex_heavybody_data import LIQUITEX_HEAVY_BODY
from liquitex_ink_data import LIQUITEX_ACRYLIC_INK
from liquitex_softbody_data import LIQUITEX_SOFT_BODY
from winton_oil_data import WINTON_OIL

logger = logging.getLogger(__name__)

_db_path = None


def use_database(db_path):
    """Name the database the helpers below open."""
    global _db_path
    _db_path = Path(db_path)


def connect():
    if _db_path is None:
        raise RuntimeError("no database chosen: call use_database() or init_db() first")
    return core_database.connect(_db_path)


CATALOG_LAB_SOURCES = [
    (GOLDEN_BRAND, GOLDEN_HEAVY_BODY),
    ("Golden Fluid Acrylics", GOLDEN_FLUID),
    ("Golden OPEN", GOLDEN_OPEN),
    ("Golden SoFlat Matte", GOLDEN_SOFLAT),
    ("Golden High Flow", GOLDEN_HIGHFLOW),
    ("Liquitex Basics Acrylic", LIQUITEX_BASICS_ACRYLIC),
    ("Liquitex Basics Acrylic Fluid", LIQUITEX_BASICS_ACRYLIC_FLUID),
    ("Liquitex Heavy Body", LIQUITEX_HEAVY_BODY),
    ("Liquitex Acrylic Ink", LIQUITEX_ACRYLIC_INK),
    ("Liquitex Soft Body", LIQUITEX_SOFT_BODY),
    ("Winsor & Newton Winton Oil", WINTON_OIL),
]


# The five mixer slot percentages, used only to seed the settings row
# the very first time the database is created. After that, the row in
# the settings table is the only truth -- these numbers are never
# looked at again.
DEFAULT_SLOT_PERCENTAGES = [50, 50, 25, 25, 12.5]


DEFAULT_MIX_BRAND = ""


# Step 3 of 5 -- seed values for the two new Settings fields, used
# only the first time the settings row is created (or, for an
# existing database upgrading to this step, to fill in the two new
# columns once). After that, the row in the settings table is the
# only truth, same as the five percentages above.
# DEFAULT_BASIC_SET_MAX matches the old hardcoded BASIC_SET_MAX (25)
# exactly, so upgrading changes nothing about behavior until Enrico
# actually goes and changes it in Settings.
DEFAULT_BASIC_SET_MAX = 500
PALETTE_PER_BRAND_VERSION = 1


# "basic" (Basic set only) matches the old checkbox's own default,
# which was checked out of the box -- upgrading preserves that
# default too. The only other value is "library" (the whole,
# Medium+Brand-filtered library).
DEFAULT_PREDICTION_POOL = "basic"


# Follow-up request, after the five-step Medium/Brand redesign --
# Library's Medium and Brand choice is no longer a per-browser-session
# thing (sessionStorage, reset on reload); it's now a real, persistent
# setting, same as everything else in this table. These two are only
# the seed values for a brand new database -- Acrylic and Golden Heavy
# Body are the two the app has always shipped seeded with, so a fresh
# install starts exactly where it always visually looked like it
# started, even though nothing was actually saved before now.
DEFAULT_ACTIVE_MEDIUM = "Acrylic"


DEFAULT_ACTIVE_BRAND = GOLDEN_BRAND


# Layout redesign, step 3 -- the only theme that existed before this
# step, so it's the correct seed value for a brand new database (same
# "a fresh install starts exactly where it always visually looked
# like it started" reasoning as the two defaults just above).
DEFAULT_THEME = "default"


# Boot-time Welcome screen -- on by default, both for a brand new
# install and for an existing database upgrading into this column, so
# the modal is seen at least once without Enrico having to go find the
# checkbox first.
DEFAULT_WELCOME_AT_LAUNCH = 1


FAMILIES = [
    "whites", "yellows", "oranges", "reds", "violets",
    "blues", "greens", "browns", "greys", "blacks",
]


# Step: Medium. One-time seed for the new mediums table -- just
# "Acrylic", since that's the only medium in the library today. Kept
# as its own constant (not folded into FAMILIES' pattern) because the
# "Acrylic" name specifically is also the fallback get_mediums() uses
# when treating a NULL colors.medium as acrylic -- see that function.
MEDIUMS = ["Acrylic"]


# The full column set for the colors table, beyond the always-present
# number/name/brand/family/hex_value. Name -> SQL type. migrate_db()
# uses this to add any that a pre-existing database is missing.
EXTRA_COLUMNS = {
    "opacity": "TEXT",
    "lightfastness": "TEXT",
    "tinting_strength": "REAL",
    "undertone": "TEXT",
    "pigment_code": "TEXT",
    "item_number": "TEXT",
    "series": "INTEGER",
    "munsell": "TEXT",
    "gloss": "REAL",
    "viscosity": "TEXT",
    # Step: Basic set. 0/NULL = not in the basic set, 1 = it is. A flag
    # on the color itself rather than a second table, so the library
    # never has to be touched to know which of its own colors belong
    # to the smaller working palette.
    "is_basic": "INTEGER",
    # Requested modifications, request 2. Stamped automatically by
    # _insert_row() at the moment a color is created -- never set by
    # hand anywhere else. NULL for anything already in the library
    # before this column existed; there's no honest way to back-date
    # those, so they show as "not recorded" rather than a guess.
    "created_at": "TEXT",
    # Step 7.1 (Calibration), rewritten for the "measured is truth"
    # model. hex_value and munsell are now, once a color is verified
    # and Saved, the measured/edited value -- the same columns
    # everything else in the app already reads. electronic_hex/
    # electronic_lab_l/a/b/electronic_munsell are a one-time, frozen
    # snapshot of what hex_value/munsell were the moment a color was
    # FIRST ever verified -- taken once, in calibration_upload()/
    # calibration_set_measured(), and never touched again until
    # calibration_delete() clears it and hex_value/munsell get
    # restored from it. Re-verifying an already-verified color (a
    # fresh CSV load without deleting first) does not re-freeze --
    # the snapshot has to stay the true original, not whatever was
    # last saved.
    "electronic_hex": "TEXT",
    "electronic_lab_l": "REAL",
    "electronic_lab_a": "REAL",
    "electronic_lab_b": "REAL",
    "electronic_munsell": "TEXT",
    # measured_hex/measured_lab_*/measured_munsell -- the raw reading
    # from the most recent Upload photo / Load Color Muse values
    # action, shown next to the Measured swatch in the edit modal
    # regardless of whether it's been Saved into hex_value/munsell
    # yet. Not itself used anywhere else in the app -- hex_value is
    # what mixing, prediction and everything else reads, same as
    # always.
    "measured_hex": "TEXT",
    "measured_lab_l": "REAL",
    "measured_lab_a": "REAL",
    "measured_lab_b": "REAL",
    "measured_munsell": "TEXT",
    "calibration_photo_filename": "TEXT",
    "verified_at": "TEXT",
    # Step: Medium. NULL for every color that existed before this
    # column did -- see the rev 3.25 header note for why nothing
    # backfills it. New colors get it from the Add-color form's
    # Medium dropdown (later sub-step); for now it's just plumbing.
    "medium": "TEXT",
    # Sub-step 1 (mix-brand-context). NULL for every ordinary library
    # color -- this only ever gets filled in by mix_save() and
    # inspect_accept(), the two places a color is created from a mix.
    # It records whatever Brand the Library page had active at the
    # moment of saving (page_brand), stamped once and never touched
    # again -- purely invisible bookkeeping, not shown anywhere on a
    # card. The color's own visible "brand" field stays exactly what
    # it always was (settings["username"], one flat bucket); this is
    # the separate, quiet reference a later "include my mixed colors"
    # filter uses to know which real Brand a given mix belongs to.
    "mix_brand_context": "TEXT",
    # Projects, step 1 (schema + migration). is_custom_mix: 0/NULL for
    # every catalog color, 1 for anything user-created (Mixer, Inspect,
    # Prediction) -- permanent, never cleared, purely what the Library
    # badge reads to mark a swatch as user-made rather than a
    # manufacturer original. in_brand_library: 1 for every catalog
    # color (always a real library member) and for a custom color once
    # "Export to Brand Library" has been used on it; 0 for a custom
    # color that only exists inside a Project so far. Ordinary brand-
    # scoped pickers (Mixer/Shades/Prediction/Harmony) are meant to
    # filter on this going forward -- a plain "= 1" check replaces the
    # old is_mixed/mix_brand_context branching entirely, since a color
    # that passes this check is just a normal library color, custom
    # origin or not.
    "is_custom_mix": "INTEGER",
    # Palette Extraction, per goal_palette_extraction.md. 0/NULL for
    # everything else, 1 for a color auto-created by extracting a
    # palette from an uploaded image (a cluster with no tight ΔE00 <
    # 1.5 match in the target project's brand -- see
    # _save_extracted_palette()). Parallel to is_custom_mix and
    # mutually exclusive with it in practice (a color is created by
    # exactly one path), but tracked as its own flag rather than a
    # third is_custom_mix value, so every existing "custom": bool(
    # is_custom_mix) check stays exactly correct without also having
    # to know about this new origin. Same permanent, never-cleared
    # rule is_custom_mix already follows -- purely what the Library/
    # Palette "E" badge and the Project view's "Extracted" label read.
    "is_extracted": "INTEGER",
    "in_brand_library": "INTEGER",
    # Screens / wide-gamut swatches. The real, uncompressed CIE L*a*b*
    # a catalog color's own source data publishes -- Golden's chart,
    # Liquitex's leaflets, Winton's own figures -- captured at
    # seed/import time (catalog.golden_entry_to_row) or, for a hand-typed
    # name that matches Golden data, at add_color() time, BEFORE
    # lab_to_hex() clips it down to sRGB for hex_value. This is
    # deliberately separate from electronic_lab_*/measured_lab_*
    # above: those are calibration snapshots of what hex_value/a
    # device reading was at a point in time, not the color's original
    # published Lab. NULL for anything with no real source Lab behind
    # it at all (a custom mix, a keyword-guessed or purely hand-typed
    # hex) -- rendering falls back to hex_to_lab(hex_value) for those,
    # same "derive from what's actually there" spirit as everywhere
    # else a Lab-shaped gap gets filled in this app. Never touched by
    # calibration; hex_value itself is never touched by this feature
    # either, in either direction.
    "lab_l": "REAL",
    "lab_a": "REAL",
    "lab_b": "REAL",
    # Daniel Smith Extra Fine Watercolors. Words straight off Daniel
    # Smith's own dot-card legend -- staining is "Non-Staining" / "Low"
    # / "Medium" / "High", granulation is "Granulating" /
    # "Non-Granulating" -- captured in catalog.golden_entry_to_row() same as
    # every other daniel_smith_data.py field. NULL for every other
    # brand; nothing else publishes this.
    "staining": "TEXT",
    "granulation": "TEXT",
}


# Step 5 additions to recipes: which side of the Keep/Replace decision
# is currently authoritative, plus the photo and measurement Replace
# produced (if any). All four stay NULL until the card is reviewed at
# least once. migrate_db() adds these to an existing database the same
# safe way it already does for EXTRA_COLUMNS above.
RECIPE_EXTRA_COLUMNS = {
    "verification_state": "TEXT",
    "photo_filename": "TEXT",
    # Requested modifications, request 1. The filename the photo had
    # on Enrico's own computer before it got renamed to
    # "<number>.ext" on disk (see card_verify() / inspect_accept()) --
    # kept purely so the card and its PDF can show which original
    # shot a measured swatch came from. NULL for anything verified
    # before this column existed, and for photo_filename itself,
    # which stays the on-disk name it always was.
    "original_photo_filename": "TEXT",
    "measured_hex": "TEXT",
    "verified_at": "TEXT",
    # Requested modifications, request 3.3. 0/NULL = an ordinary mix,
    # 1 = the measurement, not any recipe math, is the color's
    # authoritative source -- so the card shows "Measured by photo"
    # instead of a Predicted block. The recipe (if there is one) is
    # still shown in full alongside it, per feedback on the first
    # version of this -- see achieved_hex and delta_e below. Originally
    # only ever set by Inspect+Accept; goal_naming_mix_card_exit.md
    # item 2 reuses it for calibration_set_physical_mix() too (a New
    # Color entry whose measured value came from "Load colorimeter
    # values"/"Upload photo" instead of a photograph caught through
    # Inspect) -- same "measured value is truth, not a computed one"
    # meaning either way, just a second creation path into it.
    "photo_only": "INTEGER",
    # The recipe's own mixbox-computed result and how close it lands
    # to the photo's measured color (CIEDE2000) -- NULL when Accept
    # was used with no Suggest result to carry along. Recomputed
    # server-side at Accept time from the same ingredients that get
    # stored, never trusted from the browser.
    "achieved_hex": "TEXT",
    "delta_e": "REAL",
    # The target hex Prediction was searching for, when there is one --
    # set by mix_save() (not inspect_accept(), which already has its
    # own reference point: the photo's own measured_hex) whenever
    # Accept is used after a Suggest result with no photo behind it.
    # This is the "found it online / in a game / wherever" case: no
    # photo exists or is expected, but the recipe was still built to
    # chase a real target, and that target -- plus how close the
    # recipe actually landed -- is worth keeping on the card, not
    # thrown away just because there was nothing to photograph.
    "target_hex": "TEXT",
    # goal_colorimeter_card_fixes.md item 2. 0/NULL for every other
    # recipe, 1 only for one created by calibration_set_physical_mix()
    # -- distinguishes "a colorimeter/photo New Color entry with its
    # physical mix recorded" from a genuine Inspect+Accept photo_only
    # card, since both share photo_only=1 (see that flag's own note
    # above) but need different swatch treatment: Inspect always has a
    # real cropped photo behind it and shows that as the main swatch;
    # this path may have no photo at all (the CSV case) or one that's
    # secondary supporting reference, not the authoritative display --
    # card_view()/export_card() both check this flag specifically to
    # render a plain CSS/PDF color box from measured_hex instead of
    # reaching for a photo file that may not exist.
    "physical_mix": "INTEGER",
}


# Matching snapshot columns on card_exports, so export_card() can tell
# whether a Keep/Replace decision changed since the last PDF, the same
# way it already tracks name/hex/ingredients.
CARD_EXPORT_EXTRA_COLUMNS = {
    "verification_state_snapshot": "TEXT",
    "measured_hex_snapshot": "TEXT",
}


# A project's own free-text notes -- considerations before, during, or
# after the project, capped at 3000 words (checked in projects_notes_save()).
# Same safe-migration path as every other optional column above, so an
# existing colorbench.db picks it up with no manual step.
PROJECT_EXTRA_COLUMNS = {
    "notes": "TEXT",
    # Extraction's source-image thumbnail, per goal_extraction_staging_
    # redesign.md item 3 -- just enough persistence for the thumbnail to
    # still be there after a page reload (a filename under PHOTOS_DIR,
    # same directory every other real photo already lives in; not the
    # later EXTRACTED_IMAGES_DIR provenance system that goal explicitly
    # scopes out). Nullable -- no extraction ever run for this project
    # yet, or its batch was fully committed and later cleared.
    "extraction_source_image": "TEXT",
}


# Save Shades to a Project, per goal_session_state_and_shades_projects.md.
# Nullable -- a shade set saved as an image/PDF only (no project chosen)
# keeps working exactly as it did before this column existed. Same
# safe-migration path as every other optional column above. No FOREIGN
# KEY here, matching shades_exports' own start_number/end_number (plain
# INTEGER, not a declared FK to colors either) -- see shades_list()'s
# LEFT JOIN for how a since-deleted reference is already handled
# gracefully by the app rather than the schema.
SHADES_EXPORT_EXTRA_COLUMNS = {
    "project_id": "INTEGER",
}


# The brand-sequence identifier's own "brand index" half, per goal_
# color_id_and_admin_page.md -- the order this brand was first
# registered in, assigned automatically (never by hand) by
# _register_brand() as "next free position." Same safe-migration path
# as every other optional column above, so an existing colorbench.db
# picks it up with no manual step; migrate_db() also backfills it in
# rowid (= insertion/registration) order for any brand row that
# predates this column.
BRAND_EXTRA_COLUMNS = {
    "sort_order": "INTEGER",
}


def _add_missing_columns(conn, table, columns):
    """Adds any column in `columns` that `table` doesn't already have.
    SQLite has no 'ADD COLUMN IF NOT EXISTS', so we read the current
    columns first and only add what's absent. Existing rows get NULL
    for the new columns, which is exactly what we want -- an untouched
    recipe simply reads as 'never reviewed'."""
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    for col, coltype in columns.items():
        if col not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {coltype}")


def migrate_db():
    """Brings an existing database up to the current column set for
    every table that has ever grown one -- colors (Step 2 onward),
    recipes and card_exports (Step 5's Keep/Replace columns)."""
    logger.info("Database schema migration check started")
    conn = connect()
    try:
        _add_missing_columns(conn, "colors", EXTRA_COLUMNS)
        _add_missing_columns(conn, "recipes", RECIPE_EXTRA_COLUMNS)
        _add_missing_columns(conn, "card_exports", CARD_EXPORT_EXTRA_COLUMNS)
        _add_missing_columns(conn, "projects", PROJECT_EXTRA_COLUMNS)
        _add_missing_columns(conn, "shades_exports", SHADES_EXPORT_EXTRA_COLUMNS)
        _add_missing_columns(conn, "brands", BRAND_EXTRA_COLUMNS)
        # Projects, step 1. Every color that existed before in_brand_
        # library did is, by definition, either a catalog color or a
        # not-yet-migrated custom mix -- either way it's already a real,
        # visible library member today, so it backfills to 1 here rather
        # than staying NULL. This what lets every future brand-scoped
        # query use a plain "in_brand_library = 1" check with no NULL
        # handling anywhere -- self-limiting, like the migration below.
        conn.execute("UPDATE colors SET in_brand_library = 1 WHERE in_brand_library IS NULL")
        _backfill_brand_sort_order(conn)
        # The two table rebuilds below DROP a table that other tables point
        # at. With foreign keys on, SQLite's implicit DELETE on DROP TABLE
        # follows ON DELETE CASCADE and silently empties project_colors (it
        # raises for the plain references instead). The pragma is ignored
        # inside a transaction, so commit first; switch it back on and verify
        # the references afterwards.
        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            _migrate_card_exports_pk(conn)
            _migrate_colors_number_format(conn)
            conn.commit()
            broken = conn.execute("PRAGMA foreign_key_check").fetchall()
        finally:
            conn.execute("PRAGMA foreign_keys = ON")
        if broken:
            logger.warning("Schema migration left %d dangling reference(s): %s",
                           len(broken), [tuple(r) for r in broken[:5]])
    finally:
        conn.close()
    _backfill_catalog_lab()
    logger.info("Database schema migration check completed")


def _migrate_card_exports_pk(conn):
    """One-time schema migration, twin to _migrate_colors_number_
    format() below: card_exports.color_number was declared INTEGER
    PRIMARY KEY -- a genuine SQLite rowid alias, not just INTEGER
    *affinity* -- which strictly rejects a non-integer value. Every
    other raw color_number reference column in this app (recipes.
    color_number, project_colors.color_number, etc) merely has
    INTEGER affinity and stores a "3-42" identifier just fine, so only
    this one table needs rebuilding. Preserves every existing row
    exactly as-is (its color_number values, still plain old integers
    at this point) -- _migrate_colors_number_format()'s own call to
    _apply_renumber_mapping() is what remaps them to real brand-
    sequence identifiers afterward, same as every other reference
    column. Runs automatically, once; a no-op after the first time."""
    info = conn.execute("PRAGMA table_info(card_exports)").fetchall()
    pk_col = next(c for c in info if c["name"] == "color_number")
    if pk_col["type"].upper() != "INTEGER":
        return  # already migrated (or a brand new database)

    col_names = [c["name"] for c in info]
    col_defs = []
    for c in info:
        if c["name"] == "color_number":
            col_defs.append("color_number TEXT PRIMARY KEY")
        else:
            notnull = " NOT NULL" if c["notnull"] else ""
            col_defs.append(f'{c["name"]} {c["type"]}{notnull}')

    conn.execute(f"CREATE TABLE card_exports_new ({', '.join(col_defs)})")
    cols_csv = ", ".join(col_names)
    conn.execute(f"INSERT INTO card_exports_new ({cols_csv}) SELECT {cols_csv} FROM card_exports")
    conn.execute("DROP TABLE card_exports")
    conn.execute("ALTER TABLE card_exports_new RENAME TO card_exports")


def _backfill_brand_sort_order(conn):
    """Assigns brands.sort_order to any row that predates the column
    (or was inserted by a bare INSERT that doesn't set it), in rowid
    order -- rowid reflects real insertion order for a TEXT PRIMARY
    KEY table like brands, which is exactly "the order each brand was
    first registered," per goal_color_id_and_admin_page.md. Safe to
    call on every startup: a no-op once every row already has a real
    sort_order."""
    for row in conn.execute(
        "SELECT name FROM brands WHERE sort_order IS NULL ORDER BY rowid"
    ).fetchall():
        next_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM brands"
        ).fetchone()[0]
        conn.execute("UPDATE brands SET sort_order = ? WHERE name = ?", (next_order, row["name"]))


def _migrate_colors_number_format(conn):
    """
    One-time schema migration: colors.number goes from a plain SQLite
    AUTOINCREMENT integer to the "brand-sequence" TEXT identifier this
    app now uses everywhere (e.g. "3-42"), per goal_color_id_and_
    admin_page.md. SQLite can't ALTER a column's declared type in
    place, so this rebuilds the whole table -- unavoidable, and the
    same category of one-time structural change as any other
    migrate_db() step, NOT the Admin page's own explicit "Renumber
    Library" action. Runs automatically, once, the first time this
    code sees an old-format database (colors.number still declared
    INTEGER); a no-op on every run after that.

    Deliberately does NOT re-sort colors by family/name the way
    Renumber Library does -- it keeps each color's existing relative
    order (grouped by its own current brand), just reformats brand +
    old position into the new identifier shape. Nothing visibly
    reorders on the next launch unless Enrico explicitly runs Renumber
    Library himself afterward.
    """
    info = conn.execute("PRAGMA table_info(colors)").fetchall()
    number_col = next(c for c in info if c["name"] == "number")
    if number_col["type"].upper() != "INTEGER":
        return  # already migrated (or a brand new database)

    col_names = [c["name"] for c in info]
    col_defs = []
    for c in info:
        if c["name"] == "number":
            col_defs.append("number TEXT PRIMARY KEY")
        else:
            notnull = " NOT NULL" if c["notnull"] else ""
            col_defs.append(f'{c["name"]} {c["type"]}{notnull}')

    conn.execute(f"CREATE TABLE colors_new ({', '.join(col_defs)})")
    cols_csv = ", ".join(col_names)
    conn.execute(f"INSERT INTO colors_new ({cols_csv}) SELECT {cols_csv} FROM colors")

    brand_sort_order = {
        r["name"]: r["sort_order"]
        for r in conn.execute("SELECT name, sort_order FROM brands")
    }
    old_rows = conn.execute(
        "SELECT number, brand FROM colors_new ORDER BY CAST(number AS INTEGER)"
    ).fetchall()

    mapping = {}
    seq_by_order = {}
    for row in old_rows:
        brand = (row["brand"] or "").strip()
        order = brand_sort_order.get(brand, 0)
        seq_by_order[order] = seq_by_order.get(order, 0) + 1
        mapping[row["number"]] = f"{order}-{seq_by_order[order]}"

    conn.execute("DROP TABLE colors")
    conn.execute("ALTER TABLE colors_new RENAME TO colors")

    renumber.apply_mapping(conn, mapping)


def _backfill_catalog_lab():
    """
    Screens / wide-gamut swatches, one-time backfill. Every catalog
    color seeded/imported before lab_l/lab_a/lab_b existed only ever
    got the sRGB-clipped hex_value stored -- the real Lab its own
    source data publishes was computed, used to derive that hex, then
    thrown away (catalog.golden_entry_to_row(), before this feature). This
    walks CATALOG_LAB_SOURCES (every brand this app has ever seeded or
    bulk-imported from) and fills lab_l/lab_a/lab_b back in for any
    existing colors row that matches a source entry's own (name,
    brand) -- the same matching key seed_colors()/import_*.py already
    use for their own duplicate checks.

    Self-limiting, like migrate_db()'s in_brand_library backfill just
    above: only rows with lab_l still NULL are touched, so this is a
    no-op on every run after the first. A color with no match in
    CATALOG_LAB_SOURCES (a hand-typed name, a custom mix, a renamed
    row) is left NULL on purpose -- rendering falls back to
    hex_to_lab(hex_value) for those, same as it does for any color
    with no real source Lab behind it. hex_value itself is never
    touched here, in either direction.
    """
    conn = connect()
    try:
        by_key = {}
        for brand, entries in CATALOG_LAB_SOURCES:
            for entry in entries:
                key = (entry["name"].strip().lower(), brand.strip().lower())
                by_key[key] = (entry["L"], entry["a"], entry["b"])

        rows = conn.execute(
            "SELECT number, name, brand FROM colors WHERE lab_l IS NULL"
        ).fetchall()
        updated = 0
        for row in rows:
            key = ((row["name"] or "").strip().lower(), (row["brand"] or "").strip().lower())
            match = by_key.get(key)
            if match is None:
                continue
            L, a, b = match
            conn.execute(
                "UPDATE colors SET lab_l = ?, lab_a = ?, lab_b = ? WHERE number = ?",
                (L, a, b, row["number"]),
            )
            updated += 1
        conn.commit()
        if updated:
            logger.info("Filled catalog Lab values for %s existing colors", updated)
    finally:
        conn.close()


def migrate_studioarte_to_project():
    """
    Projects, step 1 -- one-time migration of the old custom-brand
    hack into a real Project. Every color that still has the flat
    brand "StudioArte" (Enrico's own username, the placeholder every
    self-mixed color's brand column used to get stamped with) is a
    real, already-working color today -- this migration gives it a
    correct identity rather than hiding or discarding it:

      - its own mix_brand_context (the real pigment brand it was
        actually mixed under -- e.g. "Liquitex Soft Body") becomes
        its real brand column value, replacing the username
      - is_custom_mix is set, for the Library badge
      - in_brand_library is set to 1 -- these colors already function
        as normal, visible library colors today, so migrating them
        must not make them disappear from anywhere they currently
        show up
      - a Project is created (named "StudioArte", one per distinct
        mix_brand_context value found -- in practice there's only
        ever been the one) and every migrated color is linked to it,
        so nothing about "this was Enrico's own curated set" is lost

    Self-limiting rather than flag-guarded: once a color's brand
    column no longer reads "StudioArte", this function's own WHERE
    clause simply finds nothing left to do on the next run. A color
    with brand "StudioArte" but no recorded mix_brand_context (should
    not exist in practice -- every self-mixed color gets one at save
    time) is left untouched and logged rather than guessed at; there
    is no honest brand to assign it without one.
    """
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT number, name, mix_brand_context FROM colors WHERE brand = 'StudioArte'"
        ).fetchall()
        if not rows:
            conn.close()
            return

        by_context = {}
        orphans = []
        for r in rows:
            context = (r["mix_brand_context"] or "").strip()
            if not context:
                orphans.append(r["number"])
                continue
            by_context.setdefault(context, []).append(r["number"])

        if orphans:
            logger.warning("Left %s StudioArte colors without mix_brand_context unchanged: %s",
                           len(orphans), orphans)

        now = datetime.now().isoformat(timespec="seconds")
        for context, numbers in by_context.items():
            existing = conn.execute(
                "SELECT id FROM projects WHERE name = 'StudioArte' AND brand = ?", (context,)
            ).fetchone()
            if existing:
                project_id = existing["id"]
            else:
                cur = conn.execute(
                    "INSERT INTO projects (name, brand, created_at) VALUES (?, ?, ?)",
                    ("StudioArte", context, now),
                )
                project_id = cur.lastrowid

            for number in numbers:
                conn.execute(
                    "UPDATE colors SET brand = ?, is_custom_mix = 1, in_brand_library = 1 WHERE number = ?",
                    (context, number),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO project_colors (project_id, color_number, added_at) VALUES (?, ?, ?)",
                    (project_id, number, now),
                )

        conn.commit()
        logger.info("Migrated %s StudioArte colors across %s projects",
                    sum(len(v) for v in by_context.values()), len(by_context))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def count_colors():
    conn = connect()
    n = conn.execute("SELECT COUNT(*) AS n FROM colors").fetchone()["n"]
    conn.close()
    return n


def init_settings():
    conn = connect()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            id          INTEGER PRIMARY KEY CHECK (id = 1),
            username    TEXT,
            slot1_pct   REAL,
            slot2_pct   REAL,
            slot3_pct   REAL,
            slot4_pct   REAL,
            slot5_pct   REAL
        )
    """)
    migrate_settings_username(conn)
    # Step 3 of 5 -- two new settings. max_basic_colors replaces the
    # BASIC_SET_MAX constant everywhere it used to be hardcoded;
    # prediction_pool replaces Prediction's old in-page "Only search my
    # basic set" checkbox with a standing choice made once in Settings.
    #
    # Follow-up request -- active_medium and active_brand. Library's
    # Medium/Brand choice used to live only in sessionStorage (gone the
    # moment the app restarts); it's now saved here instead, the same
    # persistent-until-changed way everything else in this table works.
    #
    # Existing databases get all four columns added via the usual
    # _add_missing_columns helper; a brand new row (below) gets them
    # filled in from the start.
    _add_missing_columns(conn, "settings", {
        "max_basic_colors": "INTEGER",
        "prediction_pool": "TEXT",
        "active_medium": "TEXT",
        "active_brand": "TEXT",
        # Global Open Project. NULL means no project is open -- unlike
        # active_medium/active_brand, NULL is itself the correct,
        # meaningful default here (not a gap to backfill), so there's
        # no companion "UPDATE ... WHERE active_project_id IS NULL"
        # below the way the other three columns each get one.
        "active_project_id": "INTEGER",
        # Quick Compare (right-click "Compare as Color 1/2" on
        # Library/Palette). NULL means that slot is empty -- same
        # "NULL is itself the correct default" reasoning as
        # active_project_id just above, not a gap to backfill.
        "compare_slot_1": "INTEGER",
        "compare_slot_2": "INTEGER",
        # Layout redesign, step 1. Collapsed/expanded state of the new
        # base.html sidebar -- same persist-in-the-database pattern as
        # active_project_id and the compare slots above, not
        # localStorage/sessionStorage, so it survives a real app
        # restart and base.html can read it server-side before render
        # (no flash of the wrong state on load). 0/1, defaults to 0
        # (expanded) rather than NULL -- unlike active_project_id/the
        # compare slots, there's no meaningful "empty" state here.
        "sidebar_collapsed": "INTEGER",
        # Layout redesign, step 3. Which of the three themes
        # (default/light/dark) base.html renders -- same server-side,
        # read-before-render pattern as sidebar_collapsed just above,
        # not localStorage/sessionStorage, so a real app restart comes
        # back on the same theme instead of flashing the wrong one.
        "theme": "TEXT",
        # Boot-time Welcome screen. welcome_at_launch (0/1, defaults to
        # 1/on -- see DEFAULT_WELCOME_AT_LAUNCH) is the one flag both
        # the in-modal "Don't show this at launch" checkbox and
        # Settings' own checkbox write via POST /welcome/preference.
        # last_launch_at (TEXT, an isoformat timestamp) is deliberately
        # NOT backfilled below -- NULL means "no prior boot recorded
        # under this feature yet," the correct, meaningful state for
        # both a brand new database and an existing one upgrading into
        # this column, same "NULL is itself the correct default"
        # treatment as active_project_id/the compare slots above. It's
        # only ever written by library()'s own boot check, right
        # alongside computing the summary that value drives.
        "welcome_at_launch": "INTEGER",
        "last_launch_at": "TEXT",
        # Admin page live toggle, per goal_admin_toggle_persistence.md --
        # supersedes that detail of goal_shades_button_admin_toggle_
        # mixer_naming.md item 2, which originally made this a session-
        # only RUNTIME_STATE flag (reset to DEBUG_MODE on every launch,
        # same as Ignore Custom Colors). Enrico wants it remembered
        # instead, so it moved here -- same persist-in-the-database
        # pattern as sidebar_collapsed/theme, not a runtime-only flag.
        # 0/1, defaults to bool(DEBUG_MODE) rather than NULL -- see the
        # backfill below and _load_admin_enabled_default() -- so an
        # existing database upgrading into this column boots into a
        # sensible state on first launch rather than silently defaulting
        # to off. DEBUG_MODE itself is still the hard ceiling on top of
        # this value; see _load_admin_enabled_default()'s own docstring.
        "admin_enabled": "INTEGER",
        # Admin page danger modal, per goal_admin_danger_modal.md -- the
        # theatrical full-screen warning shown once per Admin page load
        # unless dismissed. "Don't show this again" checked on that
        # modal is what sets this to 1; same persist-in-the-database
        # pattern as admin_enabled just above, not localStorage. 0/1,
        # defaults to 0 (not dismissed -- modal shows) rather than NULL,
        # same "there's no meaningful empty state here" reasoning as
        # sidebar_collapsed.
        "admin_warning_dismissed": "INTEGER",
        # Ignore Custom Colors as it was last left (0/1, on until the person turns it off).
        "ignore_custom_colors": "INTEGER",
    })
    exists = conn.execute("SELECT 1 FROM settings WHERE id = 1").fetchone()
    if not exists:
        p = DEFAULT_SLOT_PERCENTAGES
        conn.execute(
            """INSERT INTO settings
               (id, username, slot1_pct, slot2_pct, slot3_pct, slot4_pct, slot5_pct,
                max_basic_colors, prediction_pool, active_medium, active_brand,
                sidebar_collapsed, theme, welcome_at_launch, admin_enabled,
                admin_warning_dismissed, ignore_custom_colors)
               VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
            (DEFAULT_MIX_BRAND, p[0], p[1], p[2], p[3], p[4],
             DEFAULT_BASIC_SET_MAX, DEFAULT_PREDICTION_POOL,
             DEFAULT_ACTIVE_MEDIUM, DEFAULT_ACTIVE_BRAND, 0, DEFAULT_THEME,
             DEFAULT_WELCOME_AT_LAUNCH, int(bool(version.DEBUG_MODE)), 0),
        )
    else:
        # An existing row from before these steps has NULL in the new
        # columns -- filled in once here rather than making every
        # reader (get_settings, basic_set(), basic_set_add(),
        # testing(), library()) carry its own "or the default" fallback.
        conn.execute(
            "UPDATE settings SET max_basic_colors = ? WHERE id = 1 AND max_basic_colors IS NULL",
            (DEFAULT_BASIC_SET_MAX,),
        )
        conn.execute(
            "UPDATE settings SET prediction_pool = ? WHERE id = 1 AND prediction_pool IS NULL",
            (DEFAULT_PREDICTION_POOL,),
        )
        conn.execute(
            "UPDATE settings SET active_medium = ? WHERE id = 1 AND active_medium IS NULL",
            (DEFAULT_ACTIVE_MEDIUM,),
        )
        conn.execute(
            "UPDATE settings SET active_brand = ? WHERE id = 1 AND active_brand IS NULL",
            (DEFAULT_ACTIVE_BRAND,),
        )
        conn.execute(
            "UPDATE settings SET sidebar_collapsed = 0 WHERE id = 1 AND sidebar_collapsed IS NULL",
        )
        conn.execute(
            "UPDATE settings SET theme = ? WHERE id = 1 AND theme IS NULL",
            (DEFAULT_THEME,),
        )
        conn.execute(
            "UPDATE settings SET welcome_at_launch = ? WHERE id = 1 AND welcome_at_launch IS NULL",
            (DEFAULT_WELCOME_AT_LAUNCH,),
        )
        conn.execute(
            "UPDATE settings SET admin_enabled = ? WHERE id = 1 AND admin_enabled IS NULL",
            (int(bool(version.DEBUG_MODE)),),
        )
        conn.execute(
            "UPDATE settings SET admin_warning_dismissed = 0 WHERE id = 1 AND admin_warning_dismissed IS NULL",
        )
        conn.execute(
            "UPDATE settings SET ignore_custom_colors = 1 WHERE id = 1 AND ignore_custom_colors IS NULL",
        )
        # last_launch_at deliberately has no backfill here -- see the
        # column comment above.
    # 5.8: the Palette limit is now counted for each brand, and starts at 500. Done once (SQLite's user_version
    # records it), so a later choice in Settings stays.
    if conn.execute("PRAGMA user_version").fetchone()[0] < PALETTE_PER_BRAND_VERSION:
        conn.execute("UPDATE settings SET max_basic_colors = ? WHERE id = 1", (DEFAULT_BASIC_SET_MAX,))
        conn.execute(f"PRAGMA user_version = {PALETTE_PER_BRAND_VERSION}")
    conn.commit()
    conn.close()


def migrate_settings_username(conn):
    """An existing database still has default_brand -- SQLite has
    supported RENAME COLUMN since 3.25 (2018), so this is a real rename,
    not an add-a-new-column-and-abandon-the-old-one migration. Whatever
    Enrico already typed there survives under its new name untouched."""
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(settings)")}
    if "default_brand" in cols and "username" not in cols:
        conn.execute("ALTER TABLE settings RENAME COLUMN default_brand TO username")


def init_families():
    """Creates the families table if it's missing and, only the very
    first time (table empty, never seeded before), fills it with the
    ten names FAMILIES already listed in code. After that first run,
    this table -- not the Python constant -- is the real list; Settings
    manages it from here on. FAMILIES stays in code purely as that
    one-time seed and as hex_to_family()'s hardcoded vocabulary, which
    doesn't change just because the manageable list does."""
    conn = connect()
    conn.execute("CREATE TABLE IF NOT EXISTS families (name TEXT PRIMARY KEY)")
    empty = conn.execute("SELECT 1 FROM families LIMIT 1").fetchone() is None
    if empty:
        conn.executemany(
            "INSERT OR IGNORE INTO families (name) VALUES (?)",
            [(f,) for f in FAMILIES],
        )
    conn.commit()
    conn.close()


def init_brands():
    """Creates the brands table if it's missing and, only the very
    first time, seeds it with GOLDEN_BRAND -- the one brand every
    existing color already carries. Same one-time-seed shape as
    init_families(), except names are stored exactly as typed (proper
    capitalization kept) rather than lowercased, since a brand name
    like "Winsor & Newton" is meant to display as-is everywhere it's
    used, not just in a dropdown."""
    conn = connect()
    conn.execute("CREATE TABLE IF NOT EXISTS brands (name TEXT PRIMARY KEY, sort_order INTEGER)")
    empty = conn.execute("SELECT 1 FROM brands LIMIT 1").fetchone() is None
    if empty:
        conn.execute("INSERT OR IGNORE INTO brands (name, sort_order) VALUES (?, 1)", (GOLDEN_BRAND,))
    conn.commit()
    conn.close()


def init_mediums():
    """Creates the mediums table if it's missing and, only the very
    first time, seeds it with MEDIUMS (just "Acrylic" today). Same
    one-time-seed shape as init_families() / init_brands()."""
    conn = connect()
    conn.execute("CREATE TABLE IF NOT EXISTS mediums (name TEXT PRIMARY KEY)")
    empty = conn.execute("SELECT 1 FROM mediums LIMIT 1").fetchone() is None
    if empty:
        conn.executemany(
            "INSERT OR IGNORE INTO mediums (name) VALUES (?)",
            [(m,) for m in MEDIUMS],
        )
    # Every medium a color actually carries must be in the table, or it never
    # shows in the Add form and Settings (the Daniel Smith import used to
    # leave "Watercolor" out; an existing library self-heals here).
    has_colors = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='colors'").fetchone()
    if has_colors and any(r[1] == "medium" for r in conn.execute("PRAGMA table_info(colors)")):
        conn.execute(
            "INSERT OR IGNORE INTO mediums (name) "
            "SELECT DISTINCT TRIM(medium) FROM colors WHERE medium IS NOT NULL AND TRIM(medium) <> ''")
    conn.commit()
    conn.close()


def init_presets():
    """Seeds five blank, named presets ("Container 1".."Container 5")
    the very first time the table is created -- request 1.1 asked for
    presets for five containers, and this is the honest way to deliver
    that without inventing five colors Enrico never asked for: blank
    containers he names and fills in himself, from Settings, whenever
    he's ready. Never runs again once the table holds anything at all,
    the same one-time-seed pattern as init_families()."""
    conn = connect()
    empty = conn.execute("SELECT 1 FROM presets LIMIT 1").fetchone() is None
    if empty:
        conn.executemany(
            "INSERT INTO presets (name) VALUES (?)",
            [(f"Container {i}",) for i in range(1, 6)],
        )
        conn.commit()
    conn.close()


def init_db(db_path, backups_dir):
    """
    Creates the colors table if it does not already exist, makes sure it
    has every column we expect, then seeds the Golden colors if the
    library is currently empty. Safe to call on every start. The data
    folders are created next to the database.
    """
    use_database(db_path)
    logger.info("Database initialization started: %s", db_path)
    # Protect the last known database state before any startup schema
    # migration or backfill can modify it. Retention keeps this bounded.
    core_backups.create_backup(db_path, backups_dir, "startup", core_backups.DEFAULT_RETENTION,
                               core_backups.DEFAULT_PROTECTED_RETENTION)
    conn = connect()
    # number is a real, application-computed "brand-sequence" identifier
    # (e.g. "3-42") now, not a SQLite AUTOINCREMENT integer -- see
    # _insert_row()/_next_color_number()/_renumber_library(), per
    # goal_color_id_and_admin_page.md. Only relevant for a brand new
    # database: an existing one is brought up to this shape by
    # _migrate_colors_number_format() below instead, since SQLite can't
    # ALTER a column's declared type in place.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS colors (
            number      TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            brand       TEXT,
            family      TEXT,
            hex_value   TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS recipes (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            color_number         INTEGER NOT NULL,
            created_at           TEXT,
            ingredients_json     TEXT NOT NULL,
            verification_state  TEXT,
            photo_filename       TEXT,
            measured_hex         TEXT,
            verified_at          TEXT,
            FOREIGN KEY (color_number) REFERENCES colors (number)
        )
    """)
    # color_number TEXT PRIMARY KEY, not INTEGER -- unlike every other
    # raw color_number reference column in this app (recipes.
    # color_number, project_colors.color_number, etc, which merely
    # have INTEGER *affinity* and store a "3-42" identifier just
    # fine), a single column declared "INTEGER PRIMARY KEY" is a real
    # SQLite rowid alias that strictly rejects a non-integer value.
    # See _migrate_card_exports_pk() for how an existing database
    # already on the old INTEGER form gets rebuilt.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS card_exports (
            color_number                  TEXT PRIMARY KEY,
            revision                      INTEGER NOT NULL,
            name_snapshot                 TEXT,
            hex_snapshot                  TEXT,
            ingredients_snapshot          TEXT,
            verification_state_snapshot   TEXT,
            measured_hex_snapshot         TEXT,
            filename                      TEXT,
            exported_at                   TEXT,
            FOREIGN KEY (color_number) REFERENCES colors (number)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS presets (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            slot1_num   INTEGER, slot1_pct REAL,
            slot2_num   INTEGER, slot2_pct REAL,
            slot3_num   INTEGER, slot3_pct REAL,
            slot4_num   INTEGER, slot4_pct REAL,
            slot5_num   INTEGER, slot5_pct REAL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shades_exports (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            start_number  INTEGER NOT NULL,
            start_name    TEXT NOT NULL,
            end_number    INTEGER NOT NULL,
            end_name      TEXT NOT NULL,
            steps_count   INTEGER NOT NULL,
            png_filename  TEXT,
            pdf_filename  TEXT,
            created_at    TEXT,
            UNIQUE(start_number, end_number)
        )
    """)
    # Projects, step 1 (schema + migration). A project belongs to
    # exactly one brand, fixed at creation -- see project_colors below
    # for how a color joins one (or several). No ON DELETE behavior
    # tied to a project's own deletion yet (Enrico's asked for
    # deletable projects; that's the Projects page itself, a later
    # step) -- this table just needs to exist first.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            brand       TEXT NOT NULL,
            created_at  TEXT
        )
    """)
    # The join table that lets one color belong to more than one
    # project. ON DELETE CASCADE here (not the manual delete-then-
    # delete-then-delete pattern delete_color() otherwise uses for
    # recipes/card_exports) so that deleting a color from the Library
    # can never be blocked by a stray project membership -- with
    # PRAGMA foreign_keys ON (connect() sets this on every
    # connection), an unprotected reference would otherwise turn an
    # ordinary color deletion into a foreign-key error the moment a
    # color happens to sit inside a project.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS project_colors (
            project_id    INTEGER NOT NULL REFERENCES projects (id),
            color_number  INTEGER NOT NULL REFERENCES colors (number) ON DELETE CASCADE,
            added_at      TEXT,
            PRIMARY KEY (project_id, color_number)
        )
    """)
    # Staged extraction results, per goal_extraction_staging_redesign.md.
    # One row per swatch of a project's current (unreviewed or partially-
    # reviewed) extraction batch -- see save_extracted_palette_batch()'s
    # own replace-vs-keep rule for what "current batch" means. A brand
    # new table, so every column it needs is declared here directly
    # rather than through _add_missing_columns() (that machinery is for
    # adding a column to a table that already has rows to migrate;
    # nothing pre-dates this table). No ON DELETE CASCADE on project_id,
    # matching project_colors' own project_id column above -- project
    # deletion doesn't cascade to anything yet. library_color_number has
    # a plain FOREIGN KEY with no ON DELETE CASCADE, matching recipes.
    # color_number's own documented convention (rev 3.95's note above),
    # since a committed swatch row is a historical record of what got
    # created, not something that should vanish if that color is later
    # deleted from the library by hand.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS extraction_swatches (
            id                     INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id             INTEGER NOT NULL REFERENCES projects (id),
            swatch_number          INTEGER NOT NULL,
            lab_l                  REAL,
            lab_a                  REAL,
            lab_b                  REAL,
            hex_value              TEXT,
            family                 TEXT,
            coverage_pct           REAL,
            nearest_json           TEXT,
            recipe_json            TEXT,
            added_to_library       INTEGER NOT NULL DEFAULT 0,
            library_color_number   INTEGER REFERENCES colors (number),
            created_at             TEXT
        )
    """)
    # Screens -- the user's monitor profiles, for wide-gamut swatch
    # rendering (see color_guess.py's lab_to_wide_gamut_css and
    # get_active_screen() below). gamut_mode is one of "srgb",
    # "display-p3", "a98-rgb" -- validated at the route level
    # (screens_add/screens_update), not by a SQL CHECK, same as every
    # other constrained-choice TEXT column in this app (prediction_pool,
    # theme, verification_state, ...). is_active is 0/NULL for every
    # row except at most one -- enforced in screens_set_active() by
    # clearing every other row in the same transaction, not just left
    # to the UI's radio buttons to get right.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS screens (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            model       TEXT,
            gamut_mode  TEXT NOT NULL DEFAULT 'srgb',
            is_active   INTEGER
        )
    """)
    # Activity log, per goal-activity-log-and-welcome-rework.md. One
    # real row per user action (color added, mix saved, card created,
    # shade exported, project created, color added to a project),
    # written by _log_activity() at the exact moment each already
    # happens elsewhere in this file -- replaces the Welcome screen's
    # old approach of diffing created_at columns across five separate
    # tables against Settings.last_launch_at at read time. Purely
    # additive: no existing table's structure or data changes.
    # event_type is one of the six strings _log_activity()'s own
    # docstring lists -- not a SQL CHECK, same "validated by the
    # handful of call sites that ever write it, not the schema" choice
    # every other constrained-choice TEXT column in this app already
    # makes (prediction_pool, theme, gamut_mode, ...).
    conn.execute("""
        CREATE TABLE IF NOT EXISTS activity_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type  TEXT NOT NULL,
            label       TEXT NOT NULL,
            created_at  TEXT NOT NULL
        )
    """)
    # brands, created here (not only in init_brands() below) so it
    # already exists by the time migrate_db() runs its own
    # _add_missing_columns(conn, "brands", BRAND_EXTRA_COLUMNS) --
    # otherwise a genuinely brand new database (no colorbench.db file
    # yet at all) would hit "no such table: brands" the first time
    # ever run, since every other table migrate_db() touches is
    # created inline above, but brands historically wasn't (init_
    # brands() below only ever seeds GOLDEN_BRAND into it once it's
    # sure the table exists -- that seeding logic is unaffected).
    conn.execute("CREATE TABLE IF NOT EXISTS brands (name TEXT PRIMARY KEY, sort_order INTEGER)")
    conn.commit()
    conn.close()
    migrate_db()
    migrate_studioarte_to_project()
    init_settings()
    init_families()
    init_brands()
    init_mediums()
    init_presets()
    paths.ensure_folders(Path(db_path).parent)

    # First-run seed: only when the library is completely empty, so we
    # never fight with a library the user has already started building.
    if count_colors() == 0:
        catalog.seed_colors(connect)
    logger.info("Database initialization completed")

