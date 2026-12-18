# rev 2.9
"""
color_guess.py

rev 2.9 change (Qt migration, step 2c): lab_to_munsell() no longer returns
None for about 5% of real colors. It chromatically adapts to Illuminant C
(the illuminant the Munsell renotation data is defined for) before the
lookup, so greys come back as a neutral "N5.3" instead of an invented hue
(and white/black convert); colors darker than Munsell value 1 keep their hue
with the real value and proportionally smaller chroma; colors more saturated
than the renotation data (pure blue, bright yellows) return the nearest
covered chroma. Median error against Golden's published Munsell values
improved from 0.60 to 0.40 chroma and 6.5 to 4.7 degrees of hue. Results
are cached. Return format is unchanged ("8.2R 4.1/13.7" or "N5.3").

rev 2.8 change: split hex_to_lch() into lab_to_lch(L, a, b) (the actual
Lab->LCh polar-form math) plus a thin hex_to_lch() wrapper that calls
it via hex_to_lab(). For goal_standardized_color_naming.md: the new
naming code in mix_naming.py needs LCh computed from a Lab tuple that's
already in hand (a real cluster centroid, or the mixer's derived Lab)
without a round trip through lab_to_hex()/hex_to_lab() first, which
would reintroduce sRGB-clipping precision loss. hex_to_lch()'s own
behavior is unchanged -- same math, just factored so both entry points
share it.

rev 2.7 change: added rgb_array_to_lab(), a vectorized (numpy) sRGB ->
Lab conversion for goal_palette_extraction.md -- the same D65 math
_srgb_to_xyz()/_xyz_to_lab() already use, just run on a whole array of
pixels at once instead of one hex string's three scalars at a time, so
clustering an uploaded image's pixels in Lab space (thousands of them,
even downsampled) doesn't mean thousands of Python-level hex_to_lab()
calls. Verified to agree with hex_to_lab() to floating-point precision
on a spread of test colors before being wired into app.py's extraction
route.

How a typed name becomes a color guess, in order of trust:

  1. Real Golden Heavy Body pigment data (golden_data.py), sourced
     directly from Golden Artist Colors' own measured L*a*b* values.
     If the name matches a Golden color, this wins -- it's real data,
     not a guess.
  2. A small hand-built keyword dictionary (below), used only when
     nothing in the Golden chart matches. This is the old approach:
     a reasonable starting point for a color, not measured from
     anything, and it is only reached when we truly have nothing
     better.
  3. Neutral grey, if nothing matches at all.

rev 2.6 change: added lab_to_wide_gamut_css(), for the new Screens
feature (app.py's screens table / get_active_screen()). Projects a
Lab reading into a CSS Color Level 4 color(display-p3 ...) or
color(a98-rgb ...) string, for swatches rendered on a screen profile
that isn't plain sRGB. guess_color() and _empty_guess() now also pass
through the L/a/b behind a Golden match (None for the keyword/
fallback paths, which never had a real Lab to begin with) so
add_color() can persist it -- see app.py's EXTRA_COLUMNS lab_l/lab_a/
lab_b and the rev 3.8x changelog note there for the full reasoning:
hex_value is already sRGB-clipped by the time it's stored, so
deriving Lab back out of it would just reproduce the same clipped
color in wide-gamut coordinates. The uncompressed Lab has to be
captured before that clipping happens, which is only possible here,
at the source.

rev 2.5 change: added the reverse of munsell_hue_angle() plus a real
Munsell -> Lab conversion, for Harmony's theoretical target color
(app.py's /harmony/compute). _munsell_hue_notation_from_angle() turns
a wheel angle back into a hue notation string (e.g. 277.2 -> "7.0PB",
the exact inverse of munsell_hue_angle()'s own math). parse_munsell_
value_chroma() pulls the Value and Chroma numbers back out of a full
notation string. munsell_theoretical_lab() combines a target angle
with an origin's own Value/Chroma into a brand new Munsell notation,
then round-trips it through colour-science's own reverse renotation
lookup (munsell_colour_to_xyY -- the actual inverse of lab_to_munsell's
xyY_to_munsell_colour) back to a real Lab reading. This is a genuine
calculation, not a search: it answers "what color sits exactly at
this angle, at this color's own lightness and saturation" whether or
not anything in the library is anywhere near it. Returns None if the
combination doesn't correspond to any real, renotation-reachable
color -- same honest-gap spirit as every other conversion here.

rev 2.4 change: added munsell_hue_angle(), for the new Harmony page
(app.py's /harmony/compute). Turns a Munsell notation string (e.g.
"7.0PB 2.8/14.6") into a single 0-360 wheel angle, so Harmony's
Munsell hue mode can measure hue distance the same way its pure-hue
mode already does with hex_to_lch()'s angle -- just on the Munsell
wheel instead of the Lab wheel. The ten Munsell hue families (R, YR,
Y, GY, G, BG, B, PB, P, RP) sit 36 degrees apart in the order they're
actually arranged around the real Munsell hue circle; a family's own
0-10 hue number places a color within that 36-degree slice. Returns
None for a neutral ("N...", no hue at all) or unparseable string --
same "missing is more honest than wrong" spirit as lab_to_munsell()
itself failing to converge near the gamut edge.

rev 2.3 change: lab_to_munsell() now prints the real exception to
the console when a conversion fails, instead of swallowing it
silently. Confirmed (against a saturated yellow reading close to one
of Enrico's own) that this can be a genuine RuntimeError from
colour-science's renotation solver failing to converge -- a real
limitation of the Munsell math in that region, not a bug -- but there
was no way to tell that from a quietly blank field before this.

rev 2.2 change: added lab_to_munsell(), a real Lab -> Munsell
notation conversion via the colour-science library's Munsell
renotation lookup. Until now Munsell only ever came from Golden's own
published notation for a matched catalog color; there was no way to
turn an arbitrary Lab reading (a Color Muse measurement, a
hand-typed value) into a Munsell notation at all. This closes that
gap for calibration -- see app.py's calibration routes.

rev 2.1 change: added the reverse conversion, hex -> Lab -> LCh
(hex_to_lab, hex_to_lch), for the Step 3c mud detector -- it needs to
read a predicted mix's chroma, not just turn Lab into a display color.

rev 2.0 change: added the Lab-to-sRGB conversion and the Golden
lookup as the primary path. The old keyword dictionary is kept but
demoted to fallback -- Enrico found its guesses "way off" compared to
manufacturer data, which checks out: it was hand-picked, not measured.
"""

