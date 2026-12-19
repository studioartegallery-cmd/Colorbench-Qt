# rev 1.5
"""
colorbench/core/mixing.py

Qt migration step 4f. The Mixer's rules without Flask or Qt, moved out of
app.py (which keeps thin wrappers, so Prediction, Inspect, Extraction and the
tests use the one implementation):

  * which color value is MIXED for a color (a verified color's measured value,
    else the calibration estimate of its catalog value) -- the displayed and
    stored 'hex' is never touched;
  * Mixbox latent-space mixing of up to five slots, weights normalised so
    slots may add up to more or less than 100;
  * the mud check (chroma of the result, and a complementary pair of
    ingredients that likely causes it);
  * resolving slots (color number + percentage) into ingredients, one medium
    per mix;
  * previewing a mix, and saving it: a new Custom color (named, never
    colliding in its brand), a frozen recipe, the Palette if there is room,
    and optionally the open Project.
Slots are (number, percentage) pairs of text; blank or non-positive ones are
skipped. Problems raise MixError, whose text is shown as-is.
"""

import json
import math
from datetime import datetime

import mixbox

import color_guess
import mix_naming
from solver import delta_e, delta_e_to_lab
from colorbench.core import palette as core_palette
from colorbench.core import calibration as core_calibration
from colorbench.core import colors as core_colors
from colorbench.core import projects as core_projects
from colorbench.core.library import NUMBER_SORT_SQL, effective_medium
from colorbench.core.validation import finite_float

MAX_PLAUSIBLE_PENDING_MEASUREMENT = 35.0
MUD_CHROMA_STRONG = 12
MUD_CHROMA_CAUTION = 25
COMPLEMENT_INGREDIENT_CHROMA_MIN = 20
COMPLEMENT_HUE_MIN = 130
COMPLEMENT_PROPORTION_MIN_RATIO = 0.35
SLOT_COUNT = 5


class MixError(ValueError):
    """A mix that cannot be made or saved; str(error) is the message to show."""


# ----- which value is mixed --------------------------------------------------------------
def effective_hex(row, check_plausible=True):
    """The color value to MIX for a verified color.

    "Measured is truth": once a color is verified and Saved, hex_value IS the
    measured/edited value. But verified_at is stamped the moment a photo or
    colorimeter reading is taken, before Save; until then hex_value is still the
    catalog value and the reading sits in measured_hex. This returns measured_hex
    in exactly that window, and hex_value in every other case.

    check_plausible: a pending reading implausibly far from the catalog value is
    not trusted for mixing until saved. The calibration model passes False so its
    own outlier rejection decides.
    """
    keys = row.keys() if hasattr(row, "keys") else row
    hex_value = row["hex_value"]
    if ("measured_hex" in keys and "electronic_hex" in keys
            and row["verified_at"] and row["measured_hex"]
            and row["electronic_hex"] and hex_value == row["electronic_hex"]):
        if check_plausible:
            distance = math.dist(color_guess.hex_to_lab(row["measured_hex"]), color_guess.hex_to_lab(row["electronic_hex"]))
            if distance > MAX_PLAUSIBLE_PENDING_MEASUREMENT:
                return hex_value
        return row["measured_hex"]
    return hex_value


def calibration_model(conn, ignore_custom=True):
    """The calibration model built from the verified colors (see core.calibration). With `ignore_custom` (the
    Ignore Custom Colors checkbox) only catalog paints count; without it the person's own colors count too, except
    one whose expected value is the placeholder grey a new color gets when its name suggests nothing: nobody chose
    that grey, so a reading against it says nothing about the camera."""
    rows = conn.execute(
        "SELECT hex_value, measured_hex, electronic_hex, verified_at, "
        "electronic_lab_l, electronic_lab_a, electronic_lab_b, is_custom_mix, is_extracted "
        "FROM colors WHERE verified_at IS NOT NULL AND electronic_hex IS NOT NULL").fetchall()
    samples = []
    for row in rows:
        own = row["is_custom_mix"] or row["is_extracted"]
        if own and (ignore_custom or row["electronic_hex"].upper() == color_guess.FALLBACK_HEX):
            continue
        electronic = (row["electronic_lab_l"], row["electronic_lab_a"], row["electronic_lab_b"])
        if any(v is None for v in electronic):
            continue
        samples.append((electronic, color_guess.hex_to_lab(effective_hex(row, check_plausible=False))))
    return core_calibration.build_model(samples)


