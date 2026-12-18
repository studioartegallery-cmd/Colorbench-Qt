# rev 1.10
"""
solver.py

rev 1.9 (Qt migration, step 4g): find_best_recipe takes two optional callbacks,
progress(done, total) after each starting color and cancelled() checked before
each one (raising SearchCancelled), so the Prediction page can show a progress
bar and offer Cancel while the search runs on a background thread. Without
them nothing changes.

rev 1.8 (Qt migration, step 2e): the search is the same search, much faster.
The 21-step blend line that is evaluated for every candidate at every step
from every starting color is now computed for all candidates at once with
numpy (mixbox's own polynomial on arrays, the same 8-bit rounding, the same
Lab and CIEDE2000 formulas; the winner is recomputed with the scalar code).
A 785-color Acrylic pool went from minutes to about 6 seconds, a 116-color
pool from 10 s to 0.3 s. Tubes with an identical hex are one candidate (the
first in pool order), so a recipe no longer lists, say, Titanium White and
Transparent Mixing White as two ingredients. Displayed percentages now add up
to exactly 100.0 (largest remainder; they used to be rounded independently
and could total 100.1), and the reported color and delta E describe the
rounded recipe that is shown. Scalar helpers are cached.

Testing (labeled Prediction on screen -- see app.py rev 3.0) page's
reverse-mixing search: given a target color and a pool of candidate
library colors, finds which colors and what percentages come closest
to it.

This is compute_mix() in app.py run backwards. compute_mix() turns
known percentages into a color; find_best_recipe() turns a wanted
color into percentages -- and, since it isn't told which colors to
use either, it has to search for those too.

rev 1.7 change: both find_best_recipe() and find_best_recipe_locked()
now also carry is_extracted through to each ingredient, as "extracted"
-- same "read straight off the pool dict, already there from app.py's
SELECT * FROM colors" mechanism rev 1.6 already set up for "custom",
just for the new goal_palette_extraction.md column. Lets testing.html
show an Extracted badge on a suggested recipe row, parallel to Custom.

rev 1.6 changes:
  - Both find_best_recipe() and find_best_recipe_locked() now carry
    is_custom_mix through to each ingredient in the result, as
    "custom" -- read straight off the pool dict passed in (already
    there from app.py's "SELECT * FROM colors"), no query change
    needed here. Lets testing.html show the Custom badge on suggested
    recipe rows, same as every picker in the app already does.

rev 1.5 changes (Step 4 of 5):
  - MULTI_START_MAX_POOL is gone. find_best_recipe() used to try every
    color in the pool as a starting point only when the pool was 25
    colors or fewer (the basic set's own size), falling back to a
    single search from the closest color above that -- the full
    library was judged too expensive to search that thoroughly.
    Enrico's call, explicit: search thoroughness matters more than
    search speed, and he'd rather wait than get a result that quietly
    skipped a better combination. Multi-start now runs unconditionally,
    on however large the pool actually is.
  - This lands alongside app.py's own Step 4 change: the pool
    find_best_recipe() is handed is now filtered to one Medium AND one
    Brand (testing_suggest()) before it ever reaches this file, not
    just Medium as before. In practice this keeps most real pools
    smaller than "the whole library" already was, so the search stays
    fast even without the old cap -- but the cap's removal isn't
    conditional on that; it would have been removed either way.

rev 1.4 changes:
  - New find_best_recipe_locked(), for Edit mode on the Prediction
    page (app.py rev 3.5 notes): given a target, a pool, and a set of
    colors the person has chosen to keep by hand -- via lock
    checkboxes or the swatch picker -- it builds the locked colors
    into the mix first, forced in regardless of whether the greedy
    search would have picked them on its own, then completes the
    recipe with an ordinary greedy build over whatever's left. Their
    PERCENTAGE stays free to move during refinement; only their
    PRESENCE is fixed.
  - _trim_negligible() gained a protect parameter (a set of color
    numbers): the trim pass that drops slivers too small to measure
    out now leaves locked colors alone no matter how small their
    refined share, since the person chose them on purpose and a quiet
    drop would overrule that. Existing callers are unaffected --
    protect defaults to empty, same behaviour as before.
  - This was prompted by a real case: a target color built from a
    photographed mix of Primary Yellow and Titanium White came back,
    over the full library, with neither of those two in the
    suggested recipe at all -- not wrong, just a different valid
    combination the single-path search over 120+ colors happened to
    find first (see rev 1.2's notes on why the full library doesn't
    get the basic set's multi-start treatment). Locking lets Enrico
    supply the domain knowledge the search can't discover on its own.

rev 1.3 changes:
  - New public delta_e(hex1, hex2), a thin wrapper over the same
    _ciede2000 this file already uses internally. app.py's
    /inspect/accept needs the same yardstick -- how close a suggested
    recipe's mixbox result lands to a photo's measured color -- for
    the "close match" / "fair match" badge request 3.2's feedback
    asked photo-based cards to carry too, and duplicating CIEDE2000
    rather than exposing this one function would have been the
    real mistake.

rev 1.2 changes:
  - Multi-start search for small pools. Raised in review: does the
    search really check every possibility in the basic set, or does
    it commit to one path through it? Fair question -- every color in
    the pool does get looked at as a candidate at each step, but the
    old version only ever built one path, starting from whichever
    single color read closest and never reconsidering that choice.
    Checked with a stand-in 20-color palette: one target came out at
    delta E 5.5 the old way, an exact 0 once every color got a turn
    as the starting point and the best of the twenty paths won.
    MULTI_START_MAX_POOL (25 -- sized to the basic set's own cap, see
    app.py) is the line: at or under it, find_best_recipe() now tries
    every color as a start and keeps whichever path refines to the
    closest result; above it (the full library), that's no longer
    affordable -- one search there already costs what the basic set's
    twenty-five together do -- so it stays a single search from the
    closest color, same as rev 1.1.
  - _greedy_build() is the old single-path search, pulled out into its
    own function so find_best_recipe() can call it once or many times
    depending on which of the above applies.

rev 1.1 changes:
  - Delta E is now CIEDE2000, not the plain CIE76 rev 1.0 used. The
    two don't always agree: a case that came up in review (a recipe
    of Pyrrole Orange, Quinacridone Magenta and Yellow Ochre) had
    CIE76 calling one set of percentages worse and CIEDE2000 calling
    the very same change better. An exhaustive check of every
    possible split of those three paints confirmed CIEDE2000 had it
    right, so it's now the one and only yardstick this file uses,
    everywhere, not just in what gets reported at the end.
    _ciede2000() is the standard Sharma/Wu/Dalal formula, checked
    against the colormath library on two thousand random color pairs
    -- agreed to five decimal places -- so it carries the same
    accuracy without the dependency: colormath needs a compatibility
    patch to even run on current numpy (it calls numpy.asscalar,
    removed a few numpy versions back), a sign of an unmaintained
    package, not a rare edge case worth relying on.
  - New: find_best_recipe() now finishes with a local refinement pass
    (_refine_weights) over whatever ingredients the greedy search
    picked. The greedy build locks in each ingredient's relative
    share the instant it's added and never revisits it, which can
    leave real accuracy sitting on the table -- confirmed against an
    exhaustive search of a known case, where this refinement reached
    the same true-best answer the exhaustive search found, in about
    sixty tries and a few hundredths of a second. The technique --
    move a little percentage from one ingredient to another, keep it
    if it helps, repeat at finer and finer steps -- is the same idea
    behind a routine Enrico brought in for review; that version
    scored every trial against its own simplified stand-in for
    Mixbox, calibrated to agree at one known point. This scores every
    trial against the real Mixbox-mixed result instead, since the
    real one is no more expensive to call and needs no calibration to
    trust.
  - target_hex's Lab value is now converted once per search and
    threaded through, instead of every single one of the thousands of
    delta E checks along the way re-deriving it from scratch. CIEDE2000
    costs more arithmetic per call than CIE76 did; this keeps the
    whole search comfortably fast anyway.
  - The greedy search no longer stops the moment the mix-so-far
    crosses GOOD_ENOUGH_DELTA_E. It used to -- but CIEDE2000 often
    already reads "good enough" off a single ingredient, before ever
    trying a second one, which was silently blocking real, worthwhile
    improvement a cheap blend away (the Pyrrole Orange / Quinacridone
    Magenta / Yellow Ochre case above included: it was stopping at
    Pyrrole Orange alone, delta E 1.9, never trying the blend that
    reaches 1.4). It now keeps going as long as the next ingredient is
    genuinely worth its complexity -- see MIN_IMPROVEMENT -- and
    GOOD_ENOUGH_DELTA_E is left as what it was always meant to be: the
    line the Prediction page's own display uses to decide whether a
    result reads as good, nothing this file checks against itself.
  - New: _trim_negligible(), called after refinement, drops any
    ingredient the fine-grained refinement pass left at a sliver too
    small to actually measure out (under MIN_INGREDIENT_SHARE),
    re-normalizing and re-refining what remains. Without it, that
    pass would occasionally spend its last few adjustments chasing a
    fraction of a percent out of some ingredient purely because nudging
    it a little further genuinely did shave a hair off delta E, not
    because the result was a recipe anyone could really mix.

The search still builds the recipe one ingredient at a time (a
"matching pursuit"), not exhaustively: start from a given color, then
repeatedly test blending in each remaining candidate, at whatever
ratio actually lands closest to the target -- found with a small line
search, not assumed -- and keep whichever addition helps most, as
long as it's worth its added complexity. Stop once nothing left is
worth adding, or once MAX_INGREDIENTS is reached. Building one
ingredient at a time this way, instead of testing every possible
combination outright, costs only a few hundred blend evaluations per
starting point, which is what keeps trying every color in the pool as
its own starting point (see rev 1.5 -- this is no longer limited to
small pools) affordable even at real library size.
"""

