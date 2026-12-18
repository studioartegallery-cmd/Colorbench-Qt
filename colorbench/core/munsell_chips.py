# rev 1.1
"""colorbench/core/munsell_chips.py -- the Munsell reference colors, as the Munsell page shows them.

The data is the renotation that ships with colour-science ("real" colors: 40 hues, values 1 to 9, even chromas;
some are only theoretically possible), measured under Illuminant C and adapted to the screen's daylight (D65). A chip
outside sRGB has no hex; a wide-gamut screen (the active screen in Settings) may still show it, see shown(). What no
screen setting can show is drawn as the nearest color it can, see drawn(). The
neutral scale N1 to N9 is added as chroma 0 of every hue, as in the Munsell book. References are not paints and are
never stored in the library.
"""

import re
from functools import lru_cache
from typing import NamedTuple, Optional

import colour
import numpy as np

import color_guess
from colorbench.core import gamut

LETTERS = ("R", "YR", "Y", "GY", "G", "BG", "B", "PB", "P", "RP")
HUES = tuple(f"{step}{letters}" for letters in LETTERS for step in ("2.5", "5", "7.5", "10"))
VALUES = tuple(range(9, 0, -1))          # light at the top
_MGO = 0.975                             # the table's Y is relative to magnesium oxide, not to a perfect white
_TOLERANCE = 0.002                       # how far outside 0..1 a channel may round and still be shown
_WIDE = {"display-p3": "Display P3", "a98-rgb": "Adobe RGB (1998)"}
_WIDE_LOW, _WIDE_HIGH = -0.0002, 1.0045  # the same allowance on linear channels


class Chip(NamedTuple):
    hue: str
    value: int
    chroma: int                          # 0 = neutral
    hex: Optional[str]                   # None: outside sRGB
    lab: tuple                           # CIE L*a*b*, D65

    @property
    def notation(self):
        return f"N{self.value}" if self.chroma == 0 else f"{self.hue} {self.value}/{self.chroma}"

    @property
    def target_hex(self):
        """The chip as a hex: itself inside sRGB, else the nearest one (channels clipped)."""
        return self.hex or color_guess.lab_to_hex(*self.lab)


def _labs(xyY):
    """[(x, y, Y as 0..1)] under Illuminant C -> [(L, a, b)] under D65."""
    c_x, c_y = colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["C"]
    white_c = colour.xyY_to_XYZ(np.array([c_x, c_y, 1.0]))
    white_d65 = np.array(color_guess._D65_WHITE) / 100
    xyz = colour.adaptation.chromatic_adaptation_VonKries(colour.xyY_to_XYZ(np.array(xyY)), white_c, white_d65,
                                                          transform="Bradford")
    return [tuple(float(v) for v in color_guess._xyz_to_lab(*(row * 100))) for row in xyz]


def _to_hex(xyY):
    """[(x, y, Y as 0..1)] under Illuminant C -> [hex or None]."""
    illuminant_c = colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["C"]
    rgb = colour.XYZ_to_sRGB(colour.xyY_to_XYZ(np.array(xyY)), illuminant=illuminant_c,
                             chromatic_adaptation_transform="Bradford")
    out = []
    for channel in rgb:
        if channel.min() < -_TOLERANCE or channel.max() > 1 + _TOLERANCE:
            out.append(None)
        else:
            out.append("#%02X%02X%02X" % tuple(int(round(v * 255)) for v in np.clip(channel, 0, 1)))
    return out


def _luminance(value):
    """Luminance (0 to 100) of a Munsell value, ASTM D1535."""
    return (1.1914 * value - 0.22533 * value ** 2 + 0.23352 * value ** 3 - 0.020484 * value ** 4
            + 0.00081939 * value ** 5)