def apply_calibration(hex_value, model):
    """hex_value nudged by the model; unchanged when the model is inactive or the
    value is empty. A display-time estimate, never stored."""
    if not hex_value or not model.get("active"):
        return hex_value
    corrected = core_calibration.correct_lab(model, color_guess.hex_to_lab(hex_value))
    return color_guess.lab_to_hex(*corrected)


def apply_calibration_to_pool(colors, model):
    """Fresh dict copies of `colors` whose hex_value is what should be MIXED: a
    verified color's own effective value, else the calibration estimate. The
    inputs (and database rows) are never changed; the search only reads hex_value."""
    corrected = []
    for c in colors:
        c = dict(c)
        c["hex_value"] = effective_hex(c) if c.get("verified_at") else apply_calibration(c["hex_value"], model)
        corrected.append(c)
    return corrected


def guess_name(hex_value):
    """(name, family) a fresh mix of this hex would get. Touches no database."""
    family = color_guess.hex_to_family(hex_value)
    return mix_naming.generate_mix_name(hex_value, family), family


# ----- mixing ------------------------------------------------------------------------------
def hex_to_rgb(hex_value):
    hex_value = hex_value.lstrip("#")
    return tuple(int(hex_value[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#{:02X}{:02X}{:02X}".format(*[max(0, min(255, round(c))) for c in rgb])


def compute_mix(ingredients):
    """The mixed hex of ingredients ({hex or mix_hex, percentage}), by Mixbox
    latent-space mixing. Percentages are normalised, so 70 or 170 in total still
    mix in the right proportions. Mixes mix_hex when present, else hex."""
    total = sum(i["percentage"] for i in ingredients)
    if total <= 0:
        raise ValueError("no ingredients to mix")
    latent_mix = [0.0] * mixbox.LATENT_SIZE
    for ing in ingredients:
        weight = ing["percentage"] / total
        latent = mixbox.rgb_to_latent(hex_to_rgb(ing.get("mix_hex", ing["hex"])))
        for i in range(mixbox.LATENT_SIZE):
            latent_mix[i] += weight * latent[i]
    return rgb_to_hex(mixbox.latent_to_rgb(latent_mix))


def detect_complementary_pair(ingredients):
    """Two sufficiently saturated ingredients nearly opposite on the wheel in
    similar proportions (the pair with the largest combined percentage), or None."""
    enriched = []
    for ing in ingredients:
        L, C, h = color_guess.hex_to_lch(ing.get("mix_hex", ing["hex"]))
        if C >= COMPLEMENT_INGREDIENT_CHROMA_MIN:
            enriched.append({**ing, "chroma": C, "hue": h})
    best, best_weight = None, 0
    for i in range(len(enriched)):
        for j in range(i + 1, len(enriched)):
            a, b = enriched[i], enriched[j]
            hue_diff = abs(a["hue"] - b["hue"])
            hue_diff = min(hue_diff, 360 - hue_diff)
            if hue_diff < COMPLEMENT_HUE_MIN:
                continue
            bigger = max(a["percentage"], b["percentage"])
            smaller = min(a["percentage"], b["percentage"])
            if bigger == 0 or smaller / bigger < COMPLEMENT_PROPORTION_MIN_RATIO:
                continue
            weight = a["percentage"] + b["percentage"]
            if weight > best_weight:
                best, best_weight = (a, b), weight
    return best


def assess_mud(ingredients, result_hex):
    """{'level': 'none'|'caution'|'strong', 'chroma', 'message'}. Advisory only."""
    L, C, h = color_guess.hex_to_lch(result_hex)
    if C < MUD_CHROMA_STRONG:
        level, message = "strong", "This mix is deep into mud -- chroma has nearly collapsed."
    elif C < MUD_CHROMA_CAUTION:
        level, message = "caution", "Low chroma here -- is this the neutral you're after?"
    else:
        return {"level": "none", "chroma": round(C, 1), "message": None}
    pair = detect_complementary_pair(ingredients)
    if pair:
        a, b = pair
        message += (f" {a['name']} and {b['name']} sit nearly opposite on "
                    f"the wheel -- that's likely what's pulling it toward grey.")
    return {"level": level, "chroma": round(C, 1), "message": message}


# ----- slots ---------------------------------------------------------------------------------
def resolve_medium(page_medium):
    """A mix is always in one medium; missing or 'all' means Acrylic."""
    medium = (page_medium or "").strip() or "Acrylic"
    return "Acrylic" if medium.lower() == "all" else medium


def brand_refusal(number, name, color_brand, working_brand):
    """Why this paint cannot go in a mix of the working brand, or None. Brands are never mixed; no working brand
    (or "all") asks for no check."""
    working = (working_brand or "").strip()
    if not working or working.lower() == "all" or (color_brand or "").lower() == working.lower():
        return None
    return f"#{number} {name} is {color_brand or 'of no brand'}, not {working} -- brands are not mixed"


def slots_to_ingredients(conn, slots, page_medium, model=None, ignore_custom=True, brand=None):
    """Resolve (number, percentage) text pairs into ingredient dicts
    {number, name, brand, hex, mix_hex, percentage}. Skips a blank number, and a
    blank, unreadable or non-positive percentage. Raises MixError for a number
    that does not exist, is not of the mix's medium or is not of `brand`. Returns (ingredients, medium)."""
    medium = resolve_medium(page_medium)
    model = model if model is not None else calibration_model(conn, ignore_custom)
    ingredients = []
    for num_raw, pct_raw in list(slots)[:SLOT_COUNT]:
        number = (num_raw or "").strip()
        pct_raw = (pct_raw or "").strip()
        if not number:
            continue
        try:
            percentage = finite_float(pct_raw, 0, 100000) if pct_raw else 0
        except ValueError:
            continue
        if percentage <= 0:
            continue
        row = conn.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone()
        if row is None:
            raise MixError(f"no color numbered {number} in the library")
        row_medium = effective_medium(row["medium"])
        if row_medium.lower() != medium.lower():
            raise MixError(f"#{number} {row['name']} is {row_medium}, not {medium} -- can't mix different media together")
        refusal = brand_refusal(row["number"], row["name"], row["brand"], brand)
        if refusal:
            raise MixError(refusal)
        mix_hex = effective_hex(row) if row["verified_at"] else apply_calibration(row["hex_value"], model)
        ingredients.append({"number": row["number"], "name": row["name"], "brand": row["brand"],
                            "hex": row["hex_value"], "mix_hex": mix_hex, "percentage": percentage})
    return ingredients, medium


def preview_mix(conn, slots, page_medium, ignore_custom=True, brand=None):
    """Mix the slots without saving: {hex, name, family, ingredients}."""
    ingredients, _ = slots_to_ingredients(conn, slots, page_medium, ignore_custom=ignore_custom, brand=brand)
    if not ingredients:
        raise MixError("No slots filled in -- nothing to mix.")
    try:
        hex_value = compute_mix(ingredients)
    except ValueError as exc:
        raise MixError(str(exc)) from exc
    family = color_guess.hex_to_family(hex_value)
    L, C, h = color_guess.lab_to_lch(*color_guess.hex_to_lab(hex_value))
    return {"hex": hex_value, "name": mix_naming.generate_color_name(L, C, h, family),
            "family": family, "ingredients": ingredients}


def mud_check(conn, slots, page_medium, ignore_custom=True, brand=None):
    """The live mud check, or None when there is nothing sensible to check yet
    (empty slots, an unknown number): it runs on every change and never interrupts."""
    try:
        ingredients, _ = slots_to_ingredients(conn, slots, page_medium, ignore_custom=ignore_custom, brand=brand)
        if not ingredients:
            return None
        return assess_mud(ingredients, compute_mix(ingredients))
    except ValueError:
        return None


# ----- saving ----------------------------------------------------------------------------------
def finish_saving_color(conn, number, name, medium, brand, save_to_project):
    """After a new mix's color and recipe are inserted (same transaction): add it
    to the Palette if that medium has room, and, when asked, to the open Project
    if one is open under the same brand. Returns (added_to_basic, project_name or None)."""
    added_to_basic = core_colors.add_to_basic_set_if_room(conn, number, medium)
    added_to_project = None
    if save_to_project:
        project = core_projects.active_project(conn)
        if project and project["brand"] == brand:
            now = datetime.now().isoformat(timespec="seconds")
            conn.execute("INSERT OR IGNORE INTO project_colors (project_id, color_number, added_at) VALUES (?, ?, ?)",
                         (project["id"], number, now))
            added_to_project = project["name"]
            core_colors.log_activity(conn, "color_added_to_project", f"{name} → {added_to_project}")
    return added_to_basic, added_to_project


def save_recipe_card(conn, ingredients, medium, brand, target_hex=None, name_override=None,
                     family_override=None, save_to_project=False, target_color_number=None, target_lab=None):
    """Save a mix as a recipe card, inside the caller's transaction (no commit).

    Without target_color_number: a new Custom color (name from the family/LCh
    naming unless overridden; a name already used in this brand gets " 2", " 3"...),
    its frozen recipe (and target/achieved/deltaE when a target was given), the
    Palette if there is room, and optionally the open Project.
    With target_color_number: only a recipe row is attached to that existing color.
    Returns {"ok": True, number, name, hex, added_to_basic, added_to_project}
    (the last two None when attaching), or {"ok": False, "error"} for an unknown target."""
    hex_value = compute_mix(ingredients)
    target_achieved_hex = target_delta_e = None
    if target_hex:
        target_achieved_hex = hex_value
        target_delta_e = round(delta_e_to_lab(target_lab, hex_value) if target_lab
                               else delta_e(target_hex, hex_value), 1)

    if target_color_number is not None:
        existing = conn.execute("SELECT name FROM colors WHERE number = ?", (target_color_number,)).fetchone()
        if existing is None:
            return {"ok": False, "error": f"no color numbered {target_color_number} to attach this recipe to"}
        conn.execute(
            "INSERT INTO recipes (color_number, created_at, ingredients_json, target_hex, achieved_hex, delta_e) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (target_color_number, datetime.now().isoformat(timespec="seconds"), json.dumps(ingredients),
             target_hex, target_achieved_hex, target_delta_e))
        core_colors.log_activity(conn, "mix_saved", existing["name"])
        return {"ok": True, "number": target_color_number, "name": existing["name"], "hex": hex_value,
                "added_to_basic": None, "added_to_project": None}

    guessed_family = color_guess.hex_to_family(hex_value)
    family = guessed_family
    if family_override:
        valid = {r[0] for r in conn.execute("SELECT name FROM families")}
        family = family_override if family_override in valid else guessed_family
    if name_override:
        name = name_override
    else:
        L, C, h = color_guess.lab_to_lch(*color_guess.hex_to_lab(hex_value))
        name = mix_naming.generate_color_name(L, C, h, guessed_family)

    base_name, suffix = name, 2
    while conn.execute("SELECT 1 FROM colors WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) AND LOWER(TRIM(brand)) = LOWER(TRIM(?))",
                       (name, brand)).fetchone():
        name = f"{base_name} {suffix}"
        suffix += 1

    row = {"name": name, "brand": brand, "family": family, "hex_value": hex_value, "medium": medium,
           "is_custom_mix": 1, "in_brand_library": 1}
    new_number = core_colors.insert_color(conn, row)
    core_colors.log_activity(conn, "color_added", f"{name} ({brand})" if brand else name)
    conn.execute(
        "INSERT INTO recipes (color_number, created_at, ingredients_json, target_hex, achieved_hex, delta_e) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (new_number, datetime.now().isoformat(timespec="seconds"), json.dumps(ingredients),
         target_hex, target_achieved_hex, target_delta_e))
    core_colors.log_activity(conn, "mix_saved", name)
    added_to_basic, added_to_project = finish_saving_color(conn, new_number, name, medium, brand, save_to_project)
    return {"ok": True, "number": new_number, "name": name, "hex": hex_value,
            "added_to_basic": added_to_basic, "added_to_project": added_to_project}


def save_mix(conn, slots, page_medium, brand, name_override="", family_override="", target_hex=None,
             save_to_project=False, ignore_custom=True, target_lab=None):
    """Recompute the slots' mix (never trusting a displayed result) and save it
    as a recipe card. The caller commits. Raises MixError when nothing can be saved."""
    ingredients, medium = slots_to_ingredients(conn, slots, page_medium, ignore_custom=ignore_custom, brand=brand)
    if not ingredients:
        raise MixError("No slots filled in -- nothing to save.")
    result = save_recipe_card(conn, ingredients, medium, brand, target_hex=target_hex,
                              name_override=(name_override or "").strip(),
                              family_override=(family_override or "").strip().lower(),
                              save_to_project=save_to_project, target_lab=target_lab)
    if not result["ok"]:
        raise MixError(result["error"])
    return result


# ----- choosing colors for a slot ---------------------------------------------------------------
def colors_by_family(conn, family="all", medium="all", brand="all"):
    """Number and name of every color of a family (or all), medium and brand, in
    library number order -- what a slot's family stepper walks through. Acrylic
    also matches never-set mediums."""
    where, params = [], []
    family = (family or "all").strip().lower()
    medium = (medium or "all").strip()
    brand = (brand or "all").strip()
    if family and family != "all":
        where.append("family = ?")
        params.append(family)
    if medium and medium.lower() != "all":
        if medium.lower() == "acrylic":
            where.append("(medium = ? OR medium IS NULL)")
        else:
            where.append("medium = ?")
        params.append(medium)
    if brand and brand.lower() != "all":
        where.append("brand = ?")
        params.append(brand)
    sql = "SELECT number, name FROM colors" + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY " + NUMBER_SORT_SQL
    return [{"number": r["number"], "name": r["name"]} for r in conn.execute(sql, params)]


def slot_choices(conn, medium, brand, basic_only=False, ignore_custom=False, text=""):
    """Library colors a slot's picker offers: of this Medium and Brand, only the
    Palette when `basic_only`, without custom/extracted colors when
    `ignore_custom`, matching `text` in name, brand or number. Ordered by family
    then name. Each: number, name, brand, family, hex_value."""
    basic_only = core_palette.limit_to_palette(conn, basic_only, brand, medium, ignore_custom)
    rows = conn.execute(
        "SELECT number, name, brand, family, hex_value, medium, is_basic, is_custom_mix, is_extracted "
        "FROM colors WHERE in_brand_library = 1 ORDER BY family, name").fetchall()
    needle = (text or "").strip().lower()
    out = []
    for r in rows:
        if medium and medium != "All" and effective_medium(r["medium"]).lower() != medium.lower():
            continue
        if brand and brand != "All" and (r["brand"] or "").lower() != brand.lower():
            continue
        if basic_only and not r["is_basic"]:
            continue
        if ignore_custom and (r["is_custom_mix"] or r["is_extracted"]):
            continue
        if needle and needle not in r["name"].lower() and needle not in (r["brand"] or "").lower() \
                and needle not in str(r["number"]):
            continue
        out.append({k: r[k] for k in ("number", "name", "brand", "family", "hex_value")})
    return out
