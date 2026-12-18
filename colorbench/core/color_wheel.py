# rev 1.0
"""
colorbench/core/color_wheel.py

Qt migration step 4k. The Color Wheel's arithmetic and its one write, without Flask or Qt.

  * The disc is HSV with the value fixed by the Brightness control: the angle is the hue (0° at
    the top, clockwise), the distance from the centre the saturation.
  * A typed hex is normalised ('#' optional, upper-cased) before anything else.
  * Add to Library never stores a bare hex: it predicts a recipe from the working brand (under the
    working Medium, honouring the Palette-only and Ignore Custom Colors settings) and saves the
    color together with that recipe, auto-named. A hex already in the library is refused, and when
    no recipe can be found nothing is created.
"""

import re

from colorbench.core import mixing, prediction

BRIGHTNESS_PRESETS = (100, 75, 50, 25)
MIN_VALUE = 0.01


class WheelError(ValueError):
    """A refusal with the message to show. duplicate is True for a hex already in the library."""

    def __init__(self, message, duplicate=False, existing_number=None):
        super().__init__(message)
        self.duplicate = duplicate
        self.existing_number = existing_number


def normalise_hex(text):
    """'#RRGGBB' upper-case from what was typed, or None (blank or not a 6-digit hex)."""
    text = (text or "").strip()
    if not text:
        return None
    if not text.startswith("#"):
        text = "#" + text
    return text.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", text) else None


def hsv_to_rgb(h, s, v):
    h = ((h % 360) + 360) % 360
    c = v * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = v - c
    if h < 60:
        r, g, b = c, x, 0
    elif h < 120:
        r, g, b = x, c, 0
    elif h < 180:
        r, g, b = 0, c, x
    elif h < 240:
        r, g, b = 0, x, c
    elif h < 300:
        r, g, b = x, 0, c
    else:
        r, g, b = c, 0, x
    return tuple(int(round((n + m) * 255)) for n in (r, g, b))


def hsv_to_hex(h, s, v):
    return "#%02X%02X%02X" % hsv_to_rgb(h, s, v)


def hex_to_hsv(hex_value):
    """(hue 0-360, saturation 0-1, value 0-1) of a '#RRGGBB'."""
    r, g, b = (int(hex_value.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    mx, mn = max(r, g, b), min(r, g, b)
    delta = mx - mn
    hue = 0.0
    if delta:
        if mx == r:
            hue = 60 * (((g - b) / delta) % 6)
        elif mx == g:
            hue = 60 * (((b - r) / delta) + 2)
        else:
            hue = 60 * (((r - g) / delta) + 4)
    return hue % 360, (0.0 if mx == 0 else delta / mx), mx


def clamp_value(fraction):
    """A brightness fraction kept within 1%-100%."""
    return min(max(fraction, MIN_VALUE), 1.0)


def brightness_choice(value):
    """What the Brightness control shows for a value: ('preset', 75) or ('custom', 62)."""
    pct = int(round(clamp_value(value) * 100 + 1e-9))
    return ("preset", pct) if pct in BRIGHTNESS_PRESETS else ("custom", pct)


def position_of(h, s, radius):
    """Offset from the disc's centre (x right, y down) of a hue/saturation, for a disc of this radius."""
    import math
    rad = math.radians(h)
    return s * radius * math.sin(rad), -s * radius * math.cos(rad)


def point_to_hs(dx, dy, radius):
    """Hue and saturation of an offset from the centre, or None outside the disc."""
    import math
    r = math.hypot(dx, dy)
    if r > radius:
        return None
    hue = math.degrees(math.atan2(dx, -dy))
    if hue < 0:
        hue += 360
    return hue, min(r / radius, 1.0)


def add_to_library(conn, hex_value, brand, medium, ignore_custom=False, basic_only=False):
    """Create a library color from a wheel hex, with a predicted recipe, inside the caller's
    transaction (no commit). Returns {"ok": True, number, name, hex, added_to_basic,
    added_to_project}. Raises WheelError."""
    hex_value = normalise_hex(hex_value)
    if hex_value is None:
        raise WheelError("That doesn't look like a valid hex color.")
    dup = conn.execute("SELECT number FROM colors WHERE hex_value = ?", (hex_value,)).fetchone()
    if dup:
        raise WheelError(f"{hex_value} is already in the library (#{dup['number']}).", True, dup["number"])
    pred = prediction.predict_recipe_for_hex(conn, hex_value, brand, ignore_custom, basic_only, medium=medium)
    if not pred["ok"]:
        raise WheelError(pred["error"])
    result = mixing.save_recipe_card(conn, pred["ingredients"], pred["medium"], brand, save_to_project=False)
    if not result["ok"]:
        raise WheelError(result["error"])
    return result