@lru_cache(maxsize=1)
def _all():
    """{hue: {(value, chroma): Chip}}. Worked out once."""
    keys, xyY = [], []
    for (hue, value, chroma), (x, y, big_y) in colour.MUNSELL_COLOURS["real"]:
        if value == int(value) and chroma == int(chroma) and int(value) in VALUES:
            keys.append((str(hue), int(value), int(chroma)))
            xyY.append((x, y, big_y * _MGO / 100))
    chips = {hue: {} for hue in HUES}
    for (hue, value, chroma), hex_value, lab in zip(keys, _to_hex(xyY), _labs(xyY)):
        chips[hue][(value, chroma)] = Chip(hue, value, chroma, hex_value, lab)
    c_x, c_y = colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["C"]
    neutral = [(c_x, c_y, _luminance(v) / 100) for v in VALUES]
    for hue in HUES:
        for value, hex_value, lab in zip(VALUES, _to_hex(neutral), _labs(neutral)):
            chips[hue][(value, 0)] = Chip(hue, value, 0, hex_value, lab)
    return chips


def page(hue):
    """{(value, chroma): Chip} for one hue."""
    return _all()[hue]


@lru_cache(maxsize=None)
def _inside(mode):
    """The (hue, value, chroma) of every chip a wide-gamut screen can show."""
    chips = [c for hue in HUES for c in _all()[hue].values()]
    xyz = np.array([color_guess._lab_to_xyz(*c.lab) for c in chips]) / 100
    rgb = colour.XYZ_to_RGB(xyz, colour.RGB_COLOURSPACES[_WIDE[mode]], apply_cctf_encoding=False)
    return frozenset((c.hue, c.value, c.chroma) for c, channel in zip(chips, rgb)
                     if channel.min() >= _WIDE_LOW and channel.max() <= _WIDE_HIGH)


def shown(chip, mode=None):
    """What to draw for a chip on a screen in gamut `mode` (None or "srgb": a standard screen), or None when that
    screen cannot show it. For a wide screen the channel values are in its own space, as colorbench.core.gamut does."""
    if mode not in _WIDE:
        return chip.hex
    if chip.hex is None and (chip.hue, chip.value, chip.chroma) not in _inside(mode):
        return None
    return gamut.wide_hex(chip.target_hex, mode, *chip.lab)


def drawn(chip, mode=None):
    """(color to draw, approximate): the chip itself where the screen can show it, else the nearest color it can."""
    color = shown(chip, mode)
    if color:
        return color, False
    if mode in _WIDE:
        return gamut.wide_hex(chip.target_hex, mode, *chip.lab), True
    return chip.target_hex, True


def chromas(hue):
    """The columns of a hue page: 0 (neutral), then every chroma the hue has."""
    top = max(chroma for _value, chroma in page(hue))
    return (0,) + tuple(range(2, top + 1, 2))


def typical(hue, mode=None):
    """One color that stands for the hue, as drawn on the screen, for the hue strip."""
    chips = [c for c in page(hue).values() if c.hex and c.value == 5 and c.chroma]
    wanted = [c for c in chips if c.chroma <= 10] or chips
    return shown(max(wanted, key=lambda c: c.chroma), mode)


_NEUTRAL = re.compile(r"^\s*N\s*(\d+(?:\.\d+)?)\s*/?\s*(?:0(?:\.0+)?)?\s*$", re.IGNORECASE)
_NOTATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Z]{1,2})\s+(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*$", re.IGNORECASE)


def _value(number):
    return min(9, max(1, int(number + 0.5)))


def nearest(text, hue="5R"):
    """The chip a written notation points at ("5R 4/12", "9.1 GY 9.5/0.1", "N5"), or None when it cannot be read.
    Numbers between chips go to the nearest one, and a chroma past the hue's end to its last chip. `hue` is the page a
    neutral is shown on."""
    match = _NEUTRAL.match(text or "")
    if match:
        return page(hue)[(_value(float(match.group(1))), 0)]
    match = _NOTATION.match(text or "")
    if not match or match.group(2).upper() not in LETTERS:
        return None
    step, letters = float(match.group(1)), match.group(2).upper()
    if not 0 <= step <= 10:
        return None
    position = LETTERS.index(letters) * 10 + step            # 0..100 round the hue circle; HUES sit every 2.5
    name = HUES[(int(position / 2.5 + 0.5) - 1) % len(HUES)]
    value, chroma = _value(float(match.group(3))), float(match.group(4))
    wanted = 0 if chroma < 1 else max(2, int(chroma / 2 + 0.5) * 2)
    chips = page(name)
    wanted = max(c for (v, c) in chips if v == value and c <= wanted)
    return chips[(value, wanted)]
