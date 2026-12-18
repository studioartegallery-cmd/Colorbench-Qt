# rev 1.3
"""
colorbench/core/color_edit.py

Qt migration step 4b. Creating and editing a library color, with no Flask and
no Qt. The rules are the web Library's (/new_color/create + /update/<n>), with
the differences listed here:

  * Name is required (the web form enforced it in the browser only).
  * A number field that is not a number is reported (the web silently stored
    nothing). Series must be a whole number.
  * Editing the hex clears the catalog Lab (lab_l/a/b) so it can no longer
    disagree with the hex (the web left the old Lab behind, and the inspector
    then showed a Lab that did not match the color).
  * Editing a color that does not exist is an error (the web ignored it).
  * New Color is ONE save: nothing is written until Save, so there is no
    provisional row to clean up on Cancel and no phantom activity entry.

A new color is a custom mix in the brand library (is_custom_mix, in_brand_library),
is added to the Palette if that medium has room, and logs "color_added" -- exactly
what the web's three-step New Color ended up with.
"""

import re
from dataclasses import dataclass, field

from color_guess import guess_color, hex_to_family, hex_to_lab, lab_to_hex, lab_to_munsell
from colorbench.core import colors as core_colors
from colorbench.core.library import effective_medium
from colorbench.core.validation import finite_float, normalize_hex

TEXT_FIELDS = ("brand", "family", "medium", "opacity", "lightfastness", "undertone",
               "pigment_code", "item_number", "munsell", "viscosity")
NUMBER_FIELDS = {"tinting_strength": "Tint strength", "gloss": "Gloss"}
INTEGER_FIELDS = {"series": "Series"}
NUMBER_LIMITS = (0.0, 100000.0)
LAB_COLUMNS = ("lab_l", "lab_a", "lab_b")


class NotFound(KeyError):
    pass


@dataclass
class ParsedForm:
    updates: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)       # field name -> message

    @property
    def ok(self):
        return not self.errors


def _text(value):
    value = (value or "").strip() if isinstance(value, str) else value
    return value if value else None


def parse_form(values, require_hex=False):
    """Validate the edit/new form. `values` maps field names to what the person
    typed (strings). Returns the columns to write and any per-field errors."""
    out = ParsedForm()
    name = (values.get("name") or "").strip()
    if not name:
        out.errors["name"] = "A name is required."
    out.updates["name"] = name

    hex_raw = (values.get("hex_value") or "").strip()
    hex_value = None
    if hex_raw:
        hex_value = normalize_hex(hex_raw)
        if hex_value is None:
            out.errors["hex_value"] = "That is not a valid hex color (use 6 digits, like #A1B2C3)."
    elif require_hex:
        out.errors["hex_value"] = "A hex color is required."
    if hex_value:
        out.updates["hex_value"] = hex_value

    if "family" in values or hex_value:
        family = _text(values.get("family"))
        if not family and hex_value:
            family = hex_to_family(hex_value)
        out.updates["family"] = family

    # A field that is not in `values` at all is left as stored; one that is
    # present but blank is cleared. (A form without a box for some column must
    # never blank it by accident.)
    for key in TEXT_FIELDS:
        if key != "family" and key in values:
            out.updates[key] = _text(values.get(key))

    for key, label in {**NUMBER_FIELDS, **INTEGER_FIELDS}.items():
        if key not in values:
            continue
        raw = (values.get(key) or "").strip() if isinstance(values.get(key), str) else values.get(key)
        if raw in (None, ""):
            out.updates[key] = None
            continue
        try:
            number = finite_float(raw, *NUMBER_LIMITS)
        except ValueError:
            out.errors[key] = f"{label} must be a number."
            continue
        if key in INTEGER_FIELDS:
            if number != int(number):
                out.errors[key] = f"{label} must be a whole number."
                continue
            number = int(number)
        out.updates[key] = number
    return out