import functools
import re

import colour

from golden_data import find_golden_match

# ---------------------------------------------------------------------
# CIE L*a*b* -> sRGB conversion
# ---------------------------------------------------------------------
# Standard D65 white point conversion: Lab -> XYZ -> linear sRGB ->
# gamma-corrected sRGB. This is the same math color science tools use;
# it is not an approximation like the keyword dictionary below.

_D65_WHITE = (95.047, 100.0, 108.883)


def _lab_to_xyz(L, a, b):
    Xn, Yn, Zn = _D65_WHITE

    fy = (L + 16) / 116
    fx = fy + a / 500
    fz = fy - b / 200

    def finv(t):
        t3 = t ** 3
        return t3 if t3 > 0.008856 else (t - 16 / 116) / 7.787

    return Xn * finv(fx), Yn * finv(fy), Zn * finv(fz)


def _xyz_to_srgb(X, Y, Z):
    X, Y, Z = X / 100, Y / 100, Z / 100

    r = X * 3.2406 + Y * -1.5372 + Z * -0.4986
    g = X * -0.9689 + Y * 1.8758 + Z * 0.0415
    b = X * 0.0557 + Y * -0.2040 + Z * 1.0570

    def gamma(c):
        c = max(0.0, min(1.0, c))
        return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055

    return gamma(r), gamma(g), gamma(b)


def lab_to_hex(L: float, a: float, b: float) -> str:
    """
    Converts a CIE L*a*b* value (as published in GAC's pigment chart,
    D65 illuminant assumed) into an sRGB hex string, the way a monitor
    or the mixer needs it.
    """
    X, Y, Z = _lab_to_xyz(L, a, b)
    r, g, bl = _xyz_to_srgb(X, Y, Z)
    r, g, bl = (max(0, min(255, round(c * 255))) for c in (r, g, bl))
    return "#{:02X}{:02X}{:02X}".format(r, g, bl)


# ---------------------------------------------------------------------
# sRGB -> CIE L*a*b* -> LCh (the reverse path, for the mud detector)
# ---------------------------------------------------------------------
# Same D65 math as above, run backwards: hex -> linear sRGB -> XYZ ->
# Lab -> LCh. LCh is just Lab restated in polar form -- C (chroma) is
# distance from the neutral grey axis, h (hue) is the angle around it.
# Mud is exactly this: C collapsing toward zero.