import functools
import math

import mixbox
import numpy as np

from color_guess import hex_to_lab, _D65_WHITE

MAX_INGREDIENTS = 5
GOOD_ENOUGH_DELTA_E = 2.0
MIN_IMPROVEMENT = 0.1
MIN_INGREDIENT_SHARE = 0.02
_LINE_SEARCH_STEPS = 21
_REFINE_STEPS = (0.05, 0.02, 0.01, 0.005, 0.002, 0.001, 0.0005)


def _hex_to_rgb(hex_value):
    hex_value = hex_value.lstrip("#")
    return tuple(int(hex_value[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#{:02X}{:02X}{:02X}".format(*[max(0, min(255, round(c))) for c in rgb])


def delta_e_to_lab(target_lab, hex_value):
    """delta_e for a target known only as Lab (a reference color outside what a hex can hold)."""
    return _ciede2000(tuple(target_lab), hex_to_lab(hex_value))


def delta_e(hex1, hex2):
    """CIEDE2000 distance between two hex colors -- the public face of
    the same _ciede2000 this file already uses for its own search.
    Used by app.py wherever something outside this file needs the
    same yardstick (currently: /inspect/accept's match badge)."""
    return _ciede2000(hex_to_lab(hex1), hex_to_lab(hex2))


def _ciede2000(lab1, lab2):
    """CIEDE2000 distance between two already-converted (L, a, b)
    tuples -- the standard Sharma/Wu/Dalal reference formula. See the
    module docstring for how this was checked."""
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2

    C1 = math.hypot(a1, b1)
    C2 = math.hypot(a2, b2)
    Cbar = (C1 + C2) / 2.0

    G = 0.5 * (1 - math.sqrt(Cbar ** 7 / (Cbar ** 7 + 25 ** 7)))
    a1p = (1 + G) * a1
    a2p = (1 + G) * a2

    C1p = math.hypot(a1p, b1)
    C2p = math.hypot(a2p, b2)

    def hue(ap, b):
        if ap == 0 and b == 0:
            return 0.0
        h = math.degrees(math.atan2(b, ap))
        return h + 360 if h < 0 else h

    h1p = hue(a1p, b1)
    h2p = hue(a2p, b2)

    dLp = L2 - L1
    dCp = C2p - C1p

    if C1p * C2p == 0:
        dhp = 0.0
    else:
        diff = h2p - h1p
        if abs(diff) <= 180:
            dhp = diff
        elif diff > 180:
            dhp = diff - 360
        else:
            dhp = diff + 360
    dHp = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dhp) / 2)

    Lbarp = (L1 + L2) / 2.0
    Cbarp = (C1p + C2p) / 2.0

    if C1p * C2p == 0:
        hbarp = h1p + h2p
    else:
        diff = abs(h1p - h2p)
        s = h1p + h2p
        if diff <= 180:
            hbarp = s / 2
        elif s < 360:
            hbarp = (s + 360) / 2
        else:
            hbarp = (s - 360) / 2

    T = (1 - 0.17 * math.cos(math.radians(hbarp - 30))
           + 0.24 * math.cos(math.radians(2 * hbarp))
           + 0.32 * math.cos(math.radians(3 * hbarp + 6))
           - 0.20 * math.cos(math.radians(4 * hbarp - 63)))

    d_theta = 30 * math.exp(-(((hbarp - 275) / 25) ** 2))
    Rc = 2 * math.sqrt(Cbarp ** 7 / (Cbarp ** 7 + 25 ** 7))
    Sl = 1 + (0.015 * (Lbarp - 50) ** 2) / math.sqrt(20 + (Lbarp - 50) ** 2)
    Sc = 1 + 0.045 * Cbarp
    Sh = 1 + 0.015 * Cbarp * T
    Rt = -math.sin(math.radians(2 * d_theta)) * Rc

    return math.sqrt(
        (dLp / Sl) ** 2
        + (dCp / Sc) ** 2
        + (dHp / Sh) ** 2
        + Rt * (dCp / Sc) * (dHp / Sh)
    )


def _delta_e(hex_a, hex_b):
    """CIEDE2000 distance between two hex colors. Convenience wrapper
    for the odd one-off call; the search's hot loops below call
    _ciede2000() directly on pre-converted Lab tuples instead, so the
    target's own Lab value isn't re-derived thousands of times over
    the course of one search."""
    return _ciede2000(hex_to_lab(hex_a), hex_to_lab(hex_b))


@functools.lru_cache(maxsize=65536)
def _latent(hex_value):
    """Mixbox latent vector of a hex color (cached: the lookup is costly and
    the same few hundred colors are mixed millions of times in one search)."""
    return tuple(mixbox.rgb_to_latent(_hex_to_rgb(hex_value)))


@functools.lru_cache(maxsize=65536)
def _lab(hex_value):
    return hex_to_lab(hex_value)


def _mix_hex(hexes, weights):
    """The real Mixbox result of mixing several fixed colors at fixed
    weights, which must already sum to 1."""
    latent_mix = [0.0] * mixbox.LATENT_SIZE
    for h, w in zip(hexes, weights):
        latent = _latent(h)
        for i in range(mixbox.LATENT_SIZE):
            latent_mix[i] += w * latent[i]
    return _rgb_to_hex(mixbox.latent_to_rgb(latent_mix))


def _blend(hex_a, hex_b, t):
    """Mixbox's own latent-space blend of two colors: t=0 is pure a,
    t=1 is pure b."""
    return _mix_hex([hex_a, hex_b], [1 - t, t])


def _best_blend_ratio(hex_a, hex_b, target_lab, steps=_LINE_SEARCH_STEPS):
    """The ratio t (0..1) that gets closest to target_lab when
    blending hex_a (t=0) with hex_b (t=1), found by a fine grid search
    over the whole 0..1 line. A plain search, not a shortcut -- but
    cheap, since one blend-and-compare is a handful of arithmetic, and
    reliable, since delta E along a two-color mixing line doesn't
    swing back and forth in practice."""
    best_t = 0.0
    best_de = _ciede2000(target_lab, _lab(hex_a))
    best_hex = hex_a
    for i in range(1, steps):
        t = i / (steps - 1)
        mixed_hex = _blend(hex_a, hex_b, t)
        de = _ciede2000(target_lab, _lab(mixed_hex))
        if de < best_de:
            best_t, best_de, best_hex = t, de, mixed_hex
    return best_t, best_de, best_hex


# ---------------------------------------------------------------------
# Vectorized line search (rev 1.8)
# ---------------------------------------------------------------------
# _best_blend_ratio() above mixes two colors at 21 ratios and measures each.
# The greedy search calls it once per candidate per step per starting color --
# N x N x 21 mixes for a pool of N, which took minutes at library size. The
# batch version below does the same arithmetic for every candidate at once
# with numpy. It is not an approximation: mixbox's own polynomial is applied
# to arrays (plain IEEE arithmetic, same order), the result is rounded to
# 8-bit RGB exactly like _rgb_to_hex, and the Lab/CIEDE2000 formulas are the
# scalar ones written over arrays. Whatever it picks is then recomputed with
# the scalar code, so the returned numbers are the scalar ones.

_T_GRID = np.array([i / (_LINE_SEARCH_STEPS - 1) for i in range(1, _LINE_SEARCH_STEPS)])
_LINEAR = np.array([
    (c / 255.0) / 12.92 if (c / 255.0) <= 0.04045 else (((c / 255.0) + 0.055) / 1.055) ** 2.4
    for c in range(256)
])
_WHITE = np.array(_D65_WHITE, dtype=float)


def _rgb_array_to_lab(rgb):
    """(..., 3) integer RGB -> (..., 3) Lab; the scalar hex_to_lab() formula."""
    lin = _LINEAR[rgb]
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    X = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) * 100
    Y = (r * 0.2126729 + g * 0.7151522 + b * 0.0721750) * 100
    Z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) * 100
    t = np.stack([X / _WHITE[0], Y / _WHITE[1], Z / _WHITE[2]], axis=-1)
    f = np.where(t > 0.008856, np.power(np.maximum(t, 0.0), 1 / 3), 7.787 * t + 16 / 116)
    fx, fy, fz = f[..., 0], f[..., 1], f[..., 2]
    return np.stack([116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)], axis=-1)


