# rev 1.6
"""
colorbench/core/prediction.py

Qt migration step 4g. Prediction: given a target hex, find the recipe (up to
five library colors and their percentages) whose mix lands closest, without
Flask or Qt.

  * the search pool is the library members of the working Medium (Acrylic also
    matches never-set mediums) and Brand ("all" = any), only the Palette when
    asked, without custom/extracted colors when asked, minus the colors the
    person ruled out; every pool color is judged by its calibrated (mixable) value;
  * Edit mode: colors can be locked (always in the recipe, though their share
    may move) or excluded; a locked color is never filtered by Palette-only or
    brand, only by medium, because choosing it was deliberate;
  * a result is "Close" up to dE 2, "Fair" up to 5, else "Rough".
predict_recipe_for_hex (rev 1.1) is the quiet variant Palette Extraction and the
Color Wheel use: one best recipe for a hex, within one brand, never raising.
Every refusal raises PredictionError with the message to show. The search can
report progress and be cancelled (solver.SearchCancelled propagates).
"""

import re

from solver import MAX_INGREDIENTS, find_best_recipe, find_best_recipe_locked
from colorbench.core import palette as core_palette
from colorbench.core import mixing
from colorbench.core.mixing import MixError
from colorbench.core.library import effective_medium

GOOD_DELTA_E = 2
FAIR_DELTA_E = 5


class PredictionError(ValueError):
    """A search that cannot run; str(error) is the message to show."""


def normalise_target(text):
    """'#RRGGBB' upper case, or None if `text` is not a 6-digit hex."""
    text = (text or "").strip()
    if not re.fullmatch(r"#?[0-9A-Fa-f]{6}", text):
        return None
    return ("#" + text.lstrip("#")).upper()


def match_tier(delta_e):
    """(key, label) for how good a result is."""
    if delta_e <= GOOD_DELTA_E:
        return "good", "Close match"
    if delta_e <= FAIR_DELTA_E:
        return "fair", "Fair match"
    return "rough", "Rough match"


def _unique(values):
    out = []
    for v in values or []:
        n = (v or "").strip()
        if n and n not in out:
            out.append(n)
    return out


def suggest(conn, target_hex, medium="Acrylic", brand="all", basic_only=False, ignore_custom=False,
            locked=(), excluded=(), progress=None, cancelled=None, return_sources=False, target_lab=None):
    """Search for the closest recipe. Returns {"ingredients": [{number, name, brand,
    hex, percentage, custom, extracted}], "achieved_hex", "delta_e", "target_hex"}
    (and, with return_sources, also {number: the calibrated color used}).
    target_lab is for a reference color a hex cannot hold: the search and delta_e
    then use it, target_hex is only the nearest color to show, and the result carries it.
    Raises PredictionError."""
    target = normalise_target(target_hex)
    if target is None:
        raise PredictionError("That doesn't look like a 6-digit hex color -- try something like #A3512F.")
    medium = mixing.resolve_medium(medium)
    brand = (brand or "").strip() or "all"
    locked = _unique(locked)
    excluded = _unique(excluded)
    if locked and len(locked) > MAX_INGREDIENTS:
        raise PredictionError(f"You can lock at most {MAX_INGREDIENTS} colors -- "
                              f"a recipe can't hold more ingredients than that.")
    if set(locked) & set(excluded):
        raise PredictionError("A color can't be both kept and excluded at the same time -- "
                              "uncheck one of them and try again.")

    model = mixing.calibration_model(conn, ignore_custom)
    basic_only = core_palette.limit_to_palette(conn, basic_only, brand, medium, ignore_custom)
    where, params = ["in_brand_library = 1"], []
    if basic_only:
        where.append("is_basic = 1")
    if ignore_custom:
        where.append("(is_custom_mix IS NULL OR is_custom_mix = 0) AND (is_extracted IS NULL OR is_extracted = 0)")
    if medium.lower() == "acrylic":
        where.append("(medium = ? OR medium IS NULL)")
    else:
        where.append("medium = ?")
    params.append(medium)
    if brand.lower() != "all":
        where.append("brand = ?")
        params.append(brand)
    pool = [dict(r) for r in conn.execute("SELECT * FROM colors WHERE " + " AND ".join(where), params).fetchall()]
    if excluded:
        pool = [c for c in pool if c["number"] not in set(excluded)]
    pool = mixing.apply_calibration_to_pool(pool, model)

    locked_colors = []
    if locked:
        rows = conn.execute(f"SELECT * FROM colors WHERE number IN ({','.join('?' * len(locked))})", locked).fetchall()
        by_number = {r["number"]: dict(r) for r in rows}
        if any(n not in by_number for n in locked):
            raise PredictionError("One of the locked colors couldn't be found -- try Edit again.")
        if ignore_custom:      # the checkbox wins over an earlier keep
            locked = [n for n in locked if not (by_number[n]["is_custom_mix"] or by_number[n]["is_extracted"])]
            by_number = {n: by_number[n] for n in locked}
    if locked:
        wrong = [r for r in by_number.values() if effective_medium(r["medium"]).lower() != medium.lower()]
        if wrong:
            r = wrong[0]
            raise PredictionError(f"{r['name']} is {effective_medium(r['medium'])}, but this search is for "
                                  f"{medium} -- different media can't be mixed together. Unlock it and try again.")
        for r in by_number.values():
            refusal = mixing.brand_refusal(r["number"], r["name"], r["brand"], brand)
            if refusal:
                raise PredictionError(refusal)
        locked_colors = mixing.apply_calibration_to_pool([by_number[n] for n in locked], model)
        if cancelled is not None and cancelled():
            from solver import SearchCancelled
            raise SearchCancelled()
        result = find_best_recipe_locked(target, pool, locked_colors, target_lab=target_lab)
    else:
        result = find_best_recipe(target, pool, progress=progress, cancelled=cancelled, target_lab=target_lab)

    which = "your basic set" if basic_only else "the library"
    if result is None:
        if excluded and not locked:
            raise PredictionError(f"You've excluded every color left in {which} to search -- "
                                  f"try Edit again and un-exclude one.")
        raise PredictionError(f"There's nothing in {which} to search yet for the current "
                              f"Medium and Brand -- check Library's selection, or Settings "
                              f"if you meant to search the whole library.")
    result["target_hex"] = target
    if target_lab:
        result["target_lab"] = tuple(target_lab)
    if return_sources:
        sources = {c["number"]: c for c in pool}
        sources.update({c["number"]: c for c in locked_colors})
        return result, sources
    return result


