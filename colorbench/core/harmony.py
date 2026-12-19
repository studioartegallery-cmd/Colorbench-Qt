# rev 1.1
"""
colorbench/core/harmony.py

Qt migration step 4j. Harmony: from an origin color, the colors of one brand that
sit at the hue angles a color scheme asks for, next to the theoretical color at each
angle, and saving a theoretical color into the library. Without Flask or Qt.

Two hue wheels: "pure" (the Lab hue angle) and "munsell" (the Munsell hue circle;
colors outside its renotation coverage have no hue there and are left out). A color
whose Lab chroma is under HARMONY_MIN_CHROMA reads as near-neutral and has no usable
hue in either mode: its angle would be mathematically unstable (atan2 of two near-zero
numbers), so Titanium White could otherwise "match" a target by coincidence.

Schemes: complementary (one target, the nearest paints on each side of it),
split-complementary, analogous, triadic, tetradic, rectangle (a list of offsets, the
nearest paints to each) and monochromatic (same hue family: the nearest tints and
shades to a theoretical tint and shade `percent` of the way to white / black in Lab).

`wide` (optional) is a function (hex, [lab_l, lab_a, lab_b, measured_l, measured_a,
measured_b]) -> CSS color or None, used by the web page for wide-gamut swatches; the
Qt page leaves it out and every card carries "wide": None.
"""

import math
import re
from datetime import datetime

from color_guess import (
    hex_to_lab, hex_to_lch, lab_to_hex, lab_to_munsell, munsell_hue_angle, munsell_theoretical_lab,
    parse_munsell_value_chroma,
)
from colorbench.core import palette as core_palette
from colorbench.core import colors as core_colors
from colorbench.core import mixing
from colorbench.core import projects as core_projects

HARMONY_SCHEME_OFFSETS = {
    "split_complementary": [150, 210],
    "analogous": [-30, 30],
    "triadic": [120, 240],
    "tetradic": [90, 180, 270],
    "rectangle": [60, 180, 240],
}
SCHEMES = ["complementary", "split_complementary", "analogous", "triadic", "tetradic", "rectangle", "monochromatic"]
SCHEME_LABELS = {"complementary": "Complementary", "split_complementary": "Split-complementary", "analogous": "Analogous",
                 "triadic": "Triadic", "tetradic": "Tetradic / Square", "rectangle": "Rectangle",
                 "monochromatic": "Monochromatic"}
SCHEME_NOTES = {
    "complementary": "One target, 180° away — 3 nearest paints on each side, borrowing across if one side is thin.",
    "split_complementary": "Two targets, 150° and 210° away — 3 nearest paints for each.",
    "analogous": "Two targets, 30° either side of the origin itself — 3 nearest paints for each.",
    "triadic": "Two targets, 120° and 240° away — 3 nearest paints for each.",
    "tetradic": "Three targets, 90°/180°/270° away — 3 nearest paints for each.",
    "rectangle": "Three targets, 60°/180°/240° away — 3 nearest paints for each.",
    "monochromatic": "Same hue family as the origin — 3 nearest tints (lighter) and 3 nearest shades (darker), "
                     "by L*/chroma distance.",
}
HARMONY_MATCHES_PER_TARGET = 3
HARMONY_MONO_HUE_TOLERANCE = 15     # degrees a color's hue may drift and still be "the same hue family"
HARMONY_MONO_DEFAULT_PERCENT = 35
HARMONY_MIN_CHROMA = 3.0


class HarmonyError(ValueError):
    """A refused request; str(error) is the message to show."""


def circular_hue_distance(a, b):
    """Shortest distance between two hue angles on a 360-degree wheel."""
    d = abs(a - b) % 360
    return min(d, 360 - d)


def hue_side(from_angle, to_angle):
    """'cw' if to_angle is clockwise of from_angle (the shorter way round), else 'ccw'."""
    return "cw" if (to_angle - from_angle) % 360 <= 180 else "ccw"


def color_hue(hex_value, munsell, hue_mode):
    """The color's hue angle in this mode, or None when it has no usable hue."""
    L, a, b = hex_to_lab(hex_value)
    if (a ** 2 + b ** 2) ** 0.5 < HARMONY_MIN_CHROMA:
        return None
    if hue_mode == "munsell":
        return munsell_hue_angle(munsell or lab_to_munsell(L, a, b))
    return hex_to_lch(hex_value)[2]


def _wide(wide, hex_value, *labs):
    return wide(hex_value, *labs) if wide else None


