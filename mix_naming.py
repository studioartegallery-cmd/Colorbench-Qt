# rev 2.2
"""
mix_naming.py

rev 2.2: Project rename, ColorAtlas -> ColorBench, per goal_rename_
coloratlas_to_colorbench.md -- the module-docstring reference to the
database file now says colorbench.db. No other trace of the old name
here.

rev 2.1: hue-bias naming format, per goal_naming_mix_card_exit.md item
1. The "-ish" adjective form (Reddish, Bluish, Violetish, ...) is gone
-- _HUE_ADJECTIVE removed entirely. _hue_bias_word() now returns the
neighbor family's plain singular name instead (via the existing
_FAMILY_SINGULAR table), and generate_color_name() appends it as an
explicit "– {Neighbor} Shade" suffix rather than inserting an adjective
in front of the family word. "Light Violetish Blue" is now "Light Blue
– Violet Shade"; "Dark Reddish Orange" is now "Dark Orange – Red
Shade". Which neighbor fires, and when (the outer-third-of-the-hue-
slice rule below), is completely unchanged -- this is a formatting
change to the hue-bias axis only. The neutral fallback, the mutedness
axis, the lightness bands, and every chroma cutoff are all untouched.

rev 2.0: full rewrite for goal_standardized_color_naming.md, replacing
the old HSL-derived "Pale Vivid Blue"-style naming with a real
hue/lightness/mutedness/bias system built on LCh (the same L*, chroma,
hue-angle space the mud detector already trusts, per hex_to_lch() in
color_guess.py) instead of HSL. HSL's saturation and lightness stack
oddly across hues (mid-lightness HSL blue and mid-lightness HSL yellow
don't read as equally "light" at all), which is exactly what produced
the old vague, inconsistent names this replaces.

generate_color_name(L, C, h, family) is the new core: it takes LCh
directly (callers get it from hex_to_lch()/lab_to_lch() in
color_guess.py -- this module does no color-space math of its own) plus
the family already decided by hex_to_family() elsewhere. Composed from:

    Neutral fallback -- White / Grey / Dark Grey / Black, only when
        chroma is low enough (C < NEUTRAL_CHROMA_MAX) that no hue reads
        as meaningful at all. A genuine last resort: the whole system
        is biased toward keeping a color's hue visible, not toward
        collapsing it to grey.
    Mutedness axis (alternative to lightness, C < MUTED_CHROMA_MAX) --
        Soft / Muted / Very Muted + family. Never combined with a
        lightness or hue-bias word -- a desaturated color's exact
        lightness or hue lean isn't the useful signal once chroma is
        this low, its desaturation is.
    Lightness axis (otherwise) -- one of 7 bands (Extremely Dark ...
        Extremely Light), per-family band edges (see _FAMILY_LIGHTNESS_
        BANDS) since the same L* number reads completely differently
        depending on family (a yellow at L=85 is a strong mid-tone; a
        blue at L=85 is already quite pale).
    Hue bias -- an optional neighbor-leaning word ("Bluish Green",
        "Reddish Orange") when a color sits in the outer third of its
        own family's hue slice on the color wheel, closer to a
        neighboring family's center than its own. This is also how
        magenta and cyan (neither a family of its own) get named: a
        true magenta comes out "Reddish Violet" or "Violetish Red"
        depending which side of the Red/Violet boundary it's actually
        nearer; a true cyan comes out "Bluish Green" or "Greenish
        Blue." Only applies to the six hue-wheel families (reds,
        oranges, yellows, greens, blues, violets) -- whites/greys/
        blacks/browns aren't hue-slot classifications to begin with
        (browns share oranges' hue range but are split out by
        lightness/saturation, not hue), so they never get a bias word.

Band edges and chroma cutoffs below were tuned against two real
sources, not guessed: every entry in golden_data.py's GOLDEN_HEAVY_BODY
(manufacturer-measured L*a*b*, mostly full-strength pigments -- good
for the lightness ladder and the hue-wheel boundaries, useless for
mutedness since these are almost all high-chroma) and every already-
persisted row in extraction_swatches (colorbench.db) with a real Lab
value (99 rows at tuning time -- genuine photo-derived, often muted or
near-neutral colors, exactly the population the mutedness/neutral
cutoffs need). See goal_standardized_color_naming.md's own testing
section for the specific numbers this was checked against.

generate_mix_name(hex_value, family) is kept as a thin backward-
compatible wrapper -- harmony_add_theoretical(), mix_preview(),
guess_name(), and inspect_accept() in app.py all still call it with the
old (hex, family) signature and were out of scope for this goal's
Step 3 call-site list, so removing it outright would break them.
"""

from color_guess import hex_to_lab, lab_to_lch