def _ciede2000_array(lab1, lab2):
    """_ciede2000 for one reference Lab (3,) against an array of Labs (..., 3)."""
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    C1 = math.hypot(a1, b1)
    C2 = np.hypot(a2, b2)
    Cbar = (C1 + C2) / 2.0
    G = 0.5 * (1 - np.sqrt(Cbar ** 7 / (Cbar ** 7 + 25 ** 7)))
    a1p = (1 + G) * a1
    a2p = (1 + G) * a2
    C1p = np.hypot(a1p, b1)
    C2p = np.hypot(a2p, b2)

    def hue(ap, b):
        h = np.degrees(np.arctan2(b, ap))
        h = np.where(h < 0, h + 360, h)
        return np.where((ap == 0) & (b == 0), 0.0, h)

    h1p = hue(a1p, b1)
    h2p = hue(a2p, b2)
    dLp = L2 - L1
    dCp = C2p - C1p
    zero = (C1p * C2p) == 0
    diff = h2p - h1p
    dhp = np.where(np.abs(diff) <= 180, diff, np.where(diff > 180, diff - 360, diff + 360))
    dhp = np.where(zero, 0.0, dhp)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dhp) / 2)
    Lbarp = (L1 + L2) / 2.0
    Cbarp = (C1p + C2p) / 2.0
    absdiff = np.abs(h1p - h2p)
    ssum = h1p + h2p
    hbarp = np.where(absdiff <= 180, ssum / 2,
                     np.where(ssum < 360, (ssum + 360) / 2, (ssum - 360) / 2))
    hbarp = np.where(zero, ssum, hbarp)
    T = (1 - 0.17 * np.cos(np.radians(hbarp - 30))
           + 0.24 * np.cos(np.radians(2 * hbarp))
           + 0.32 * np.cos(np.radians(3 * hbarp + 6))
           - 0.20 * np.cos(np.radians(4 * hbarp - 63)))
    d_theta = 30 * np.exp(-(((hbarp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbarp ** 7 / (Cbarp ** 7 + 25 ** 7))
    Sl = 1 + (0.015 * (Lbarp - 50) ** 2) / np.sqrt(20 + (Lbarp - 50) ** 2)
    Sc = 1 + 0.045 * Cbarp
    Sh = 1 + 0.015 * Cbarp * T
    Rt = -np.sin(np.radians(2 * d_theta)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


def _latent_matrix(hexes):
    return np.array([_latent(h) for h in hexes], dtype=float).reshape(len(hexes), mixbox.LATENT_SIZE)


def _best_blend_ratios(current_hex, candidate_latents, target_lab):
    """For every candidate (rows of candidate_latents), the smallest CIEDE2000
    along the 21-step line from current_hex toward it. Returns an array (M,)."""
    la = np.array(_latent(current_hex), dtype=float)
    t = _T_GRID[None, :, None]
    lat = (1 - t) * la + t * candidate_latents[:, None, :]            # (M, 20, 7)
    rgb = mixbox._eval_polynomial(lat[..., 0], lat[..., 1], lat[..., 2], lat[..., 3])
    out = np.stack([np.clip(rgb[i] + lat[..., 4 + i], 0.0, 1.0) for i in range(3)], axis=-1)
    ints = np.rint(out * 255.0).astype(np.int64)
    de = _ciede2000_array(target_lab, _rgb_array_to_lab(ints))        # (M, 20)
    return de.min(axis=1)


def _dedupe_by_hex(colors):
    """First occurrence of each distinct hex, in order. Two tubes with the same
    hex are the same candidate to the search (and ties always went to the
    earlier one), so the rest only cost time."""
    seen, kept = set(), []
    for c in colors:
        if c["hex_value"] not in seen:
            seen.add(c["hex_value"])
            kept.append(c)
    return kept


def _pick_candidate(current_hex, current_de, candidates, candidate_latents, target_lab, min_improvement):
    """The candidate to add next: (candidate, t, de, hex), or None when nothing
    improves the match by at least min_improvement."""
    if not candidates:
        return None
    per_candidate = _best_blend_ratios(current_hex, candidate_latents, target_lab)
    index = int(np.argmin(per_candidate))                 # first of equals, like the scalar loop
    candidate = candidates[index]
    t, de, hexr = _best_blend_ratio(current_hex, candidate["hex_value"], target_lab)
    if (current_de - de) < min_improvement:
        return None
    return candidate, t, de, hexr


def _round_percentages(weights):
    """Percentages with one decimal that add up to exactly 100.0 (largest
    remainder), so the recipe shown is a recipe that can be mixed as shown."""
    total = sum(weights)
    units = [w / total * 1000.0 for w in weights]
    floors = [int(math.floor(u)) for u in units]
    short = 1000 - sum(floors)
    order = sorted(range(len(units)), key=lambda i: (-(units[i] - floors[i]), i))
    for i in order[:short]:
        floors[i] += 1
    return [f / 10.0 for f in floors]


def _finalize(chosen, weights, target_lab):
    """Ingredients, achieved color and delta E for a finished search. The
    achieved color and delta E describe the ROUNDED percentages that are
    displayed, not the unrounded ones the search ended on."""
    percentages = _round_percentages(weights)
    hexes = [c["hex_value"] for c in chosen]
    achieved_hex = _mix_hex(hexes, [p / 100.0 for p in percentages])
    de = _ciede2000(target_lab, _lab(achieved_hex))
    ingredients = [
        {
            "number": c["number"],
            "name": c["name"],
            "brand": c["brand"],
            "hex": c["hex_value"],
            "percentage": p,
            "custom": bool(c.get("is_custom_mix")),
            "extracted": bool(c.get("is_extracted")),
        }
        for c, p in zip(chosen, percentages)
    ]
    ingredients.sort(key=lambda i: -i["percentage"])
    return {"ingredients": ingredients, "achieved_hex": achieved_hex, "delta_e": round(de, 1)}


def _refine_weights(hexes, weights, target_lab, steps=_REFINE_STEPS):
    """
    A local polish pass over the recipe the greedy search just built:
    once the ingredients are chosen, is there a better SPLIT of the
    same percentages? See the module docstring's rev 1.1 note for
    where this idea came from and how it was checked.

    Tries moving a little percentage from one ingredient to another,
    keeps it only if it genuinely helps, and repeats at finer and
    finer steps until nothing helps anymore.
    """
    weights = list(weights)
    if len(weights) < 2:
        return weights, _ciede2000(target_lab, _lab(_mix_hex(hexes, weights)))

    best_de = _ciede2000(target_lab, _lab(_mix_hex(hexes, weights)))
    for step in steps:
        improved = True
        while improved:
            improved = False
            for i in range(len(weights)):
                for j in range(len(weights)):
                    if i == j or weights[i] < step:
                        continue
                    candidate = list(weights)
                    candidate[i] -= step
                    candidate[j] += step
                    de = _ciede2000(target_lab, _lab(_mix_hex(hexes, candidate)))
                    if de < best_de - 1e-9:
                        weights = candidate
                        best_de = de
                        improved = True
    return weights, best_de


def _trim_negligible(chosen, weights, target_lab, protect=frozenset()):
    """
    Drops any ingredient whose refined share is too small to actually
    measure out by hand, then re-normalizes and re-refines what's
    left. Without this, the fine-grained refinement above will
    sometimes spend its last few adjustments chasing a sliver of a
    percent out of some ingredient purely because the arithmetic
    allows it -- technically a smaller delta E, not a recipe anyone
    could really mix. MIN_INGREDIENT_SHARE is the cutoff below which
    that's happening rather than a genuine, useful accent color.

    chosen: the color rows the greedy search picked (kept alongside
    weights, index for index, so name/brand/number stay attached to
    the right share as entries get dropped).

    protect: color numbers that must never be dropped no matter how
    small their share ends up -- Edit mode's locked ingredients (see
    find_best_recipe_locked). The person chose those on purpose; a
    trim pass silently removing one because refinement gave it 1%
    would be quietly overruling that choice.
    """
    chosen = list(chosen)
    weights = list(weights)
    while len(weights) > 1:
        droppable = [i for i in range(len(weights)) if chosen[i]["number"] not in protect]
        if not droppable:
            break
        smallest = min(droppable, key=lambda i: weights[i])
        if weights[smallest] >= MIN_INGREDIENT_SHARE:
            break
        del chosen[smallest]
        del weights[smallest]
        total = sum(weights)
        weights = [w / total for w in weights]
        hexes = [c["hex_value"] for c in chosen]
        weights, _ = _refine_weights(hexes, weights, target_lab)
    hexes = [c["hex_value"] for c in chosen]
    de = _ciede2000(target_lab, _lab(_mix_hex(hexes, weights)))
    return chosen, weights, de


def _greedy_build(start_color, pool, target_lab, max_ingredients=MAX_INGREDIENTS,
                   min_improvement=MIN_IMPROVEMENT):
    """
    One greedy build, starting from start_color: repeatedly test
    blending in each remaining pool color, keep whichever addition
    helps most, stop once nothing left is worth its added complexity
    or max_ingredients is reached. Unrefined, untrimmed -- just the
    raw path from this one starting point.

    Returns (chosen, weights, delta_e).
    """
    start_hex = start_color["hex_value"]
    remaining = [c for c in _dedupe_by_hex(pool) if c["hex_value"] != start_hex]
    latents = _latent_matrix([c["hex_value"] for c in remaining])
    chosen = [start_color]
    weights = [1.0]
    current_hex = start_hex
    current_de = _ciede2000(target_lab, _lab(current_hex))

    while remaining and len(chosen) < max_ingredients:
        picked = _pick_candidate(current_hex, current_de, remaining, latents, target_lab, min_improvement)
        if picked is None:
            break
        best_candidate, best_t, best_de, best_hex = picked

        # best_t is the new ingredient's own share; everything chosen
        # before it keeps its *relative* proportions but is scaled
        # down by (1 - best_t) to make room for it -- exactly what
        # "blend the mix so far with one more color" means in
        # percentage terms.
        weights = [w * (1 - best_t) for w in weights] + [best_t]
        chosen.append(best_candidate)
        keep = [i for i, c in enumerate(remaining) if c is not best_candidate]
        remaining = [remaining[i] for i in keep]
        latents = latents[keep]
        current_hex = best_hex
        current_de = best_de

    return chosen, weights, current_de


class SearchCancelled(Exception):
    """Raised by find_best_recipe when its cancelled() callback says stop."""


def find_best_recipe(target_hex, pool, max_ingredients=MAX_INGREDIENTS,
                      min_improvement=MIN_IMPROVEMENT, progress=None, cancelled=None, target_lab=None):
    """
    pool: list of color rows (dicts with at least number/name/brand/
    hex_value) -- the candidates the search may draw from. Either the
    basic set or the whole library, decided by the caller.

    The greedy search keeps adding ingredients only while doing so is
    genuinely worth it -- each addition has to improve delta E by at
    least min_improvement, not merely by some positive amount, so a
    fifth ingredient never gets added just to shave off a hundredth of
    a point. GOOD_ENOUGH_DELTA_E (2.0) isn't used here at all; it's
    the separate question of whether the *result* this returns reads
    as a good match, which is for the caller (and the Prediction page)
    to judge, not a reason to stop searching partway through.

    Every color in the pool gets a turn as the search's starting
    point, not just the closest one, and whichever path ends up
    closest wins (see the Step 4 note below for why this is
    unconditional now). A single greedy path can genuinely miss a
    better combination that only a different opening color would have
    led to -- confirmed with a stand-in 20-color palette where one
    target came out at delta E 5.5 starting from the obvious color and
    an exact 0 starting from a different one entirely.

    Step 4 of 5. This used to stop at MULTI_START_MAX_POOL (25 colors)
    and fall back to a single search from the closest color above that
    -- the full library was considered too large to afford trying
    every start. Enrico's call: search thoroughness matters more than
    search speed here, and he'd rather wait than get a result that
    quietly skipped better combinations. So multi-start now runs
    unconditionally, on however many colors the pool actually holds --
    which, now that the pool itself is filtered down to one Medium and
    Brand before it ever reaches this function (app.py's
    testing_suggest()), is usually a good deal smaller than "the whole
    library" was before that filtering existed anyway.

    Returns {"ingredients": [...], "achieved_hex": ..., "delta_e": ...}
    -- ingredients each carry number/name/brand/hex/percentage, sorted
    largest share first, delta_e is CIEDE2000. Returns None if the
    pool is empty.
    """
    if not pool:
        return None

    target_lab = tuple(target_lab) if target_lab else hex_to_lab(target_hex)

    best = None
    starts = _dedupe_by_hex(pool)
    for done, start in enumerate(starts):
        if cancelled is not None and cancelled():
            raise SearchCancelled()
        if progress is not None:
            progress(done, len(starts))
        raw_chosen, raw_weights, _ = _greedy_build(
            start, pool, target_lab, max_ingredients, min_improvement)
        hexes = [c["hex_value"] for c in raw_chosen]
        refined_weights, refined_de = _refine_weights(hexes, raw_weights, target_lab)
        if best is None or refined_de < best[2]:
            best = (raw_chosen, refined_weights, refined_de)
    chosen, weights, current_de = best

    # Then drop anything refinement left as a sliver too small to
    # actually mix, re-refining whatever's left each time.
    chosen, weights, current_de = _trim_negligible(chosen, weights, target_lab)

    return _finalize(chosen, weights, target_lab)


def find_best_recipe_locked(target_hex, pool, locked_colors, max_ingredients=MAX_INGREDIENTS,
                             min_improvement=MIN_IMPROVEMENT, target_lab=None):
    """
    The same search as find_best_recipe, for Edit mode on the
    Prediction page: locked_colors are colors the person has decided
    must be part of the final recipe -- checked in Edit mode, or
    substituted in through the swatch picker (which locks whatever it
    substitutes automatically). The search fills in whatever's left up
    to max_ingredients from pool, exactly as it would have on its own.

    Locked colors go in no matter what -- unlike the ordinary greedy
    build, which only adds a color if it genuinely helps, these are
    forced, because the person chose them on purpose, not because the
    math likes them. What refinement (_refine_weights) is still free
    to do is move PERCENTAGE between every ingredient, locked or not --
    only their presence is fixed, not their share. And _trim_negligible
    is told never to drop a locked color, even if its refined share
    lands under MIN_INGREDIENT_SHARE, for the same reason.

    pool is whatever the caller already filtered for basic-set-only /
    include-mixed -- locked_colors does not need to be a subset of it;
    a color can be locked in and searched around even if the pool
    itself wouldn't have offered it, since locking is a deliberate,
    separate choice from what the *automatic* part of the search may
    pick from.

    Returns the same shape as find_best_recipe. Returns None if
    locked_colors is empty (nothing to lock -- the caller should use
    find_best_recipe instead) or holds more colors than max_ingredients
    allows (a recipe can't hold more ingredients than that).
    """
    if not locked_colors or len(locked_colors) > max_ingredients:
        return None

    target_lab = tuple(target_lab) if target_lab else hex_to_lab(target_hex)
    locked_numbers = {c["number"] for c in locked_colors}

    # Build the locked colors into one running mix first, one at a
    # time, the same _best_blend_ratio machinery the ordinary greedy
    # build uses to add a color -- but forced, not competitive: every
    # locked color goes in regardless of whether it individually
    # helps, since the person chose it on purpose. The first locked
    # color seeds the mix; each further one blends in at whatever
    # ratio lands closest to the target against the mix so far.
    chosen = [locked_colors[0]]
    weights = [1.0]
    current_hex = locked_colors[0]["hex_value"]
    for color in locked_colors[1:]:
        t, _, blended_hex = _best_blend_ratio(current_hex, color["hex_value"], target_lab)
        weights = [w * (1 - t) for w in weights] + [t]
        chosen.append(color)
        current_hex = blended_hex
    current_de = _ciede2000(target_lab, _lab(current_hex))

    # From there, continue exactly like an ordinary greedy build,
    # adding further (non-locked) candidates from the pool while doing
    # so is genuinely worth it -- same stopping rule _greedy_build
    # uses, just inlined here since it starts from more than one
    # color, which _greedy_build isn't shaped for.
    remaining = _dedupe_by_hex([c for c in pool if c["number"] not in locked_numbers])
    latents = _latent_matrix([c["hex_value"] for c in remaining])
    while remaining and len(chosen) < max_ingredients:
        picked = _pick_candidate(current_hex, current_de, remaining, latents, target_lab, min_improvement)
        if picked is None:
            break
        best_candidate, best_t, best_de, best_hex = picked

        weights = [w * (1 - best_t) for w in weights] + [best_t]
        chosen.append(best_candidate)
        keep = [i for i, c in enumerate(remaining) if c is not best_candidate]
        remaining = [remaining[i] for i in keep]
        latents = latents[keep]
        current_hex = best_hex
        current_de = best_de

    hexes = [c["hex_value"] for c in chosen]
    weights, current_de = _refine_weights(hexes, weights, target_lab)

    chosen, weights, current_de = _trim_negligible(chosen, weights, target_lab, protect=locked_numbers)
    return _finalize(chosen, weights, target_lab)