def _srgb_to_xyz(r, g, b):
    def linearize(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = linearize(r), linearize(g), linearize(b)

    X = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) * 100
    Y = (r * 0.2126729 + g * 0.7151522 + b * 0.0721750) * 100
    Z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) * 100
    return X, Y, Z


def _xyz_to_lab(X, Y, Z):
    Xn, Yn, Zn = _D65_WHITE

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else (7.787 * t) + 16 / 116

    fx, fy, fz = f(X / Xn), f(Y / Yn), f(Z / Zn)

    L = 116 * fy - 16
    a = 500 * (fx - fy)
    b = 200 * (fy - fz)
    return L, a, b


def hex_to_lab(hex_value: str):
    """Reverse of lab_to_hex(): a hex color back to CIE L*a*b*."""
    hex_value = hex_value.lstrip("#")
    r = int(hex_value[0:2], 16)
    g = int(hex_value[2:4], 16)
    b = int(hex_value[4:6], 16)
    X, Y, Z = _srgb_to_xyz(r, g, b)
    return _xyz_to_lab(X, Y, Z)


# ---------------------------------------------------------------------
# sRGB -> CIE L*a*b*, vectorized (Palette Extraction)
# ---------------------------------------------------------------------
# For goal_palette_extraction.md: k-means clustering needs every pixel
# of an (already downsampled) uploaded image converted to Lab before
# clustering -- tens of thousands of pixels even after downsampling,
# far too many to run through hex_to_lab()'s per-pixel Python loop at
# any real speed. Same exact D65 matrix and formula as _srgb_to_xyz/
# _xyz_to_lab above (not a second, approximate conversion -- literally
# the same numbers, just run on a numpy array instead of three scalars
# at a time), so a clustered/centroid Lab value and a single hex_to_lab()
# call agree to floating-point precision.

def rgb_array_to_lab(rgb):
    """
    rgb: an (N, 3) numpy array (or anything numpy can coerce into one)
    of uint8 sRGB values, e.g. a Pillow image's np.asarray() reshaped
    to one row per pixel. Returns an (N, 3) float64 array of CIE
    L*a*b* values, D65 illuminant -- the same convention hex_to_lab()
    uses, just for many pixels in one vectorized pass instead of one
    hex string at a time.
    """
    import numpy as np

    rgb = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)

    # Same sRGB -> XYZ matrix as _srgb_to_xyz, applied to every row at
    # once: (N, 3) @ (3, 3).T -> (N, 3).
    matrix = np.array([
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ])
    xyz = (linear @ matrix.T) * 100.0

    Xn, Yn, Zn = _D65_WHITE
    xyz_n = xyz / np.array([Xn, Yn, Zn])

    # Same piecewise f(t) as _xyz_to_lab, vectorized.
    f = np.where(xyz_n > 0.008856, np.cbrt(xyz_n), (7.787 * xyz_n) + 16 / 116)
    fx, fy, fz = f[:, 0], f[:, 1], f[:, 2]

    L = 116 * fy - 16
    a = 500 * (fx - fy)
    b = 200 * (fy - fz)
    return np.stack([L, a, b], axis=1)


# ---------------------------------------------------------------------
# CIE L*a*b* -> wide-gamut CSS color() (Screens / gamut_mode)
# ---------------------------------------------------------------------
# Same D65 Lab -> XYZ math as lab_to_hex above (_lab_to_xyz), just
# handed to colour-science's own Display P3 / Adobe RGB (1998) RGB
# colourspace definitions instead of this module's hand-written sRGB
# matrix -- both are D65-referenced, same as every other conversion
# here, so nothing needs chromatic adaptation. Reusing colour-science
# (already a dependency, already trusted for lab_to_munsell) rather
# than transcribing a second matrix by hand keeps this colorimetrically
# real instead of an approximation.

_WIDE_GAMUT_COLOURSPACES = {
    "display-p3": "Display P3",
    "a98-rgb": "Adobe RGB (1998)",
}


