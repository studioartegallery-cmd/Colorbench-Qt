# rev 1.0
"""
colorbench/core/validation.py

Input checks shared by every entry point. Python's float() happily accepts
"nan" and "inf", and a hex like "#FFF" or "ZZZ" used to reach code that did
int(hex[0:2], 16) and crashed with an HTML 500; both are rejected here with a
plain ValueError the caller can turn into a normal error message.
"""
import math
import re

_HEX_PATTERN = re.compile(r"^#?([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})$")


def normalize_hex(value):
    """'#RRGGBB' (upper case) for a valid hex color, else None.

    Accepts an optional leading '#' and the 3-digit shorthand ('#f80').
    """
    if not isinstance(value, str):
        return None
    match = _HEX_PATTERN.match(value.strip())
    if not match:
        return None
    digits = match.group(1).upper()
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return "#" + digits


def require_hex(value):
    """Like normalize_hex, but raises ValueError for an invalid color."""
    normalized = normalize_hex(value)
    if normalized is None:
        raise ValueError("not a valid hex color")
    return normalized


def finite_float(value, lo=None, hi=None):
    """float(value), rejecting nan, inf, non-numbers and out-of-range values."""
    if isinstance(value, bool):
        raise ValueError("not a number")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("not a number") from None
    if not math.isfinite(number):
        raise ValueError("not a finite number")
    if lo is not None and number < lo:
        raise ValueError(f"must be at least {lo}")
    if hi is not None and number > hi:
        raise ValueError(f"must be at most {hi}")
    return number
