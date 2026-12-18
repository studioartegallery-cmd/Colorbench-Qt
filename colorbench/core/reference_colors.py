# rev 1.0
"""colorbench/core/reference_colors.py -- the named reference colors of the Web Colors and Ridgway pages.

  data/web_colors.csv  the CSS named colors by the usual families, plus the four names X11 gives another color
  data/ridgway.csv     Robert Ridgway, "Color Standards and Color Nomenclature" (1912, public domain): 53 plates, each
                       with hues across and tones down. The screen values come from scans of the book, so they are
                       approximate. Taken from the npm package color-standards-and-color-nomenclature 1.1.0 (davo, MIT),
                       with two swatches it had pointed at another color's scan put right.

References are not paints and are never stored in the library.
"""

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

_DATA = Path(__file__).parent / "data"
_ROMAN = ((50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))
_TONES = ("g", "f", "e", "d", "c", "b", "a", "—", "h", "i", "j", "k", "l", "m", "n")     # light to dark


class Ref(NamedTuple):
    name: str
    hex: str
    group: str
    detail: str = ""


class Group(NamedTuple):
    title: str
    columns: tuple           # tuples of Ref, top to bottom; () when the group simply flows
    refs: tuple              # every Ref of the group


def _rows(name):
    with open(_DATA / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@lru_cache(maxsize=1)
def web_colors():
    groups = {}
    for row in _rows("web_colors.csv"):
        groups.setdefault(row["group"], []).append(Ref(row["name"], row["hex"], row["group"]))
    return tuple(Group(title, (), tuple(refs)) for title, refs in groups.items())


def roman(number):
    out = ""
    for size, letters in _ROMAN:
        while number >= size:
            out, number = out + letters, number - size
    return out


def _hue_order(hue):
    return int(re.match(r"\d+", hue).group()), hue


def _lightness(ref):
    r, g, b = (int(ref.hex[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@lru_cache(maxsize=1)
def ridgway():
    plates = {}
    for row in _rows("ridgway.csv"):
        plate = int(row["plate"])
        tone = row["tone"]
        detail = f"Plate {roman(plate)} · hue {row['hue']}" + (f" · tone {tone}" if tone != "—" else " · full tone")
        ref = Ref(row["name"], row["hex"], f"Plate {roman(plate)}", detail)
        order = _TONES.index(tone) if tone in _TONES else 0
        plates.setdefault(plate, {}).setdefault(row["hue"], []).append((order, ref))
    out = []
    for plate in sorted(plates):
        columns = []
        for hue in sorted(plates[plate], key=_hue_order):
            cells = plates[plate][hue]
            if all(order for order, _ref in cells):              # the usual plates: tints, full tone, shades
                columns.append(tuple(ref for _order, ref in sorted(cells)))
            else:                                                # the greys of the last plate are numbered instead
                columns.append(tuple(sorted((ref for _order, ref in cells), key=_lightness, reverse=True)))
        title = f"Plate {roman(plate)}  ·  hues {', '.join(sorted(plates[plate], key=_hue_order))}"
        out.append(Group(title, tuple(columns), tuple(ref for column in columns for ref in column)))
    return tuple(out)


def _plain(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower()).replace("grey", "gray")


def search(groups, text):
    """Every Ref whose name holds `text` (capitals, spaces, hyphens and grey/gray do not matter), by name."""
    needle = _plain(text)
    if not needle:
        return ()
    found = [ref for group in groups for ref in group.refs if needle in _plain(ref.name)]
    return tuple(sorted(found, key=lambda ref: (_plain(ref.name) != needle, _plain(ref.name))))
