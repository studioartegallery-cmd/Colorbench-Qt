# rev 1.1
"""
colorbench/core/cards.py

Qt migration step 4p. The Color Card, without Flask or Qt.

A card exists for a color with a recipe. Three kinds: a *mix* card (Predicted color from the recipe, and a
photo the person can Keep or Replace the prediction with), a *photo-only* card (saved from Inspect: the
measured photo color is official), and a *physical mix* card (a measured sample plus the paint mix that
made it). The title is always the color's live name; the ingredients are the recipe's frozen snapshot.

  get_card         everything the page shows
  record_decision  Keep / Replace (Replace takes a photo and a crop square, measured on the saved crop)
  export_card      the PDF, a new revision only when the name, hex, recipe or decision really changed
"""

import json
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageStat

from colorbench.core import card_pdf, colors as core_colors, images, inspect_photo, mixing
from colorbench.core.filenames import sanitize_filename
from colorbench.core.validation import finite_float

match_tier = card_pdf.match_tier


class CardError(ValueError):
    pass


def _row(r):
    return None if r is None else {k: r[k] for k in r.keys()}


def latest_recipe(conn, number):
    return conn.execute("SELECT * FROM recipes WHERE color_number = ? ORDER BY id DESC LIMIT 1", (number,)).fetchone()


def get_card(conn, number):
    """The card of a color: {"color", "recipe", "ingredients", "state" (the last export or None), "variant",
    "photo_crop_filename", "match_tier"}. variant is "none" (no recipe), "physical_mix", "photo_only" or "mix".
    Returns None for an unknown color."""
    color = conn.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone()
    if color is None:
        return None
    recipe = latest_recipe(conn, number)
    state = conn.execute("SELECT * FROM card_exports WHERE color_number = ?", (number,)).fetchone()
    card = {"color": _row(color), "recipe": _row(recipe), "state": _row(state), "ingredients": [],
            "photo_crop_filename": None, "match_tier": None, "variant": "none"}
    if recipe is None:
        return card
    card["ingredients"] = json.loads(recipe["ingredients_json"])
    card["photo_crop_filename"] = inspect_photo.crop_filename(recipe["photo_filename"])
    card["match_tier"] = match_tier(recipe["delta_e"])
    card["variant"] = ("physical_mix" if recipe["physical_mix"] else "photo_only") if recipe["photo_only"] else "mix"
    return card


# ----- Keep / Replace ---------------------------------------------------------------------------------------
def crop_region(path, crop_x, crop_y, crop_size):
    """The square cut from the photo (converted to sRGB, the square clamped to its bounds) and its average color
    '#RRGGBB'. Returns (PIL image, hex). Raises ValueError for a square outside the photo."""
    img = images.to_srgb(Image.open(path))
    w, h = img.size
    x0 = max(0, min(int(round(crop_x)), w))
    y0 = max(0, min(int(round(crop_y)), h))
    x1 = max(0, min(int(round(crop_x + crop_size)), w))
    y1 = max(0, min(int(round(crop_y + crop_size)), h))
    if x1 <= x0 or y1 <= y0:
        raise ValueError("the crop square falls outside the photo")
    region = img.crop((x0, y0, x1, y1))
    return region, mixing.rgb_to_hex(ImageStat.Stat(region).mean)


def crop_and_measure(path, crop_x, crop_y, crop_size, crop_output_path):
    """Crop the photo to crop_output_path and return the average color of the square as '#RRGGBB'.
    Raises ValueError for a square outside the photo."""
    region, hex_value = crop_region(path, crop_x, crop_y, crop_size)
    region.save(crop_output_path, icc_profile=images.SRGB_ICC_BYTES)
    return hex_value


def preview_image(path, max_side=1100):
    """(PIL image no bigger than max_side, (natural width, natural height)) for choosing a crop square: the
    photo converted to sRGB, whatever its format (TIFF included). Raises images.IMAGE_ERRORS for a bad file."""
    img = images.to_srgb(Image.open(path))
    natural = img.size
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    return img, natural