# ----- Edit mode ---------------------------------------------------------------------------------
def substitute(ingredients, old_number, color):
    """The recipe with `old_number` swapped for `color` (same percentage). Returns
    (ingredients, new_number); the caller locks the new color and unlocks the old one."""
    out = []
    for ing in ingredients:
        if ing["number"] == old_number:
            ing = _ingredient_from(color, ing["percentage"])
        out.append(ing)
    return out


def with_added(ingredients, color):
    """The recipe with `color` added at 0% (the next Suggest fills in its share).
    Unchanged when the recipe is full or already has it."""
    if len(ingredients) >= MAX_INGREDIENTS or any(i["number"] == color["number"] for i in ingredients):
        return list(ingredients)
    return list(ingredients) + [_ingredient_from(color, 0)]


def _ingredient_from(color, percentage):
    return {"number": color["number"], "name": color["name"], "brand": color["brand"],
            "hex": color["hex_value"], "percentage": percentage,
            "custom": bool(color.get("is_custom_mix")), "extracted": bool(color.get("is_extracted"))}


def replacement_choices(conn, medium, brand, basic_only, exclude_numbers=(), text="", ignore_custom=True):
    """What Edit mode's picker offers: library colors of the Medium and Brand (the
    Palette only when asked), not already in the recipe, and without
    custom/extracted colors when Ignore Custom Colors is ticked."""
    skip = set(exclude_numbers)
    return [c for c in mixing.slot_choices(conn, medium, brand, basic_only=basic_only, ignore_custom=ignore_custom,
                                           text=text) if c["number"] not in skip]


def slots_for_saving(ingredients):
    """The (number, percentage) text pairs the Mixer's save path takes."""
    return [(i["number"], str(i["percentage"])) for i in ingredients]


def predict_recipe_for_hex(conn, target_hex, brand, ignore_custom, basic_only, medium="Acrylic", exclude_number=None):
    """The best recipe for a hex within one brand, resolved into ingredients but not saved.
    The pool is the brand's library colors of the medium (Acrylic also counts never-set mediums),
    only the Palette when asked, without custom/extracted colors when asked, and without
    exclude_number (a color cannot be an ingredient of itself); each pool color is judged by its
    calibrated value. Returns {"ok": True, "ingredients", "medium"} or {"ok": False, "error"}."""
    medium = mixing.resolve_medium(medium)
    basic_only = core_palette.limit_to_palette(conn, basic_only, brand, medium, ignore_custom, exclude_number)
    conditions = ["in_brand_library = 1"]
    # Only Acrylic also matches never-set mediums, as everywhere else; before rev 1.1 they were
    # pulled into every medium's pool and the recipe then failed to resolve.
    conditions.append("(medium = ? OR medium IS NULL)" if medium.lower() == "acrylic" else "medium = ?")
    params = [medium]
    if basic_only:
        conditions.append("is_basic = 1")
    if ignore_custom:
        conditions.append("(is_custom_mix IS NULL OR is_custom_mix = 0) AND (is_extracted IS NULL OR is_extracted = 0)")
    conditions.append("brand = ?")
    params.append(brand)
    if exclude_number is not None:
        conditions.append("number != ?")
        params.append(exclude_number)

    pool = [dict(r) for r in conn.execute(f"SELECT * FROM colors WHERE {' AND '.join(conditions)}", params).fetchall()]
    if not pool:
        return {"ok": False, "error": "no colors available in the current pool to predict from"}
    model = mixing.calibration_model(conn, ignore_custom)
    pool = mixing.apply_calibration_to_pool(pool, model)

    result = find_best_recipe(target_hex, pool)
    if not result or not result.get("ingredients"):
        return {"ok": False, "error": "solver found no usable recipe"}

    # Re-resolve through the Mixer's own path, as Accept does, so calibration applies the same way.
    slots = [(str(ing["number"]), str(ing["percentage"])) for ing in result["ingredients"][:MAX_INGREDIENTS]]
    try:
        ingredients, page_medium = mixing.slots_to_ingredients(conn, slots, medium, model=model)
    except MixError as exc:
        return {"ok": False, "error": str(exc)}
    if not ingredients:
        return {"ok": False, "error": "solver's own recipe couldn't be resolved back into ingredients"}
    return {"ok": True, "ingredients": ingredients, "medium": page_medium}