def guess_defaults(name):
    """What the program suggests for a new color of this name: a real Golden
    match fills the paint data too, a keyword or nothing gives just a hex."""
    g = guess_color((name or "").strip())
    hex_value = g["hex"]
    d = {
        "hex_value": hex_value,
        "family": hex_to_family(hex_value),
        "source": g["source"],
        "opacity": g.get("opacity"), "lightfastness": g.get("lightfastness"),
        "tinting_strength": g.get("tint_strength"), "pigment_code": g.get("pigment_code"),
        "item_number": g.get("item_number"), "series": g.get("series"),
        "munsell": core_colors.format_munsell(g.get("munsell")),
        "gloss": g.get("gloss"), "viscosity": core_colors.format_viscosity(g.get("viscosity_cps")),
        "lab_l": g.get("L"), "lab_a": g.get("a"), "lab_b": g.get("b"),
    }
    return d


def hex_from_lab(L, a, b):
    """The hex a typed colorimeter L*a*b* reading corresponds to (the same
    conversion every other page uses). ValueError if out of range."""
    L = finite_float(L, 0, 100)
    a = finite_float(a, -200, 200)
    b = finite_float(b, -200, 200)
    return lab_to_hex(L, a, b).upper()


def munsell_from_hex(hex_value):
    hex_value = normalize_hex(hex_value)
    if hex_value is None:
        return None
    text = lab_to_munsell(*hex_to_lab(hex_value))
    # the computed form is "1.8BG 3.5/4.3"; the catalog writes "3.5 BG 3.3/4.1"
    return re.sub(r"^(\d+(?:\.\d+)?)([A-Z]+)", r"\1 \2", text) if text else text


def update_color(conn, number, updates, log_new_color=False):
    """Apply a parsed edit to an existing color. Caller owns the transaction."""
    row = conn.execute("SELECT hex_value FROM colors WHERE number = ?", (number,)).fetchone()
    if row is None:
        raise NotFound(number)
    updates = dict(updates)
    if "hex_value" in updates and (row["hex_value"] or "").upper() != updates["hex_value"].upper():
        for col in LAB_COLUMNS:
            updates[col] = None
    clause = ", ".join(f"{col} = ?" for col in updates)
    conn.execute(f"UPDATE colors SET {clause} WHERE number = ?", list(updates.values()) + [number])
    if log_new_color:
        _log_added(conn, updates)


def _log_added(conn, updates):
    name, brand = updates.get("name"), updates.get("brand")
    core_colors.log_activity(conn, "color_added", f"{name} ({brand})" if brand else name)


def create_color(conn, updates, guessed=None, log=True):
    """Insert a new color. `updates` is a parsed form; `guessed` (from
    guess_defaults) supplies the catalog Lab when the hex still equals the
    guess. Returns the new number. Caller owns the transaction. With log=False
    nothing is written to the activity log (a provisional color that Save will
    confirm, or Cancel remove, leaves no phantom entry)."""
    updates = dict(updates)
    medium = effective_medium(updates.get("medium"))
    updates["medium"] = medium
    row = {**{k: None for k in LAB_COLUMNS}, **updates}
    if guessed and guessed.get("lab_l") is not None and \
            (updates.get("hex_value") or "").upper() == (guessed.get("hex_value") or "").upper():
        row.update({k: guessed[k] for k in LAB_COLUMNS})
    row["is_custom_mix"] = 1
    row["in_brand_library"] = 1
    number = core_colors.insert_color(conn, row)
    core_colors.add_to_basic_set_if_room(conn, number, medium)
    if log:
        _log_added(conn, updates)
    return number


def discard_provisional(conn, number):
    """Remove a provisional color (created with log=False, never saved) without a trace in the log."""
    core_colors.delete_colors(conn, [number])


class InUse(Exception):
    """The color is used elsewhere, so it is not deleted. `places` says where."""

    def __init__(self, places):
        super().__init__(", ".join(places))
        self.places = places


def delete_color(conn, number):
    """Delete one color with its own records; log it. Raises InUse when it is used
    elsewhere. Returns the delete report from core.colors.delete_colors."""
    row = conn.execute("SELECT name, brand FROM colors WHERE number = ?", (number,)).fetchone()
    if row is None:
        raise NotFound(number)
    places = core_colors.uses_of(conn, [number]).get(str(number))
    if places:
        raise InUse(places)
    report = core_colors.delete_colors(conn, [number])
    label = f"{row['name']} ({row['brand']})" if row["brand"] else row["name"]
    core_colors.log_activity(conn, "color_deleted", label)
    return report