def candidates(conn, brand, exclude_number, hue_mode, basic_only):
    """The other library colors of `brand` that have a usable hue, as dicts with hue, L, C."""
    rows = conn.execute("""
        SELECT c.number, c.name, c.brand, c.hex_value, c.munsell, c.is_basic, c.is_custom_mix, c.is_extracted,
               c.lab_l, c.lab_a, c.lab_b, c.measured_lab_l, c.measured_lab_a, c.measured_lab_b
        FROM colors c
        WHERE c.number != ? AND c.in_brand_library = 1 AND c.brand = ?
    """, (exclude_number, brand)).fetchall()
    basic_only = core_palette.limit_to_palette(conn, basic_only, brand, exclude_number=exclude_number)
    pool = []
    for r in rows:
        if basic_only and not r["is_basic"]:
            continue
        hue = color_hue(r["hex_value"], r["munsell"], hue_mode)
        if hue is None:
            continue
        L, a, b = hex_to_lab(r["hex_value"])
        pool.append({
            "number": r["number"], "name": r["name"], "brand": r["brand"], "hex": r["hex_value"], "hue": hue,
            "L": L, "C": (a ** 2 + b ** 2) ** 0.5, "custom": bool(r["is_custom_mix"]), "extracted": bool(r["is_extracted"]),
            "lab_l": r["lab_l"], "lab_a": r["lab_a"], "lab_b": r["lab_b"],
            "measured_lab_l": r["measured_lab_l"], "measured_lab_a": r["measured_lab_a"],
            "measured_lab_b": r["measured_lab_b"],
        })
    return pool


def color_card(item, wide=None):
    """A real color as displayed: number, name, brand, hex, Lab, Munsell, flags."""
    L, a, b = hex_to_lab(item["hex"])
    return {
        "number": item.get("number"), "name": item.get("name"), "brand": item.get("brand"), "hex": item["hex"],
        "lab": {"L": round(L, 2), "a": round(a, 2), "b": round(b, 2)},
        "munsell": lab_to_munsell(L, a, b),
        "custom": bool(item.get("custom", False)), "extracted": bool(item.get("extracted", False)),
        "wide": _wide(wide, item["hex"], item.get("lab_l"), item.get("lab_a"), item.get("lab_b"),
                      item.get("measured_lab_l"), item.get("measured_lab_a"), item.get("measured_lab_b")),
    }


def _theoretical_card(hex_value, L2, a2, b2, wide):
    return {"number": None, "name": None, "brand": None, "hex": hex_value,
            "lab": {"L": round(L2, 2), "a": round(a2, 2), "b": round(b2, 2)},
            "munsell": lab_to_munsell(L2, a2, b2), "wide": _wide(wide, hex_value, L2, a2, b2)}


def theoretical(origin, target_angle, hue_mode, wide=None):
    """The color at `target_angle` with the origin's lightness and chroma (pure mode) or
    Munsell value and chroma (munsell mode); None when Munsell cannot place it."""
    if hue_mode == "munsell":
        L, a, b = hex_to_lab(origin["hex"])
        origin_munsell = lab_to_munsell(L, a, b)
        vc = parse_munsell_value_chroma(origin_munsell) if origin_munsell else None
        if vc is None:
            return None
        lab = munsell_theoretical_lab(target_angle, vc[0], vc[1])
        if lab is None:
            return None
        L2, a2, b2 = lab
    else:
        rad = math.radians(target_angle)
        a2, b2, L2 = origin["C"] * math.cos(rad), origin["C"] * math.sin(rad), origin["L"]
    return _theoretical_card(lab_to_hex(L2, a2, b2), L2, a2, b2, wide)


def nearest_by_hue(pool, target_angle, n, side=None):
    """The `n` colors whose hue is nearest `target_angle`, optionally only on one side of it."""
    cands = pool if side is None else [p for p in pool if hue_side(target_angle, p["hue"]) == side]
    return sorted(cands, key=lambda p: circular_hue_distance(target_angle, p["hue"]))[:n]


def two_sided(pool, target_angle, n):
    """(clockwise, counter-clockwise) nearest `n` each; a thin side borrows the nearest leftovers."""
    cw = nearest_by_hue(pool, target_angle, n, side="cw")
    ccw = nearest_by_hue(pool, target_angle, n, side="ccw")
    shortfall = (n - len(cw)) + (n - len(ccw))
    if shortfall > 0:
        used = {p["number"] for p in cw + ccw}
        leftovers = sorted((p for p in pool if p["number"] not in used),
                           key=lambda p: circular_hue_distance(target_angle, p["hue"]))
        for p in leftovers:
            if shortfall <= 0:
                break
            if len(cw) < n:
                cw.append(p)
            elif len(ccw) < n:
                ccw.append(p)
            else:
                break
            shortfall -= 1
    return cw, ccw