_FAMILY_SINGULAR = {
    "whites": "White",
    "yellows": "Yellow",
    "oranges": "Orange",
    "reds": "Red",
    "violets": "Violet",
    "blues": "Blue",
    "greens": "Green",
    "browns": "Brown",
    "greys": "Grey",
    "blacks": "Black",
}

# ---------------------------------------------------------------------
# Neutral fallback / mutedness chroma cutoffs
# ---------------------------------------------------------------------
# Tuned against extraction_swatches' real Lab spread (see module
# docstring): only one genuinely neutral swatch (a near-white
# background, C=0.4) sat below 8; the next real cluster (muted/near-
# black photo colors -- dark blues, browns, violets, blacks) ran
# roughly C=8-14; everything above 15 was unambiguously chromatic. Both
# starting-point numbers from the goal held up as-is.
NEUTRAL_CHROMA_MAX = 8
MUTED_CHROMA_MAX = 15

# ---------------------------------------------------------------------
# Lightness axis -- 7 per-family bands
# ---------------------------------------------------------------------
# Each family maps to 6 ascending upper bounds on L (0-100), splitting
# it into the 7 named bands below. Tuned against GOLDEN_HEAVY_BODY:
# checked that Titanium White (L=98.2) lands Extremely Light, that
# Carbon Black/Mars Black/Bone Black (L=23-26, essentially zero chroma
# so they actually resolve through the neutral fallback as "Black,"
# not this ladder -- see generate_color_name) sit at the very bottom of
# it regardless, and that no family's real pigment spread collapsed
# into one or two bands while another spread across all seven. Notably
# confirms the goal's own worked example: Primary Yellow (L=84.7) lands
# "Medium" under the yellows bands below (a strong mid-tone, as
# expected), while Light Phthalo Blue (L=82.8) lands "Extremely Light"
# under the blues bands (blues top out well before yellows do).
_LIGHTNESS_LABELS = [
    "Extremely Dark", "Very Dark", "Dark", "Medium", "Light", "Very Light", "Extremely Light",
]

_FAMILY_LIGHTNESS_BANDS = {
    "whites":  [40, 55, 68, 80, 88, 94],
    "yellows": [48, 58, 68, 86, 93, 98],
    "oranges": [25, 35, 45, 58, 70, 82],
    "reds":    [20, 30, 38, 48, 58, 70],
    "browns":  [18, 28, 38, 50, 62, 74],
    "violets": [20, 28, 36, 46, 58, 72],
    "blues":   [27, 33, 40, 48, 58, 70],
    "greens":  [25, 33, 42, 55, 68, 80],
    "greys":   [26, 38, 50, 62, 74, 85],
    "blacks":  [8, 14, 20, 28, 38, 50],
}

# whites/blacks: the family word itself already says "extremely light"
# / "extremely dark" -- stacking a lightness word on top ("Very Light
# White," "Extremely Dark Black") is pure redundancy, not signal, so
# the lightness word is skipped for these two families specifically
# (below). Not skipped for greys: "Dark Grey"/"Light Grey" are normal,
# useful, non-redundant names for a real (if low-chroma) in-between
# swatch.
_SKIP_LIGHTNESS_WORD = {"whites", "blacks"}


def _lightness_word(L: float, family: str) -> str:
    bounds = _FAMILY_LIGHTNESS_BANDS.get(family, _FAMILY_LIGHTNESS_BANDS["greys"])
    for label, bound in zip(_LIGHTNESS_LABELS, bounds):
        if L <= bound:
            return label
    return _LIGHTNESS_LABELS[-1]


# ---------------------------------------------------------------------
# Mutedness axis
# ---------------------------------------------------------------------
def _mutedness_word(C: float) -> str:
    if C < 11:
        return "Very Muted"
    if C < 13:
        return "Muted"
    return "Soft"


# ---------------------------------------------------------------------
# Neutral fallback
# ---------------------------------------------------------------------
# Black's upper bound raised from the goal's L<~15 starting point to
# L<26: real near-black pigments (Carbon Black, Mars Black, Bone Black,
# Payne's Gray in GOLDEN_HEAVY_BODY) all measure L=23.5-25.5, not below
# 15 -- a literal L<15 cutoff would have called every one of them
# "Grey" instead of "Black," which is the wrong read for genuinely
# near-black paint. Dark Grey's own band (26-45) covers the neutral-
# gray-scale entries (N2-N4 in GOLDEN_HEAVY_BODY) that sit clearly
# above true black but well below a mid grey.
#
# Spelled "Grey" (not the goal text's own "Gray") to match this
# module's pre-existing _FAMILY_SINGULAR convention ("greys" -> "Grey")
# -- both words can appear in a name depending which axis fires (this
# fallback vs. the mutedness axis below), and mixing British/American
# spelling across the two would be exactly the kind of inconsistency
# this whole goal exists to remove.
def _neutral_fallback_name(L: float) -> str:
    if L > 90:
        return "White"
    if L < 26:
        return "Black"
    if L < 45:
        return "Dark Grey"
    return "Grey"