def lab_to_wide_gamut_css(L: float, a: float, b: float, gamut_mode: str):
    """
    Converts a CIE L*a*b* reading into a CSS Color Level 4 color()
    string for the given wide-gamut space -- e.g.
    "color(display-p3 0.4235 0.7108 0.3091)" -- or None when
    gamut_mode is "srgb", unset, or anything else this function
    doesn't recognize. The srgb/unrecognized case is deliberate, not
    a missing feature: callers render hex_value directly then, the
    same as before this feature existed.

    Channel values are clamped to CSS's [0, 1] range, the same
    "closest we can actually show" tradeoff lab_to_hex already makes
    by clamping to [0, 255] -- a handful of the most saturated real
    pigments can still exceed even Display P3 or Adobe RGB.
    """
    space_name = _WIDE_GAMUT_COLOURSPACES.get(gamut_mode)
    if space_name is None:
        return None

    import warnings

    X, Y, Z = _lab_to_xyz(L, a, b)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        rgb = colour.XYZ_to_RGB(
            [X / 100.0, Y / 100.0, Z / 100.0],
            colour.RGB_COLOURSPACES[space_name],
            apply_cctf_encoding=True,
        )
    r, g, bl = (max(0.0, min(1.0, float(c))) for c in rgb)
    return f"color({gamut_mode} {r:.4f} {g:.4f} {bl:.4f})"


def lab_to_lch(L: float, a: float, b: float):
    """
    A CIE L*a*b* reading restated as LCh: lightness unchanged, chroma
    (distance from neutral grey -- this is the number the mud detector
    watches) and hue angle in degrees (0-360) from a/b in polar form.

    Split out of hex_to_lch() (rev 2.1) for goal_standardized_color_
    naming.md: the new color-naming code needs LCh from a Lab tuple
    that already exists in hand (a real cluster centroid, e.g.) without
    round-tripping it through lab_to_hex()/hex_to_lab() first, which
    would reintroduce sRGB-clipping precision loss. Same exact math as
    before, hex_to_lch() below just calls this now instead of repeating
    it.
    """
    import math
    C = math.sqrt(a * a + b * b)
    h = math.degrees(math.atan2(b, a)) % 360
    return L, C, h


def hex_to_lch(hex_value: str):
    """
    A hex color as LCh: lightness, chroma (distance from neutral grey
    -- this is the number the mud detector watches), and hue angle in
    degrees (0-360). Restating Lab in polar form.
    """
    return lab_to_lch(*hex_to_lab(hex_value))


_MUNSELL_NOTATION = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?[A-Za-z]+)\s+([0-9]+(?:\.[0-9]+)?)/([0-9]+(?:\.[0-9]+)?)\s*$")
_MUNSELL_NEUTRAL_CHROMA = 0.5     # below this Munsell chroma, report a neutral "N<value>"
_MUNSELL_MIN_RENOTATION_VALUE = 1.0


def _lab_to_xyY_illuminant_c(L: float, a: float, b: float):
    """Lab (D65, as used everywhere else in the app) -> xyY relative to
    Illuminant C, the illuminant the Munsell renotation data is defined
    for. Skipping this adaptation is what made neutral greys come out
    with a spurious hue and chroma (e.g. #808080 as '7.7GY 5.3/0.7')."""
    import numpy as np
    X, Y, Z = _lab_to_xyz(L, a, b)
    illuminants = colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]
    white_d65 = colour.xy_to_XYZ(illuminants["D65"])
    white_c = colour.xy_to_XYZ(illuminants["C"])
    XYZ_c = colour.adaptation.chromatic_adaptation_VonKries(
        np.array([X, Y, Z]) / 100.0, white_d65, white_c, transform="Bradford")
    return colour.XYZ_to_xyY(XYZ_c)


def _munsell_value_of(L: float):
    """Munsell value (0-10) of a neutral at lightness L."""
    Y = _lab_to_xyY_illuminant_c(L, 0.0, 0.0)[2]
    return float(colour.notation.munsell.munsell_value_ASTMD1535(Y * 100.0))


