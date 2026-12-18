# rev 1.2
"""
colorbench/core/library.py

Qt migration step 4a. The Library page's data rules, with no Flask and no Qt,
so they can be tested on their own and reused by every page that lists
colors. Behaviour is the web Library's, rule for rule:

  * a color's medium is what is stored, or "Acrylic" when it is NULL
    (effective_medium) -- nothing ever back-filled the original colors;
  * Medium is primary: the Brand list offered is only the brands that exist
    under the chosen medium, and a remembered (medium, brand) that is no
    longer valid falls back to the first valid one (resolve_context);
  * Brand and Medium are a persisted working context (settings row), not a
    transient filter; Name text and Family are transient (Reset clears only
    those). Changing brand away from an open project's brand closes the
    project, exactly as /library/active_context did;
  * the text filter matches name, number, pigment code, hex or Munsell
    (case-insensitive substring); brand and medium match exactly; family
    matches exactly or "All";
  * default order is the numeric order of "brandIndex-sequence" ids.
"""

import re
from dataclasses import dataclass, field

DEFAULT_MEDIUM = "Acrylic"
ALL_FAMILIES = "All"

NUMBER_SORT_SQL = (
    "CAST(SUBSTR(number, 1, INSTR(number, '-') - 1) AS INTEGER), "
    "CAST(SUBSTR(number, INSTR(number, '-') + 1) AS INTEGER)"
)

SORT_KEYS = ("number", "name", "family", "hex", "munsell")


def effective_medium(raw):
    return raw if raw else DEFAULT_MEDIUM


def number_key(number):
    """Sort key for 'brandIndex-sequence' ids: (10, 2) sorts before (10, 11)."""
    parts = re.split(r"-", str(number), maxsplit=1)
    try:
        return (int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    except ValueError:
        return (10 ** 9, 0)


def load_colors(conn):
    """Every color, in number order, with the count of recipes saved for it."""
    rows = conn.execute(f"""
        SELECT colors.*,
               (SELECT COUNT(*) FROM recipes WHERE recipes.color_number = colors.number) AS recipe_count
        FROM colors
        ORDER BY {NUMBER_SORT_SQL}
    """).fetchall()
    colors = []
    for r in rows:
        c = {k: r[k] for k in r.keys()}
        c["medium_effective"] = effective_medium(c.get("medium"))
        colors.append(c)
    return colors


@dataclass
class LibraryIndex:
    """What the filter drop-downs offer, derived from the colors present."""
    mediums: list = field(default_factory=list)
    families: list = field(default_factory=list)
    brands_by_medium: dict = field(default_factory=dict)

    @classmethod
    def build(cls, colors):
        mediums = sorted({c["medium_effective"] for c in colors})
        families = sorted({c["family"] for c in colors if c.get("family")})
        by_medium = {}
        for c in colors:
            if c.get("brand"):
                by_medium.setdefault(c["medium_effective"], set()).add(c["brand"])
        return cls(mediums, families, {m: sorted(b) for m, b in by_medium.items()})

    def brands_for(self, medium):
        return self.brands_by_medium.get(medium, [])


def resolve_context(index, stored_medium, stored_brand):
    """The (medium, brand) to show: the stored pair when valid, else the first
    valid medium, and for that medium its first brand. ('', '') for an empty
    library."""
    medium = stored_medium if stored_medium in index.mediums else (index.mediums[0] if index.mediums else "")
    brands = index.brands_for(medium)
    brand = stored_brand if stored_brand in brands else (brands[0] if brands else "")
    return medium, brand


def working_context(conn, index):
    """The (medium, brand) the pages work in: resolve_context of the stored pair, except
    that a listed brand with no colors left stays the working one (only the Library's
    lists change the brand)."""
    medium, brand = read_context(conn)
    if brand and conn.execute("SELECT 1 FROM brands WHERE name = ?", (brand,)).fetchone() \
            and not conn.execute("SELECT 1 FROM colors WHERE brand = ?", (brand,)).fetchone():
        return medium or resolve_context(index, medium, brand)[0], brand
    return resolve_context(index, medium, brand)


def matches(color, medium, brand, family, text):
    if color["medium_effective"] != medium:
        return False
    if (color.get("brand") or "") != brand:
        return False
    if family != ALL_FAMILIES and (color.get("family") or "") != family:
        return False
    needle = (text or "").strip().lower()
    if needle:
        haystack = " ".join(str(color.get(k) or "") for k in
                            ("name", "number", "pigment_code", "hex_value", "munsell")).lower()
        if needle not in haystack:
            return False
    return True


def filter_colors(colors, medium, brand, family=ALL_FAMILIES, text=""):
    return [c for c in colors if matches(c, medium, brand, family, text)]


def sort_colors(colors, key="number", descending=False):
    """Stable sort. 'number' is the numeric id order; text keys ignore case
    and put blanks last whichever the direction."""
    if key not in SORT_KEYS:
        key = "number"
    if key == "number":
        return sorted(colors, key=lambda c: number_key(c["number"]), reverse=descending)
    field_name = {"name": "name", "family": "family", "hex": "hex_value", "munsell": "munsell"}[key]
    present = [c for c in colors if (c.get(field_name) or "") != ""]
    blank = [c for c in colors if (c.get(field_name) or "") == ""]
    present.sort(key=lambda c: (str(c[field_name]).casefold(), number_key(c["number"])), reverse=descending)
    return present + blank


def status_letter(color):
    """The one-letter state shown in the Status column: verified wins."""
    if color.get("verified_at"):
        return "✓"
    if color.get("is_custom_mix"):
        return "M"
    if color.get("is_extracted"):
        return "E"
    return ""


# ---- persisted working context -------------------------------------------------

def read_context(conn):
    row = conn.execute("SELECT active_medium, active_brand FROM settings WHERE id = 1").fetchone()
    return (row["active_medium"], row["active_brand"]) if row else (None, None)


def save_context(conn, medium, brand):
    """Remember the working Medium and Brand. A project only holds colors of
    one brand, so switching brand away from the open project's closes it."""
    conn.execute("UPDATE settings SET active_medium = ?, active_brand = ? WHERE id = 1",
                 (medium or None, brand or None))
    if brand:
        row = conn.execute("""
            SELECT p.brand FROM settings s JOIN projects p ON p.id = s.active_project_id
            WHERE s.id = 1""").fetchone()
        if row is not None and row["brand"] != brand:
            conn.execute("UPDATE settings SET active_project_id = NULL WHERE id = 1")


def option_lists(conn):
    """Brands, families and mediums for the Add/Edit drop-downs, as managed in
    Settings (not just those currently in use). Brands keep their index order."""
    brands = [r[0] for r in conn.execute("SELECT name FROM brands ORDER BY sort_order, name COLLATE NOCASE")]
    families = [r[0] for r in conn.execute("SELECT name FROM families ORDER BY rowid")]
    mediums = [r[0] for r in conn.execute("SELECT name FROM mediums ORDER BY name COLLATE NOCASE")]
    return {"brands": brands, "families": families, "mediums": mediums}
