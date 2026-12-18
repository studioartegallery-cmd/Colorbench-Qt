# rev 1.1
"""
colorbench/core/catalog.py

Qt migration step 5. Catalog data into library rows: one catalog entry (Golden, Liquitex, Winton, Daniel Smith ...) becomes a
full color row, and the first-run seed of Golden Heavy Body. Used by the schema setup and by the brand import scripts.
"""

from colorbench.core import colors as core_colors
from colorbench.core.catalog_family import catalog_family
from color_guess import lab_to_hex
from golden_data import GOLDEN_HEAVY_BODY

GOLDEN_BRAND = "Golden Heavy Body"


def golden_entry_to_row(entry, brand=GOLDEN_BRAND):
    """
    Maps one golden_data.py dict into a full library row (a dict of
    column -> value). Used by both the seed and the add-by-name path so
    that a seeded color and a hand-typed one are stored identically.
    """
    hex_value = lab_to_hex(entry["L"], entry["a"], entry["b"]).upper()
    row = {
        "name": entry["name"],
        "brand": brand,
        "family": catalog_family(entry["name"], entry.get("pigment_code"), hex_value),
        "hex_value": hex_value,
        "opacity": entry.get("opacity"),
        "lightfastness": entry.get("lightfastness"),
        "tinting_strength": entry.get("tint_strength"),
        "undertone": None,
        "pigment_code": entry.get("pigment_code"),
        "item_number": entry.get("item_number"),
        "series": entry.get("series"),
        "munsell": core_colors.format_munsell(entry.get("munsell")),
        "gloss": entry.get("gloss"),
        "viscosity": core_colors.format_viscosity(entry.get("viscosity_cps")),
        # Daniel Smith watercolors (EXTRA_COLUMNS staining/granulation
        # above) -- .get() same as every other optional field here, so
        # every other brand's entries simply leave these NULL.
        "staining": entry.get("staining"),
        "granulation": entry.get("granulation"),
        # Screens / wide-gamut swatches (EXTRA_COLUMNS lab_l/lab_a/
        # lab_b above). Captured here, straight from the source dict,
        # before hex_value's own lab_to_hex() above clips it -- this
        # is the one chokepoint every catalog import (seed_colors,
        # import_golden_lines.py, import_liquitex_lines.py,
        # import_winton_oil.py) already shares, so nothing about those
        # scripts needs to change.
        "lab_l": entry["L"],
        "lab_a": entry["a"],
        "lab_b": entry["b"],
    }
    return row


def seed_colors(connect):
    """
    Adds every color in GOLDEN_HEAVY_BODY to the library, skipping any
    whose (name, brand) pair is already present. Returns how many were
    actually added. Never deletes anything.

    The duplicate check is on name AND brand together, compared trimmed
    and case-insensitively, so the same color name from two different
    brands can coexist; only a genuine same-name-same-brand duplicate is
    skipped.
    """
    conn = connect()

    existing = {
        (row["name"].strip().lower(), (row["brand"] or "").strip().lower())
        for row in conn.execute("SELECT name, brand FROM colors")
    }

    added = 0
    for entry in GOLDEN_HEAVY_BODY:
        key = (entry["name"].strip().lower(), GOLDEN_BRAND.strip().lower())
        if key in existing:
            continue
        core_colors.insert_color(conn, golden_entry_to_row(entry))
        existing.add(key)  # guard against dupes within the seed set itself
        added += 1

    conn.commit()
    conn.close()
    return added