def mono_theoretical(origin_hex, percent, wide=None):
    """(tint, shade): `percent` of the way to white / to black, in Lab."""
    L, a, b = hex_to_lab(origin_hex)
    t = percent / 100.0
    tint = (L + (100 - L) * t, a * (1 - t), b * (1 - t))
    shade = (L * (1 - t), a * (1 - t), b * (1 - t))
    return tuple(_theoretical_card(lab_to_hex(*lab), *lab, wide) for lab in (tint, shade))


def monochromatic(pool, origin, tint_card, shade_card):
    """(tints, shades): same-hue-family colors lighter / darker than the origin, nearest first
    to the theoretical tint / shade by distance in lightness and chroma."""
    same = [p for p in pool if circular_hue_distance(origin["hue"], p["hue"]) <= HARMONY_MONO_HUE_TOLERANCE]

    def dist_to(card):
        lab = card["lab"]
        tL, tC = lab["L"], (lab["a"] ** 2 + lab["b"] ** 2) ** 0.5
        return lambda p: ((p["L"] - tL) ** 2 + (p["C"] - tC) ** 2) ** 0.5

    n = HARMONY_MATCHES_PER_TARGET
    tints = sorted((p for p in same if p["L"] > origin["L"]), key=dist_to(tint_card))[:n]
    shades = sorted((p for p in same if p["L"] < origin["L"]), key=dist_to(shade_card))[:n]
    return tints, shades


def compute(conn, number, scheme, hue_mode="pure", basic_only=False, mono_percent=None, wide=None):
    """The harmony of one color. Raises HarmonyError for anything that cannot be computed.
    Returns {scheme, hue_mode, origin, pool_size, targets}."""
    number = (number or "").strip() or None
    scheme = (scheme or "").strip()
    hue_mode = (hue_mode or "pure").strip()
    if number is None:
        raise HarmonyError("missing color number")
    if hue_mode not in ("pure", "munsell"):
        raise HarmonyError("hue_mode must be 'pure' or 'munsell'")
    if scheme not in HARMONY_SCHEME_OFFSETS and scheme not in ("complementary", "monochromatic"):
        raise HarmonyError(f"unknown scheme '{scheme}'")
    row = conn.execute("""
        SELECT c.number, c.name, c.brand, c.hex_value, c.munsell, c.is_custom_mix, c.is_extracted,
               c.lab_l, c.lab_a, c.lab_b, c.measured_lab_l, c.measured_lab_a, c.measured_lab_b
        FROM colors c WHERE c.number = ?
    """, (number,)).fetchone()
    if row is None:
        raise HarmonyError(f"no color numbered {number}")
    if not row["brand"]:
        raise HarmonyError("this color has no brand on file to match within")
    origin_hue = color_hue(row["hex_value"], row["munsell"], hue_mode)
    if origin_hue is None:
        raise HarmonyError("this color has no usable hue in the selected mode "
                           "(it reads as neutral, or falls outside Munsell renotation coverage)")
    L, a, b = hex_to_lab(row["hex_value"])
    origin = {
        "number": row["number"], "name": row["name"], "brand": row["brand"], "hex": row["hex_value"], "hue": origin_hue,
        "L": L, "C": (a ** 2 + b ** 2) ** 0.5, "custom": bool(row["is_custom_mix"]), "extracted": bool(row["is_extracted"]),
        "lab_l": row["lab_l"], "lab_a": row["lab_a"], "lab_b": row["lab_b"],
        "measured_lab_l": row["measured_lab_l"], "measured_lab_a": row["measured_lab_a"],
        "measured_lab_b": row["measured_lab_b"],
    }
    pool = candidates(conn, row["brand"], row["number"], hue_mode, basic_only)
    n = HARMONY_MATCHES_PER_TARGET
    if scheme == "complementary":
        angle = (origin_hue + 180) % 360
        cw, ccw = two_sided(pool, angle, n)
        targets = [{"offset": 180, "angle": round(angle, 1), "theoretical": theoretical(origin, angle, hue_mode, wide),
                    "sides": {"cw": [color_card(p, wide) for p in cw], "ccw": [color_card(p, wide) for p in ccw]}}]
    elif scheme == "monochromatic":
        if mono_percent is None or not (1 <= mono_percent <= 99):
            mono_percent = HARMONY_MONO_DEFAULT_PERCENT
        tint, shade = mono_theoretical(row["hex_value"], mono_percent, wide)
        tints, shades = monochromatic(pool, origin, tint, shade)
        targets = [{"offset": 0, "angle": round(origin_hue, 1), "mono_percent": mono_percent,
                    "theoretical": {"tint": tint, "shade": shade},
                    "sides": {"tints": [color_card(p, wide) for p in tints], "shades": [color_card(p, wide) for p in shades]}}]
    else:
        targets = []
        for offset in HARMONY_SCHEME_OFFSETS[scheme]:
            angle = (origin_hue + offset) % 360
            targets.append({"offset": offset, "angle": round(angle, 1),
                            "theoretical": theoretical(origin, angle, hue_mode, wide),
                            "matches": [color_card(p, wide) for p in nearest_by_hue(pool, angle, n)]})
    origin_card = color_card(origin, wide)
    origin_card["hue"] = round(origin_hue, 1)
    return {"scheme": scheme, "hue_mode": hue_mode, "origin": origin_card, "pool_size": len(pool), "targets": targets}