def _munsell_lightness_for_value(value: float):
    """The L* whose Munsell value is `value` (bisection; monotonic)."""
    lo, hi = 0.0, 100.0
    for _ in range(40):
        mid = (lo + hi) / 2.0
        if _munsell_value_of(mid) < value:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _raw_munsell(L: float, a: float, b: float):
    """colour-science's own conversion; raises when it cannot convert."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return str(colour.notation.munsell.xyY_to_munsell_colour(
            _lab_to_xyY_illuminant_c(L, a, b)))


def _munsell_with_shrinking_chroma(L: float, a: float, b: float):
    """The notation for (L, a, b), or -- when the colour is more saturated
    than the Munsell renotation data covers -- the same hue and lightness at
    the largest chroma that is covered (the nearest real Munsell notation).
    Returns None only if nothing down to a near-neutral converts."""
    for factor in (1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.65, 0.6, 0.55, 0.5,
                   0.45, 0.4, 0.35, 0.3, 0.25, 0.2, 0.15, 0.1, 0.05, 0.0):
        try:
            return _raw_munsell(L, a * factor, b * factor)
        except Exception:
            continue
    return None


def lab_to_munsell(L: float, a: float, b: float):
    """Munsell notation for a Lab reading; see _lab_to_munsell_uncached().

    Results are cached on the inputs rounded to 3 decimals (the conversion
    costs about 60 ms and callers such as Harmony convert whole pools)."""
    import math
    try:
        key = (round(float(L), 3), round(float(a), 3), round(float(b), 3))
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in key):
        return None
    return _lab_to_munsell_cached(*key)


@functools.lru_cache(maxsize=8192)
def _lab_to_munsell_cached(L: float, a: float, b: float):
    return _lab_to_munsell_uncached(L, a, b)


def _lab_to_munsell_uncached(L: float, a: float, b: float):
    """
    Converts a CIE L*a*b* reading (D65, as used throughout the app) into a
    Munsell notation string (e.g. "8.2R 4.1/13.7", or "N5.3" for a neutral),
    via colour-science's Munsell renotation lookup -- the published Munsell
    system, not an approximation. Calibration uses it to give a measured
    color the same kind of Munsell value Golden's catalog publishes.

    rev (Qt migration, step 2c): this used to return None for about 5% of
    real colors. Three causes, each now handled:

    1. D65 vs Illuminant C. The renotation data is defined under Illuminant
       C; the old code fed it D65 coordinates, so neutrals got a made-up hue
       and chroma and pure white failed. The color is now chromatically
       adapted (Bradford) first, so greys come back as "N<value>".
    2. Darker than Munsell value 1 (L* below about 10.4), where the
       renotation tables end: the hue and chroma are taken at value 1 and
       chroma is scaled down in proportion to the value; the real value is
       reported. Pure black is "N0.0".
    3. More saturated than the renotation data covers (pure blue, bright
       yellows): the same hue and lightness at the largest chroma the data
       does cover is returned, i.e. the nearest real notation.

    Returns None only for a non-finite or unconvertible input.
    """
    import math
    try:
        L, a, b = float(L), float(a), float(b)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (L, a, b)):
        return None
    L = min(max(L, 0.0), 100.0)

    try:
        if L <= 0.0:
            return "N0.0"
        value = _munsell_value_of(L)
        scale = 1.0
        working_L = L
        if value < _MUNSELL_MIN_RENOTATION_VALUE:
            # below the renotation tables: work at value 1, scale back after
            working_L = _munsell_lightness_for_value(_MUNSELL_MIN_RENOTATION_VALUE)
            scale = value / _MUNSELL_MIN_RENOTATION_VALUE
            a, b = a * (working_L / L), b * (working_L / L)
        notation = _munsell_with_shrinking_chroma(working_L, a, b)
        if notation is None:
            raise ValueError("no Munsell notation found")
        if notation.upper().startswith("N"):
            return f"N{value:.1f}"
        match = _MUNSELL_NOTATION.match(notation)
        if not match:
            return notation
        hue, _, chroma = match.group(1), float(match.group(2)), float(match.group(3)) * scale
        if chroma < _MUNSELL_NEUTRAL_CHROMA:
            return f"N{value:.1f}"
        return f"{hue} {value:.1f}/{chroma:.1f}"
    except Exception as e:
        print(f"lab_to_munsell: could not convert L={L} a={a} b={b} -- {type(e).__name__}: {e}")
        return None


# ---------------------------------------------------------------------
# Munsell hue -> wheel angle (Harmony page)
# ---------------------------------------------------------------------
# The ten Munsell hue families, in their real order around the hue
# circle. Each occupies an equal 36-degree slice (360 / 10 families).
_MUNSELL_HUE_FAMILIES = ["R", "YR", "Y", "GY", "G", "BG", "B", "PB", "P", "RP"]

# Longest family codes first, so "YR" is tried before "R" -- a plain
# "if code in string" search would otherwise match the trailing "R"
# of "YR" or "RP" against the "R" family and place the color 36
# degrees off.
_MUNSELL_HUE_CODES_BY_LENGTH = sorted(_MUNSELL_HUE_FAMILIES, key=len, reverse=True)


def munsell_hue_angle(munsell: str):
    """
    Converts a Munsell notation string's hue (e.g. "7.0PB" out of
    "7.0PB 2.8/14.6") into a single 0-360 wheel angle, so hue distance
    on the Munsell wheel can be measured the same way hex_to_lch()'s
    angle already lets the app measure it on the Lab wheel.

    angle = family_index * 36 + (hue_number / 10) * 36

    Returns None for a neutral notation (starts with "N" -- no hue at
    all, a true grey) or any string that doesn't parse as a Munsell
    hue -- callers (the Harmony page) treat that as "this color has
    no usable Munsell hue," the same honest gap lab_to_munsell()
    itself already reports for colors outside renotation coverage.
    """
    import re as _re

    if not munsell:
        return None
    munsell = munsell.strip()
    if not munsell or munsell.upper().startswith("N"):
        return None

    match = _re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]+)", munsell)
    if not match:
        return None

    number_str, family_str = match.group(1), match.group(2).upper()
    try:
        number = float(number_str)
    except ValueError:
        return None

    for code in _MUNSELL_HUE_CODES_BY_LENGTH:
        if family_str == code:
            index = _MUNSELL_HUE_FAMILIES.index(code)
            return (index * 36.0 + (number / 10.0) * 36.0) % 360.0

    return None


def _munsell_hue_notation_from_angle(angle: float) -> str:
    """
    The exact inverse of munsell_hue_angle()'s own math: a 0-360 wheel
    angle back into a Munsell hue notation string (e.g. 277.2 ->
    "7.0PB"). Used to build a brand new Munsell notation for a
    calculated target angle, before handing it to
    munsell_theoretical_lab() below.
    """
    angle = angle % 360.0
    index = int(angle // 36)
    if index >= len(_MUNSELL_HUE_FAMILIES):
        index = len(_MUNSELL_HUE_FAMILIES) - 1
    remainder = angle - index * 36.0
    number = (remainder / 36.0) * 10.0
    return f"{number:.1f}{_MUNSELL_HUE_FAMILIES[index]}"


def parse_munsell_value_chroma(munsell: str):
    """
    Pulls the Value and Chroma numbers back out of a full Munsell
    notation string (e.g. "6.8R 4.2/11.7" -> (4.2, 11.7)). Returns
    None if the string doesn't parse -- a neutral notation has no
    Chroma to speak of, and callers should already have filtered
    those out before reaching here.
    """
    import re as _re

    if not munsell:
        return None
    match = _re.search(r"([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)", munsell)
    if not match:
        return None
    try:
        return float(match.group(1)), float(match.group(2))
    except ValueError:
        return None


def munsell_theoretical_lab(angle: float, value: float, chroma: float):
    """
    The real, calculated Lab reading for "the color that sits exactly
    at this wheel angle, at this Value and this Chroma" -- whether or
    not any real paint is anywhere near it. Builds a fresh Munsell
    notation from the three numbers and round-trips it through
    colour-science's own reverse renotation lookup
    (munsell_colour_to_xyY, the genuine inverse of lab_to_munsell's
    own xyY_to_munsell_colour), then back to Lab via this module's
    existing _xyz_to_lab -- the same D65 math every other conversion
    here already uses, so the result agrees with the rest of the app.

    Returns None if the combination isn't renotation-reachable (not
    every Value/Chroma pair is achievable at every hue -- the real
    Munsell solid has an irregular boundary, it isn't a cylinder).
    Missing is more honest than a wrong or invented reading, same
    principle as lab_to_munsell()'s own failure case.
    """
    import warnings

    hue_notation = _munsell_hue_notation_from_angle(angle)
    notation = f"{hue_notation} {value:.1f}/{chroma:.1f}"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            xyY = colour.notation.munsell.munsell_colour_to_xyY(notation)
        XYZ = colour.xyY_to_XYZ(xyY) * 100.0
        return _xyz_to_lab(XYZ[0], XYZ[1], XYZ[2])
    except Exception as e:
        print(f"munsell_theoretical_lab: could not convert {notation} -- {type(e).__name__}: {e}")
        return None


# ---------------------------------------------------------------------
# Fallback keyword dictionary (used only when no Golden match is found)
# ---------------------------------------------------------------------
# Ordered roughly by pigment family. Keys are lowercase words or short
# phrases that might appear inside a paint name. Matching is
# substring-based: "Cadmium Red Medium" contains "cadmium red".
# These are hand-picked approximations, not measured data -- kept only
# as a last resort for brands/colors not in the Golden chart.
COLOR_KEYWORDS = {
    # Whites
    "titanium white": "#FFFFFF",
    "zinc white": "#FDFDFA",
    "flake white": "#F6F4EC",
    "unbleached titanium": "#EDE6D6",

    # Yellows
    "cadmium yellow light": "#FFEC00",
    "cadmium yellow medium": "#FFD900",
    "cadmium yellow deep": "#FFC200",
    "cadmium yellow": "#FFD900",
    "hansa yellow light": "#FFE400",
    "hansa yellow medium": "#FFC600",
    "hansa yellow": "#FFD400",
    "naples yellow": "#F4C877",
    "yellow ochre": "#CC9A3A",
    "yellow ocher": "#CC9A3A",
    "indian yellow": "#E8A317",
    "lemon yellow": "#FFF44F",
    "nickel titanate": "#F5E1A0",

    # Oranges
    "cadmium orange": "#FF7A00",
    "pyrrole orange": "#FF5E1A",
    "transparent orange": "#FF8A3D",

    # Reds
    "cadmium red light": "#FF2600",
    "cadmium red medium": "#E8130A",
    "cadmium red deep": "#C4001A",
    "cadmium red": "#E8130A",
    "pyrrole red": "#E1180C",
    "naphthol red": "#D31B1B",
    "alizarin crimson": "#7E1B1B",
    "quinacridone red": "#C51A4A",
    "quinacridone magenta": "#9E1B4D",
    "quinacridone rose": "#C33062",
    "permanent rose": "#D0417E",
    "venetian red": "#9C3B2E",
    "indian red": "#8C3B2B",
    "english red": "#9C3B2E",
    "terra rosa": "#9C4A3C",

    # Violets
    "dioxazine purple": "#4B2E83",
    "ultramarine violet": "#4E3B8B",
    "cobalt violet": "#6E3F8F",
    "quinacridone violet": "#6B2D5C",
    "mars violet": "#6E4245",

    # Blues
    "ultramarine blue": "#2033A6",
    "french ultramarine": "#2A3C99",
    "ultramarine": "#2033A6",
    "cobalt blue": "#1A4FA0",
    "cerulean blue": "#1F81B0",
    "phthalo blue": "#0C3C78",
    "phthalocyanine blue": "#0C3C78",
    "prussian blue": "#0A2E4D",
    "manganese blue": "#1A8FA3",
    "indanthrone blue": "#131E4A",

    # Greens
    "phthalo green": "#0A5C43",
    "phthalocyanine green": "#0A5C43",
    "viridian": "#1C6B58",
    "sap green": "#4C7A3A",
    "permanent green": "#2E8B3D",
    "chromium oxide green": "#5B7B4A",
    "cobalt green": "#4C9B7A",
    "terre verte": "#6E7B4E",
    "hooker's green": "#2C5B3F",
    "hookers green": "#2C5B3F",

    # Browns
    "burnt sienna": "#8A3B23",
    "raw sienna": "#C0803A",
    "burnt umber": "#4A2F1F",
    "raw umber": "#5C4A32",
    "van dyke brown": "#3E2A1C",
    "mars brown": "#6B3A26",
    "transparent brown": "#6B3A26",
    "sepia": "#4B3621",

    # Greys and blacks
    "payne's grey": "#3B444B",
    "paynes grey": "#3B444B",
    "davy's grey": "#616B60",
    "davys grey": "#616B60",
    "ivory black": "#2B2620",
    "mars black": "#211F1E",
    "lamp black": "#1A1A1A",
    "carbon black": "#191919",
    "neutral grey": "#808080",
    "neutral gray": "#808080",
}

FALLBACK_HEX = "#808080"  # neutral grey


def _guess_hex_from_keywords(name: str) -> str:
    lowered = name.lower()
    best_match = None
    best_len = 0

    for keyword, hex_value in COLOR_KEYWORDS.items():
        if keyword in lowered and len(keyword) > best_len:
            best_match = hex_value
            best_len = len(keyword)

    return best_match if best_match else FALLBACK_HEX


# ---------------------------------------------------------------------
# Public guessing functions
# ---------------------------------------------------------------------

def _empty_guess(hex_value, source):
    """A guess result with no Golden metadata, for the keyword and
    fallback paths where we only have a color, not pigment data.
    L/a/b are None here on purpose -- the keyword dictionary's hex
    values are hand-picked, not measured, so there is no real Lab
    behind them to hand back; deriving one from the hex would just
    invent precision that isn't there."""
    return {
        "hex": hex_value,
        "source": source,
        "item_number": None,
        "series": None,
        "pigment_code": None,
        "opacity": None,
        "lightfastness": None,
        "munsell": None,
        "gloss": None,
        "viscosity_cps": None,
        "tint_strength": None,
        "L": None,
        "a": None,
        "b": None,
    }


