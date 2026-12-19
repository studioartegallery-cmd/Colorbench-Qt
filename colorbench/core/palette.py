# rev 1.2
"""
colorbench/core/palette.py

Qt migration step 4c. The Palette ("basic set"): the working set of colors, a
flag (colors.is_basic) on library colors, capped for each brand and medium by
the Settings value max_basic_colors. Rules as in the web Palette:

  * shown in three columns by origin: Regular (manufacturer), Custom (your
    mixes) and Extracted (from an image); Extracted wins if both flags are set;
  * only the working context's Medium and Brand are shown, and the cap counts
    those colors only;
  * adding by hand is manufacturer colors only (custom and extracted colors
    join automatically when they are created), from the working Medium and
    Brand, not already in the set; a color already in the set can always be
    "added" again (nothing grows); a full brand refuses;
  * removing only un-flags: the color stays in the library untouched.
"""

from colorbench.core.library import NUMBER_SORT_SQL, effective_medium, number_key
from colorbench.core import colors as core_colors

ADDED, ALREADY, FULL, MISSING = "added", "already", "full", "missing"
ORIGINS = ("Regular", "Custom", "Extracted")


def origin_of(color):
    if color.get("is_extracted"):
        return "Extracted"
    if color.get("is_custom_mix"):
        return "Custom"
    return "Regular"


def load_palette(conn):
    """Every color flagged is_basic (all media and brands), in number order."""
    rows = conn.execute(f"""
        SELECT colors.*,
               (SELECT COUNT(*) FROM recipes WHERE recipes.color_number = colors.number) AS recipe_count
        FROM colors WHERE is_basic = 1 ORDER BY {NUMBER_SORT_SQL}
    """).fetchall()
    out = []
    for r in rows:
        c = {k: r[k] for k in r.keys()}
        c["medium_effective"] = effective_medium(c.get("medium"))
        out.append(c)
    return out


def read_max(conn):
    row = conn.execute("SELECT max_basic_colors FROM settings WHERE id = 1").fetchone()
    return row["max_basic_colors"] if row and row["max_basic_colors"] is not None else 0


def in_context(colors, medium, brand):
    return [c for c in colors
            if c["medium_effective"] == medium and (c.get("brand") or "") == brand]


def split_by_origin(colors):
    columns = {o: [] for o in ORIGINS}
    for c in colors:
        columns[origin_of(c)].append(c)
    return columns


def capacity(visible_count, maximum):
    maximum = max(0, int(maximum))
    remaining = max(0, maximum - visible_count)
    return {
        "visible": visible_count, "maximum": maximum, "remaining": remaining,
        "at_limit": visible_count >= maximum,
        "percent": 100 if maximum == 0 else min(100, round(visible_count / maximum * 100)),
    }


def addable(conn, medium, brand, text=""):
    """Manufacturer colors the person may add by hand: library members of this
    Medium and Brand, not custom or extracted, not already in the Palette.
    Ordered by family then name, as the web picker groups them."""
    rows = conn.execute("""
        SELECT number, name, brand, family, hex_value, medium, pigment_code
        FROM colors
        WHERE in_brand_library = 1 AND COALESCE(is_custom_mix, 0) = 0 AND COALESCE(is_extracted, 0) = 0
          AND COALESCE(is_basic, 0) = 0
    """).fetchall()
    needle = (text or "").strip().lower()
    out = []
    for r in rows:
        c = {k: r[k] for k in r.keys()}
        if effective_medium(c["medium"]).lower() != medium.lower():
            continue
        if (c["brand"] or "").lower() != brand.lower():
            continue
        if needle and needle not in c["name"].lower() and needle not in (c["brand"] or "").lower() \
                and needle not in str(c["number"]).lower():
            continue
        out.append(c)
    out.sort(key=lambda c: ((c["family"] or "zzz").lower(), c["name"].lower(), number_key(c["number"])))
    return out


def add_to_palette(conn, number):
    """Flag a color as in the Palette. Returns ADDED, ALREADY, FULL or MISSING.
    A color already in the set is never refused (it is not growing the set)."""
    row = conn.execute("SELECT is_basic, medium, brand FROM colors WHERE number = ?", (number,)).fetchone()
    if row is None:
        return MISSING
    if row["is_basic"] == 1:
        return ALREADY
    if not core_colors.basic_set_has_room(conn, row["medium"], row["brand"]):
        return FULL
    conn.execute("UPDATE colors SET is_basic = 1 WHERE number = ?", (number,))
    return ADDED


def remove_from_palette(conn, number):
    """Un-flag a color; it stays in the library exactly as it was. Returns True
    if a color of that number exists."""
    cur = conn.execute("UPDATE colors SET is_basic = 0 WHERE number = ?", (number,))
    return cur.rowcount > 0


def limit_to_palette(conn, wanted, brand="", medium="", ignore_custom=False, exclude_number=None):
    """Whether a search keeps to the Palette: only when the setting asks for it (`wanted`) and the Palette holds a
    paint the search could use (of this brand and medium, "" or "All" for any). With none, the whole library is
    searched instead, so ColorBench can be tried before any paint is owned."""
    if not wanted:
        return False
    brand, medium = (brand or "").strip().lower(), (medium or "").strip().lower()
    for r in conn.execute("SELECT number, brand, medium, is_custom_mix, is_extracted FROM colors "
                          "WHERE is_basic = 1 AND in_brand_library = 1"):
        if brand not in ("", "all") and (r["brand"] or "").lower() != brand:
            continue
        if medium not in ("", "all") and effective_medium(r["medium"]).lower() != medium:
            continue
        if (ignore_custom and (r["is_custom_mix"] or r["is_extracted"])) or r["number"] == exclude_number:
            continue
        return True
    return False


def pool_label(conn, setting, brand="", medium="", ignore_custom=False, palette_name="Palette only"):
    """What a page's header says it is searching, for the Settings value `setting`."""
    if setting != "basic":
        return "Whole library"
    if limit_to_palette(conn, True, brand, medium, ignore_custom):
        return palette_name
    return "Whole library (your Palette is empty)"