def origin_choices(conn, brand, basic_only=False, family="", text=""):
    """The colors Harmony's picker offers: library colors of the working Brand (any medium),
    the Palette only when asked, by family then name."""
    basic_only = core_palette.limit_to_palette(conn, basic_only, brand)
    needle = (text or "").strip().lower()
    out = []
    for r in conn.execute("SELECT number, name, brand, family, hex_value, is_basic FROM colors "
                          "WHERE in_brand_library = 1 ORDER BY family, name"):
        if basic_only and not r["is_basic"]:
            continue
        if (r["brand"] or "").lower() != (brand or "").lower():
            continue
        if family and (r["family"] or "").lower() != family.lower():
            continue
        if needle and needle not in r["name"].lower() and needle not in (r["brand"] or "").lower() \
                and needle not in str(r["number"]):
            continue
        out.append({k: r[k] for k in ("number", "name", "brand", "family", "hex_value")})
    return out


# ----- saving a theoretical color ------------------------------------------------------------------------------------
class DuplicateName(HarmonyError):
    """A color with this name already exists for the brand (and a different hex)."""

    def __init__(self, existing_number, proposed_name):
        super().__init__(f'A color named "{proposed_name}" already exists for this brand (#{existing_number}) '
                         f'-- try a different name.')
        self.existing_number, self.proposed_name = existing_number, proposed_name


def add_theoretical(conn, hex_value, brand=None, medium=None, family_override="", name_override="",
                    save_to_project=False):
    """Save a theoretical color as a Custom color of `brand` (the working Brand when blank).
    The same name and hex already in the library is not added twice (the open project may
    still take it). Returns {number, name, hex, added_to_basic, added_to_project[, already_existed]};
    raises HarmonyError, or DuplicateName when the name is taken by a different color."""
    hex_raw = (hex_value or "").strip()
    if not re.fullmatch(r"#?[0-9A-Fa-f]{6}", hex_raw):
        raise HarmonyError("That doesn't look like a valid hex color.")
    hex_value = ("#" + hex_raw.lstrip("#")).upper()
    medium = (medium or "").strip() or "Acrylic"
    guessed_name, guessed_family = mixing.guess_name(hex_value)
    family_override = (family_override or "").strip().lower()
    if family_override and conn.execute("SELECT 1 FROM families WHERE name = ?", (family_override,)).fetchone():
        family = family_override
    else:
        family = guessed_family
    name = (name_override or "").strip() or guessed_name
    brand = (brand or "").strip() or None
    if brand is None:
        brand = conn.execute("SELECT active_brand FROM settings WHERE id = 1").fetchone()["active_brand"]

    dup = conn.execute("""
        SELECT number, hex_value FROM colors
        WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) AND LOWER(TRIM(brand)) = LOWER(TRIM(?))
        LIMIT 1
    """, (name, brand)).fetchone()
    if dup:
        if (dup["hex_value"] or "").upper() != hex_value:
            raise DuplicateName(dup["number"], name)
        added_to_project = None
        if save_to_project:
            project = core_projects.active_project(conn)
            if project and project["brand"] == brand:
                cur = conn.execute("INSERT OR IGNORE INTO project_colors (project_id, color_number, added_at) VALUES (?, ?, ?)",
                                   (project["id"], dup["number"], datetime.now().isoformat(timespec="seconds")))
                added_to_project = project["name"]
                if cur.rowcount:
                    core_colors.log_activity(conn, "color_added_to_project", f"{name} → {added_to_project}")
        return {"number": dup["number"], "name": name, "hex": hex_value, "already_existed": True,
                "added_to_basic": None, "added_to_project": added_to_project}

    number = core_colors.insert_color(conn, {"name": name, "brand": brand, "family": family, "hex_value": hex_value,
                                             "is_custom_mix": 1, "in_brand_library": 1})
    core_colors.log_activity(conn, "color_added", f"{name} ({brand})" if brand else name)
    added_to_basic, added_to_project = mixing.finish_saving_color(conn, number, name, medium, brand, save_to_project)
    return {"number": number, "name": name, "hex": hex_value, "added_to_basic": added_to_basic,
            "added_to_project": added_to_project}
