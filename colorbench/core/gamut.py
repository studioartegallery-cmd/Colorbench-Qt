# rev 1.0
"""
colorbench/core/gamut.py

Qt migration step 4t. Wide-gamut swatches without Flask or Qt. The active screen (Settings) says whether it shows
sRGB, Display P3 or Adobe RGB. For the last two a swatch is drawn from the color's best Lab (measured, else its own
source Lab, else the hex) converted into that space, so saturated pigments are not clipped to sRGB first. Qt does no
color management, so the converted channel values are drawn as they are: right for a monitor running in that mode.

  effective_lab     the best Lab a color has
  wide_hex          "#rrggbb" in the screen's own space, or None to draw the plain hex
  wide_function     the (hex, *lab values) -> wide_hex callable core.harmony and core.projects take
  active_mode       the active screen's gamut mode (None when there is no screen or it is sRGB)
"""

import re

from color_guess import hex_to_lab, lab_to_wide_gamut_css

_CSS = re.compile(r"color\([\w-]+ ([\d.]+) ([\d.]+) ([\d.]+)\)")


def effective_lab(hex_value, lab_l=None, lab_a=None, lab_b=None, measured_lab_l=None, measured_lab_a=None, measured_lab_b=None):
    """A real instrument reading when all three channels are present, else the color's source Lab, else the hex's Lab."""
    if measured_lab_l is not None and measured_lab_a is not None and measured_lab_b is not None:
        return measured_lab_l, measured_lab_a, measured_lab_b
    if lab_l is not None and lab_a is not None and lab_b is not None:
        return lab_l, lab_a, lab_b
    return hex_to_lab(hex_value)


def wide_hex(hex_value, gamut_mode, lab_l=None, lab_a=None, lab_b=None, measured_lab_l=None, measured_lab_a=None,
             measured_lab_b=None):
    """The swatch color as "#rrggbb" in `gamut_mode`'s own space, or None for sRGB / no screen / an unknown mode."""
    if not gamut_mode or gamut_mode == "srgb":
        return None
    L, a, b = effective_lab(hex_value, lab_l, lab_a, lab_b, measured_lab_l, measured_lab_a, measured_lab_b)
    css = lab_to_wide_gamut_css(L, a, b, gamut_mode)
    match = _CSS.fullmatch(css) if css else None
    if match is None:
        return None
    r, g, bl = (round(float(v) * 255) for v in match.groups())
    return f"#{r:02X}{g:02X}{bl:02X}"


def wide_function(gamut_mode):
    """A callable (hex, *lab values) -> wide_hex, or None when swatches stay sRGB."""
    if not gamut_mode or gamut_mode == "srgb":
        return None
    return lambda hex_value, *labs: wide_hex(hex_value, gamut_mode, *labs)


def row_wide_hex(row, gamut_mode):
    """wide_hex for anything with hex_value and the six Lab columns (a colors row or the dict made from one)."""
    keys = ("lab_l", "lab_a", "lab_b", "measured_lab_l", "measured_lab_a", "measured_lab_b")
    return wide_hex(row["hex_value"], gamut_mode, *(row[k] if k in row.keys() else None for k in keys)) \
        if hasattr(row, "keys") else None


def active_mode(conn):
    """The active screen's gamut mode, or None (no active screen, or plain sRGB)."""
    row = conn.execute("SELECT gamut_mode FROM screens WHERE is_active = 1 ORDER BY id LIMIT 1").fetchone()
    mode = row["gamut_mode"] if row else None
    return None if mode in (None, "", "srgb") else mode
