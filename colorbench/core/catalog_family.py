# rev 1.0
"""colorbench/core/catalog_family.py -- the family of a manufacturer's catalog paint.

A family is where a painter would look for the paint, so the maker's name decides, then the pigments, and only then
the color on screen (which files a dark green under greys). Colors the user makes are not judged here: they keep the
color-based guess (color_guess.hex_to_family) and whatever the user chose.
"""

import re

from color_guess import hex_to_family

# The word in a paint name that names its family. Where a name has several, the last one is the noun ("Blue Gray" is a
# grey, "Yellow Ochre" a yellow). Teal and turquoise are blues. Crimson and magenta follow the choices made by hand in the
# library.
NAME_WORDS = {
    "whites": "white buff parchment unbleached",
    "blacks": "black",
    "greys": "grey gray silver graphite",
    "reds": "red scarlet vermilion pink rose blush",
    "oranges": "orange copper",
    "yellows": "yellow lemon primrose chartreuse gold",
    "greens": "green viridian verte verdigris olive",
    "blues": "blue cyan indigo ultramarine smalt azurite turquoise teal",
    "violets": "violet purple magenta crimson",
    "browns": "brown umber sienna maroon sepia bronze",
}
_FAMILY_OF_WORD = {word: family for family, words in NAME_WORDS.items() for word in words.split()}

# "Phthalo Blue (Green Shade)" is a blue: the shade says which way it leans, not what it is.
_SHADE = re.compile(r"\(?\b(?:blue|green|red|yellow) shade\b\)?")

# Colour Index letters, e.g. PG7 is a green pigment. White (PW) and black (PBk) only tint or shade another pigment.
_PIGMENT_FAMILIES = {"PY": "yellows", "PO": "oranges", "PR": "reds", "PG": "greens", "PB": "blues", "PV": "violets",
                     "PBR": "browns", "PBK": "blacks", "PW": "whites"}


def family_from_name(name):
    """The family the paint's name states, or None."""
    text = _SHADE.sub(" ", (name or "").lower())
    bracketed = " ".join(re.findall(r"\((.*?)\)", text))
    for part in (re.sub(r"\(.*?\)", " ", text), bracketed):
        found = [_FAMILY_OF_WORD[w] for w in re.findall(r"[a-z]+", part) if w in _FAMILY_OF_WORD]
        if found:
            return found[-1]
    return None


def family_from_pigments(pigment_code):
    """The family the pigments agree on, or None when there are none or they differ."""
    kinds = [m.upper() for m in re.findall(r"\b(PBr|PBk|PY|PO|PR|PG|PB|PV|PW)\s*:?\d", pigment_code or "", re.IGNORECASE)]
    found = {_PIGMENT_FAMILIES[k] for k in kinds}
    for tint in ("whites", "blacks"):
        if len(found) > 1:
            found.discard(tint)
    return found.pop() if len(found) == 1 else None


def catalog_family(name, pigment_code, hex_value):
    return family_from_name(name) or family_from_pigments(pigment_code) or hex_to_family(hex_value)


def recalculated_family(row):
    """What Recalculate Color Metadata should store for this library color.

    A color of the user's own keeps its family. A catalog paint gets the rule above, unless its family was set by
    hand: that is, it differs from the old color-based guess, which is what every import stored before this rule.
    A color with no family gets one either way."""
    stored = row.get("family")
    original_hex = row.get("electronic_hex") or row.get("hex_value")       # a measurement must not look like an edit
    if row.get("is_custom_mix") or row.get("is_extracted"):
        return stored or hex_to_family(original_hex)
    if stored and stored != hex_to_family(original_hex):
        return stored
    return catalog_family(row.get("name"), row.get("pigment_code"), original_hex)
