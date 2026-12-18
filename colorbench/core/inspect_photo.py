# rev 1.1
"""
colorbench/core/inspect_photo.py

Qt migration step 4n. Measuring a color from a photograph, and saving it, without Flask or Qt.

  measure_image  every pixel of the photo (converted to genuine sRGB first) averaged into one hex.
  promote_photo  keeps a photo with a color: "<number><ext>" (the original) and "<number>_crop.jpg" (what
                 cards and PDFs display; Inspect never crops, so it is the same image, re-encoded as JPEG
                 with an sRGB tag).
  accept         saves the measured color as a Custom color with a photo-only card: the photo is
                 re-measured here (the displayed hex is never trusted), an optional recipe found by
                 Prediction is stored with its achieved color and dE against the photo, a name already
                 used by a color that has a recipe is refused (duplicate) instead of renamed.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageStat

from color_guess import hex_to_family
from mix_naming import generate_mix_name
from solver import delta_e as compute_delta_e
from colorbench.core import colors as core_colors
from colorbench.core import images, mixing

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}
CROP_EXT = ".jpg"


class InspectError(ValueError):
    pass


def crop_filename(photo_filename):
    """'129.png' -> '129_crop.jpg' (always JPEG); None for no photo."""
    if not photo_filename:
        return None
    return f"{Path(photo_filename).stem}_crop{CROP_EXT}"


def measure_image(path):
    """The photo's average color as '#RRGGBB'. Raises images.IMAGE_ERRORS for an unreadable photo
    and ValueError for one with no pixels."""
    img = images.to_srgb(Image.open(path))
    if img.width == 0 or img.height == 0:
        raise ValueError("that photo has no pixels to measure")
    return mixing.rgb_to_hex(ImageStat.Stat(img).mean)


def promote_photo(source, number, photos_dir):
    """Copy a photo into photos_dir under the color's number (original format kept) plus its JPEG
    display copy. Returns the file name. The source is left in place."""
    source = Path(source)
    ext = source.suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        ext = ".jpg"
    final = f"{number}{ext}"
    Path(photos_dir).mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, Path(photos_dir) / final)
    img = images.to_srgb(Image.open(source))
    img.save(Path(photos_dir) / crop_filename(final), icc_profile=images.SRGB_ICC_BYTES)
    return final


def accept(conn, photo_path, original_name, ingredients, medium, brand, family_override="", name_override="",
           save_to_project=False, photos_dir=None, valid_families=None):
    """Save the photo's color. `ingredients` are resolved ingredient dicts (may be empty: a photo-only color).
    The caller commits on {"ok": True}. Returns {"ok": True, number, name, hex, added_to_basic,
    added_to_project}, or {"ok": False, "duplicate": True, existing_number, existing_name, proposed_name},
    or {"ok": False, "error"}."""
    photo_path = Path(photo_path)
    if not photo_path.exists():
        return {"ok": False, "error": "that photo is no longer there -- start again from Inspect"}
    try:
        measured = measure_image(photo_path)
    except images.IMAGE_ERRORS as exc:
        return {"ok": False, "error": f"could not read that photo -- {exc}"}
    if ingredients:
        achieved = mixing.compute_mix(ingredients)
        de = round(compute_delta_e(measured, achieved), 1)
    else:
        achieved = de = None
    guessed = hex_to_family(measured)
    family = guessed
    family_override = (family_override or "").strip().lower()
    if family_override:
        valid = valid_families if valid_families is not None else {r[0] for r in conn.execute("SELECT name FROM families")}
        family = family_override if family_override in valid else guessed
    name = (name_override or "").strip() or generate_mix_name(measured, guessed)
    dup = conn.execute("SELECT c.number, c.name FROM colors c JOIN recipes r ON r.color_number = c.number "
                       "WHERE LOWER(TRIM(c.name)) = LOWER(TRIM(?)) LIMIT 1", (name,)).fetchone()
    if dup:
        return {"ok": False, "duplicate": True, "existing_number": dup["number"], "existing_name": dup["name"],
                "proposed_name": name}
    row = {"name": name, "brand": brand, "family": family, "hex_value": measured, "medium": medium,
           "is_custom_mix": 1, "in_brand_library": 1}
    number = core_colors.insert_color(conn, row)
    core_colors.log_activity(conn, "color_added", f"{name} ({brand})" if brand else name)
    try:
        photo_filename = promote_photo(photo_path, number, photos_dir)
    except OSError as exc:
        conn.rollback()
        return {"ok": False, "error": f"could not keep the photo -- {exc}"}
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO recipes (color_number, created_at, ingredients_json, verification_state, photo_filename, "
        "original_photo_filename, measured_hex, verified_at, photo_only, achieved_hex, delta_e) "
        "VALUES (?, ?, ?, 'replace', ?, ?, ?, ?, 1, ?, ?)",
        (number, now, json.dumps(ingredients), photo_filename, (original_name or "").strip() or None,
         measured, now, achieved, de))
    core_colors.log_activity(conn, "mix_saved", name)
    added_to_basic, added_to_project = mixing.finish_saving_color(conn, number, name, medium, brand, save_to_project)
    return {"ok": True, "number": number, "name": name, "hex": measured,
            "added_to_basic": added_to_basic, "added_to_project": added_to_project}