def record_decision(conn, number, state, photos_dir, photo=None, crop=None):
    """Record the card's one decision. "keep" stamps the time and leaves any photo and measurement as they
    were (demoted from authoritative to on file). "replace" takes `photo` (a path) and `crop`
    (x, y, size in the photo's own pixels), keeps the full photo as "<number><ext>" and the crop beside it
    as "<number>_crop.jpg" (replacing earlier ones only once the new crop is proven good), measures the crop
    and records it. The caller commits. Returns {"state", "photo_filename", "measured_hex", "verified_at",
    "original_photo_filename"}. Raises CardError."""
    if state not in ("keep", "replace"):
        raise CardError("unrecognised verification state")
    if conn.execute("SELECT number FROM colors WHERE number = ?", (number,)).fetchone() is None:
        raise CardError(f"no color numbered {number}")
    recipe = latest_recipe(conn, number)
    if recipe is None:
        raise CardError("this color has no recipe -- only mixed colors have a card")
    now = datetime.now().isoformat(timespec="seconds")
    photo_filename, measured_hex = recipe["photo_filename"], recipe["measured_hex"]
    original = recipe["original_photo_filename"]
    if state == "replace":
        if photo is None or not str(photo):
            raise CardError("no photo was attached")
        photo = Path(photo)
        original = photo.name
        try:
            crop_x, crop_y, crop_size = (finite_float(v, 0, 1_000_000) for v in crop)
        except (ValueError, TypeError):
            raise CardError("the crop position is missing or invalid")
        if crop_size <= 0:
            raise CardError("the crop square is empty")
        ext = photo.suffix.lower()
        if ext not in inspect_photo.ALLOWED_EXTENSIONS:
            ext = ".jpg"
        photos_dir = Path(photos_dir)
        photos_dir.mkdir(parents=True, exist_ok=True)
        final_name = f"{number}{ext}"
        final_path = photos_dir / final_name
        crop_final = photos_dir / inspect_photo.crop_filename(final_name)
        temp_path = photos_dir / f".{number}.uploading{ext}"
        temp_crop = photos_dir / f".{number}.uploading_crop{inspect_photo.CROP_EXT}"
        try:
            try:
                temp_path.write_bytes(photo.read_bytes())
                measured_hex = crop_and_measure(temp_path, crop_x, crop_y, crop_size, temp_crop)
            except images.IMAGE_ERRORS as exc:
                raise CardError(f"could not read that photo -- {exc}")
            for old_ext in inspect_photo.ALLOWED_EXTENSIONS:
                for stale_name in (f"{number}{old_ext}", inspect_photo.crop_filename(f"{number}{old_ext}")):
                    stale = photos_dir / stale_name
                    if stale not in (final_path, crop_final):
                        stale.unlink(missing_ok=True)
            temp_path.replace(final_path)
            temp_crop.replace(crop_final)
        finally:
            temp_path.unlink(missing_ok=True)
            temp_crop.unlink(missing_ok=True)
        photo_filename = final_name
    conn.execute("UPDATE recipes SET verification_state = ?, photo_filename = ?, original_photo_filename = ?, "
                 "measured_hex = ?, verified_at = ? WHERE id = ?",
                 (state, photo_filename, original, measured_hex, now, recipe["id"]))
    return {"state": state, "photo_filename": photo_filename, "measured_hex": measured_hex, "verified_at": now,
            "original_photo_filename": original}


# ----- export -----------------------------------------------------------------------------------------------
def card_snapshot(name, hex_value, ingredients_json, verification_state, measured_hex):
    """A comparable snapshot of everything that would change the card (a plain value, so the live color and
    the stored export columns can both be turned into one)."""
    ingredients = json.loads(ingredients_json) if isinstance(ingredients_json, str) else ingredients_json
    return json.dumps({"name": name, "hex": hex_value, "ingredients": ingredients,
                       "verification_state": verification_state, "measured_hex": measured_hex}, sort_keys=True)


def export_card(conn, number, cards_dir, photos_dir, force=False):
    """Write (or reuse) the PDF "<name> rev<N>.pdf" in cards_dir: a new revision only when something on the card
    changed since the last export, unless `force`. The caller commits.
    Returns {"written", "revision", "filename", "message"} (and "exported_at" when written).
    Raises CardError."""
    color = conn.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone()
    if color is None:
        raise CardError(f"no color numbered {number}")
    recipe = latest_recipe(conn, number)
    if recipe is None:
        raise CardError("this color has no recipe -- only mixed colors have a card")
    current = card_snapshot(color["name"], color["hex_value"], recipe["ingredients_json"],
                            recipe["verification_state"], recipe["measured_hex"])
    state = conn.execute("SELECT * FROM card_exports WHERE color_number = ?", (number,)).fetchone()
    if state:
        stored = card_snapshot(state["name_snapshot"], state["hex_snapshot"], state["ingredients_snapshot"],
                               state["verification_state_snapshot"], state["measured_hex_snapshot"])
        changed = stored != current
        revision = state["revision"] + 1 if changed else state["revision"]
    else:
        changed, revision = True, 1
    filename = f"{sanitize_filename(color['name'])} rev{revision}.pdf"
    if not changed and not force:
        return {"written": False, "revision": revision, "filename": filename,
                "message": f'No changes since the last export -- current revision is already "{filename}".'}
    cards_dir = Path(cards_dir)
    cards_dir.mkdir(parents=True, exist_ok=True)
    exported_at = datetime.now().isoformat(timespec="seconds")
    card_pdf.generate_card_pdf(cards_dir / filename, color, recipe, revision, exported_at, photos_dir)
    conn.execute("INSERT OR REPLACE INTO card_exports (color_number, revision, name_snapshot, hex_snapshot, "
                 "ingredients_snapshot, verification_state_snapshot, measured_hex_snapshot, filename, exported_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (number, revision, color["name"], color["hex_value"], recipe["ingredients_json"],
                  recipe["verification_state"], recipe["measured_hex"], filename, exported_at))
    core_colors.log_activity(conn, "card_created", color["name"])
    return {"written": True, "revision": revision, "filename": filename, "exported_at": exported_at,
            "message": f'Saved as "{filename}" in the cards folder.'}