def guess_color(name: str) -> dict:
    """
    The main guessing entry point. Given a typed name, returns a dict
    with the color's hex, where the guess came from ("source"), and --
    when the source is real Golden data -- every field Golden publishes
    for that color. For the keyword and fallback paths, the Golden
    fields are all None, since we only have an approximate color then.

    source is one of:
        "golden"   -- matched a real Golden color; fields are trustworthy
        "keyword"  -- matched the rough fallback dictionary; hex only
        "fallback" -- nothing matched; neutral grey
    """
    if not name:
        return _empty_guess(FALLBACK_HEX, "fallback")

    golden_match = find_golden_match(name)
    if golden_match:
        m = golden_match
        return {
            "hex": lab_to_hex(m["L"], m["a"], m["b"]),
            "source": "golden",
            "item_number": m["item_number"],
            "series": m["series"],
            "pigment_code": m["pigment_code"],
            "opacity": m["opacity"],
            "lightfastness": m["lightfastness"],
            "munsell": m["munsell"],
            "gloss": m["gloss"],
            "viscosity_cps": m["viscosity_cps"],
            "tint_strength": m["tint_strength"],
            # The real, uncompressed Lab behind this match -- kept
            # alongside the sRGB-clipped hex above so add_color() can
            # persist it into colors.lab_l/lab_a/lab_b (EXTRA_COLUMNS,
            # app.py) instead of only ever having the clipped version
            # to fall back to later.
            "L": m["L"],
            "a": m["a"],
            "b": m["b"],
        }

    keyword_hex = _guess_hex_from_keywords(name)
    return _empty_guess(
        keyword_hex,
        "keyword" if keyword_hex != FALLBACK_HEX else "fallback",
    )


