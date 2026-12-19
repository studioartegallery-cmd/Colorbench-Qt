# rev 1.3
"""
colorbench/core/compare.py

Qt migration step 4g. Comparing two colors head to head: each one's Lab
(rounded to 2 places), its Munsell notation, and their CIEDE2000 difference.
Used by Prediction's "Compare target and closest match" and by the Compare page.

rev 1.1 (step 4i): the Compare page's own rules: the colors it offers (every color
in the database, not just the library, filtered by brand, family, Palette and text),
the brands in use, one color's record, a typed hex, and the two Quick Compare slots
(the "Compare as Color 1 / 2" memory kept in settings).
"""

import re

import color_guess
from solver import delta_e
from colorbench.core import palette as core_palette

_HEX = re.compile(r"^#?[0-9A-Fa-f]{6}$")


def _normal(value):
    value = (value or "").strip()
    if not _HEX.match(value):
        raise ValueError("need two valid hex colors")
    return value if value.startswith("#") else "#" + value


def describe(hex_value):
    L, a, b = color_guess.hex_to_lab(_normal(hex_value))
    return {"L": round(L, 2), "a": round(a, 2), "b": round(b, 2), "munsell": color_guess.lab_to_munsell(L, a, b)}


def compare_colors(hex1, hex2):
    """{"color1": {L, a, b, munsell}, "color2": {...}, "delta_e"}. Raises ValueError
    ("need two valid hex colors") unless both are 6-digit hex values."""
    h1, h2 = _normal(hex1), _normal(hex2)
    return {"color1": describe(h1), "color2": describe(h2), "delta_e": round(delta_e(h1, h2), 2)}


SLOT_COLUMNS = {1: "compare_slot_1", 2: "compare_slot_2"}


class CompareError(ValueError):
    """A refused change; str(error) is the message to show."""


def normalise_hex(text):
    """'#RRGGBB' upper case from a 6-digit hex (the # is optional), else None."""
    text = (text or "").strip()
    if not _HEX.match(text):
        return None
    return ("#" + text.lstrip("#")).upper()


def munsell_of(hex_value):
    """Munsell notation computed from a hex, or None if it is not a hex."""
    h = normalise_hex(hex_value)
    if h is None:
        return None
    return describe(h)["munsell"]


def brands(conn):
    """Every brand written on any color (a self-mixed color's brand is the maker's name,
    which is never registered), by name."""
    return [r["brand"] for r in conn.execute(
        "SELECT DISTINCT brand FROM colors WHERE brand IS NOT NULL AND TRIM(brand) != '' "
        "ORDER BY brand COLLATE NOCASE")]


def candidates(conn, brand="", family="", basic_only=False, text=""):
    """The colors the picker offers, ordered by family then name. Unlike the other
    pickers, Compare steps outside the working Medium and Brand and is not limited to
    library members. `brand` and `family` are matched exactly (any case; "" = all);
    `text` matches name, brand or number."""
    basic_only = core_palette.limit_to_palette(conn, basic_only, brand)
    needle = (text or "").strip().lower()
    out = []
    for r in conn.execute("SELECT number, name, brand, family, hex_value, is_basic, is_custom_mix, is_extracted "
                          "FROM colors ORDER BY family, name"):
        if basic_only and not r["is_basic"]:
            continue
        if brand and (r["brand"] or "").lower() != brand.lower():
            continue
        if family and (r["family"] or "").lower() != family.lower():
            continue
        if needle and needle not in r["name"].lower() and needle not in (r["brand"] or "").lower() \
                and needle not in str(r["number"]):
            continue
        out.append({"number": r["number"], "name": r["name"], "brand": r["brand"] or "", "family": r["family"] or "",
                    "hex_value": r["hex_value"], "custom": bool(r["is_custom_mix"]), "extracted": bool(r["is_extracted"])})
    return out


def color_record(conn, number):
    """{number, name, brand, hex_value, munsell, and the six Lab columns} for one color, or None."""
    r = conn.execute("SELECT number, name, brand, hex_value, munsell, lab_l, lab_a, lab_b, measured_lab_l, measured_lab_a, "
                     "measured_lab_b FROM colors WHERE number = ?", (number,)).fetchone()
    if r is None:
        return None
    return {"number": r["number"], "name": r["name"], "brand": r["brand"] or "", "hex_value": r["hex_value"],
            "munsell": r["munsell"] or "", "lab_l": r["lab_l"], "lab_a": r["lab_a"], "lab_b": r["lab_b"],
            "measured_lab_l": r["measured_lab_l"], "measured_lab_a": r["measured_lab_a"],
            "measured_lab_b": r["measured_lab_b"]}


def typed_hex(text):
    """A color record for a typed hex (no number), or None if it is not a 6-digit hex."""
    h = normalise_hex(text)
    return None if h is None else {"number": None, "name": "Custom hex", "brand": "", "hex_value": h, "munsell": ""}


# ----- Quick Compare slots --------------------------------------------------------------------------------------
def slot_rows(conn):
    """{"slot1": row|None, "slot2": row|None}. A slot whose color was deleted counts as empty."""
    s = conn.execute("SELECT compare_slot_1, compare_slot_2 FROM settings WHERE id = 1").fetchone()
    out = {}
    for key, col in (("slot1", "compare_slot_1"), ("slot2", "compare_slot_2")):
        number = s[col] if s else None
        row = None if number is None else conn.execute(
            "SELECT number, name, brand, hex_value, lab_l, lab_a, lab_b, measured_lab_l, measured_lab_a, measured_lab_b "
            "FROM colors WHERE number = ?", (number,)).fetchone()
        out[key] = row
    return out


def get_slots(conn):
    """{"slot1": {number, name, brand, hex}|None, "slot2": ...}."""
    return {k: (None if r is None else {"number": r["number"], "name": r["name"], "brand": r["brand"], "hex": r["hex_value"]})
            for k, r in slot_rows(conn).items()}


def set_slot(conn, slot, number):
    """Fill slot 1 or 2 with a color. Returns get_slots(conn) and whether both are filled."""
    number = (number or "").strip()
    if not number:
        raise CompareError("missing slot or color number")
    if slot not in SLOT_COLUMNS:
        raise CompareError("slot must be 1 or 2")
    if conn.execute("SELECT 1 FROM colors WHERE number = ?", (number,)).fetchone() is None:
        raise CompareError(f"no color numbered {number}")
    conn.execute(f"UPDATE settings SET {SLOT_COLUMNS[slot]} = ? WHERE id = 1", (number,))
    slots = get_slots(conn)
    return slots, slots["slot1"] is not None and slots["slot2"] is not None


def reset_slots(conn):
    conn.execute("UPDATE settings SET compare_slot_1 = NULL, compare_slot_2 = NULL WHERE id = 1")