# ---------------------------------------------------------------------
# Hue bias
# ---------------------------------------------------------------------
# (start, end) degrees for each of the six hue-wheel families, walking
# around the wheel in order: reds -> oranges -> yellows -> greens ->
# blues -> violets -> (back to reds). Boundaries are the midpoints
# between real family hue clusters observed across GOLDEN_HEAVY_BODY
# and extraction_swatches (C >= 15 entries only -- see module
# docstring), in LCh hue-angle terms, *not* the HSL hue hex_to_family()
# itself uses internally -- the two spaces don't line up 1:1 (this is
# why blues' own slice below is so much wider than the others: LCh
# hue spreads blue much further around the wheel than HSL hue does).
# whites/greys/blacks/browns have no entry here on purpose -- see the
# module docstring's Hue bias paragraph.
_HUE_WHEEL = {
    "reds":    (335, 46),
    "oranges": (46, 85),
    "yellows": (85, 117),
    "greens":  (117, 181),
    "blues":   (181, 303),
    "violets": (303, 335),
}

_HUE_NEIGHBORS = {
    "reds":    ("violets", "oranges"),
    "oranges": ("reds", "yellows"),
    "yellows": ("oranges", "greens"),
    "greens":  ("yellows", "blues"),
    "blues":   ("greens", "violets"),
    "violets": ("blues", "reds"),
}

def _hue_bias_word(h: float, family: str):
    """Returns the neighbor family's plain singular name (e.g. "Violet"),
    via _FAMILY_SINGULAR, when `h` leans toward it -- or None when no
    bias applies. generate_color_name() turns this into the explicit
    "– {Neighbor} Shade" suffix; this function itself just identifies
    which neighbor, exactly as it always has (goal_naming_mix_card_
    exit.md item 1 replaced the old "-ish" adjective form -- Reddish,
    Bluish, Violetish, etc, previously looked up in a since-removed
    _HUE_ADJECTIVE table -- with this plain family name instead; which
    neighbor fires, and when, is unchanged)."""
    arc = _HUE_WHEEL.get(family)
    if arc is None:
        return None

    start, end = arc
    width = (end - start) % 360 or 360
    pos = (h - start) % 360
    if pos > width:
        # h disagrees with the HSL-derived family enough that it
        # doesn't even land inside that family's own LCh slice --
        # stay plain rather than guess a neighbor from nowhere.
        return None

    third = width / 3
    lower_neighbor, upper_neighbor = _HUE_NEIGHBORS[family]
    if pos < third:
        return _FAMILY_SINGULAR[lower_neighbor]
    if pos > width - third:
        return _FAMILY_SINGULAR[upper_neighbor]
    return None


# ---------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------
def generate_color_name(L: float, C: float, h: float, family: str) -> str:
    """
    Builds a name like "Very Light Green", "Dark Blue – Violet Shade",
    "Muted Red", "Red – Violet Shade", or (neutral fallback) "Dark
    Grey" from a real LCh reading and its already-classified family.
    See this module's docstring for the full axis breakdown.

    Hue bias (goal_naming_mix_card_exit.md item 1): when _hue_bias_
    word() identifies a neighbor family the hue leans toward, it's
    appended as an explicit "– {Neighbor} Shade" suffix onto the
    [Lightness] [Family] name that would otherwise be built --
    replacing the old "-ish" adjective (Reddish, Bluish, ...) that
    used to get stitched in front of the family word instead. Never
    fires alongside the mutedness axis (that branch returns before
    this point) or the neutral fallback (returns even earlier).
    """
    if C < NEUTRAL_CHROMA_MAX:
        return _neutral_fallback_name(L)

    fam_word = _FAMILY_SINGULAR.get(family, family.capitalize())

    if C < MUTED_CHROMA_MAX:
        return f"{_mutedness_word(C)} {fam_word}"

    light_word = None if family in _SKIP_LIGHTNESS_WORD else _lightness_word(L, family)
    words = [w for w in (light_word, fam_word) if w]
    name = " ".join(words)

    neighbor_word = _hue_bias_word(h, family)
    if neighbor_word:
        name += f" – {neighbor_word} Shade"
    return name


def generate_mix_name(hex_value: str, family: str) -> str:
    """
    Thin backward-compatible wrapper for callers that still only have
    a hex value in hand (see module docstring for which ones). Derives
    Lab via hex_to_lab() -- already sRGB-clipped by this point, same
    tradeoff every other hex-only fallback in this app makes -- then
    LCh, then defers to generate_color_name().
    """
    L, a, b = hex_to_lab(hex_value)
    L, C, h = lab_to_lch(L, a, b)
    return generate_color_name(L, C, h, family)