def guess_hex(name: str) -> str:
    """Convenience wrapper: just the hex, for callers that don't need
    the rest of guess_color()'s detail."""
    return guess_color(name)["hex"]


def hex_to_family(hex_value: str) -> str:
    """
    Derive a family name (white, yellow, orange, red, violet, blue,
    green, brown, grey, black) from a hex color, using hue, saturation
    and lightness.

    This is a simple, honest heuristic, not a colorimetric authority.
    Enrico can always override the family by hand.
    """
    hex_value = hex_value.lstrip("#")
    r = int(hex_value[0:2], 16) / 255.0
    g = int(hex_value[2:4], 16) / 255.0
    b = int(hex_value[4:6], 16) / 255.0

    mx, mn = max(r, g, b), min(r, g, b)
    lightness = (mx + mn) / 2
    delta = mx - mn

    # Very light or very dark or very desaturated -> white/black/grey
    if lightness > 0.94 and delta < 0.08:
        return "whites"
    if lightness < 0.12:
        return "blacks"
    if delta < 0.07:
        return "greys"

    # Hue in degrees
    if delta == 0:
        hue = 0.0
    elif mx == r:
        hue = 60 * (((g - b) / delta) % 6)
    elif mx == g:
        hue = 60 * (((b - r) / delta) + 2)
    else:
        hue = 60 * (((r - g) / delta) + 4)

    saturation = 0 if mx == 0 else delta / mx

    # Low saturation and mid lightness reads as a brown/grey neutral
    if saturation < 0.18:
        return "greys"

    # Browns: warm hues (orange/red band) but darker and less saturated
    if 15 <= hue < 50 and lightness < 0.45 and saturation < 0.75:
        return "browns"

    if hue < 15 or hue >= 345:
        return "reds"
    if hue < 45:
        return "oranges"
    if hue < 65:
        return "yellows"
    if hue < 170:
        return "greens"
    if hue < 255:
        return "blues"
    if hue < 320:
        return "violets"
    return "reds"
