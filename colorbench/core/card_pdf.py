# rev 1.0
"""
colorbench/core/card_pdf.py

Qt migration step 4p. The Color Card as a one-page A4 PDF (moved out of app.py unchanged): title, the
Predicted or Measured swatch (what the card's decision makes official), match quality, Kept/Replaced,
ingredients, letterhead, version and revision stamp.
"""

import json
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas as pdf_canvas

from colorbench.core import inspect_photo
from colorbench.core.mixing import hex_to_rgb
from colorbench.core.pdf_style import PDF_INK, PDF_LINE, PDF_MUTED, PDF_MUTED_LIGHT
from colorbench.core.version import APP_VERSION


def match_tier(de):
    """{"cls", "label"} for a recipe's delta E against its target, or None when there is none."""
    if de is None:
        return None
    from colorbench.core import prediction
    cls, label = prediction.match_tier(de)
    return {"cls": cls, "label": label}


def draw_wrapped(c, text, x, top_y, font, size, max_width, color, leading=None):
    """Draws text word-wrapped to max_width, first line's baseline at
    top_y. Returns the y just below the last line drawn."""
    if not text:
        return top_y
    leading = leading or size * 1.35
    c.setFont(font, size)
    c.setFillColorRGB(*color)
    y = top_y
    for line in simpleSplit(text, font, size, max_width):
        c.drawString(x, y, line)
        y -= leading
    return y


def draw_swatch_block(c, x, top_y, size, label, hex_text, note_text, info_x, info_width,
                        fill_color=None, image_path=None, dashed_empty=False):
    """One Predicted/Measured block: the small uppercase label, a
    rounded swatch square (flat color, an embedded photo cropped to
    cover it, or a dashed empty placeholder), and a hex value + note
    beside it. Returns the y at the bottom of the swatch, so the
    caller can stack the next block underneath."""
    radius = 10
    c.setFont("Times-Roman", 8.5)
    c.setFillColorRGB(*PDF_MUTED_LIGHT)
    c.drawString(x, top_y, label.upper())
    swatch_top = top_y - 16
    swatch_bottom = swatch_top - size

    if image_path is not None:
        # Cropped square photos are already square by design (the crop
        # dialog is square-only), but scale-to-cover + clip handles a
        # non-square source gracefully too, the same way CSS object-fit:
        # cover does on the web page.
        c.saveState()
        p = c.beginPath()
        p.roundRect(x, swatch_bottom, size, size, radius)
        c.clipPath(p, stroke=0, fill=0)
        img = ImageReader(str(image_path))
        iw, ih = img.getSize()
        scale = max(size / iw, size / ih)
        dw, dh = iw * scale, ih * scale
        c.drawImage(img, x + (size - dw) / 2, swatch_bottom + (size - dh) / 2, dw, dh)
        c.restoreState()
        c.setStrokeColorRGB(*PDF_LINE)
        c.roundRect(x, swatch_bottom, size, size, radius, fill=0, stroke=1)
    elif dashed_empty:
        c.saveState()
        c.setDash(3, 3)
        c.setStrokeColorRGB(*PDF_LINE)
        c.roundRect(x, swatch_bottom, size, size, radius, fill=0, stroke=1)
        c.setDash()
        c.setFont("Times-Italic", 9)
        c.setFillColorRGB(*PDF_MUTED_LIGHT)
        c.drawCentredString(x + size / 2, swatch_bottom + size / 2 - 3, "no photo yet")
        c.restoreState()
    else:
        r, g, b = hex_to_rgb(fill_color)
        c.setFillColorRGB(r / 255, g / 255, b / 255)
        c.setStrokeColorRGB(*PDF_LINE)
        c.roundRect(x, swatch_bottom, size, size, radius, fill=1, stroke=1)

    c.setFont("Times-Bold", 13)
    c.setFillColorRGB(*PDF_INK)
    c.drawString(info_x, swatch_top - 6, hex_text)
    draw_wrapped(c, note_text, info_x, swatch_top - 26, "Times-Roman", 10, info_width, PDF_MUTED)

    return swatch_bottom


def generate_card_pdf(filepath, color, recipe, revision, exported_at, photos_dir):
    """Draws one card, one page, to filepath -- meant to look like the
    on-screen card itself, minus the six buttons that only make sense
    on a page you can click (Keep, Replace, Save this card, Exit,
    Export PDF, Force reprint). Title, the Predicted swatch (always
    the mixbox result, labeled same as on screen), the Measured swatch
    (the real photo if one's been taken, the same empty placeholder if
    not -- driven by whether a photo file exists, exactly like the web
    page, not by the keep/replace state alone, since a photo from an
    earlier Replace still shows even after a later Keep), which of the
    two is official, ingredients, and finally the letterhead/version/
    copyright Enrico asked for alongside the existing revision stamp."""
    ingredients = json.loads(recipe["ingredients_json"])
    width, height = A4
    margin = 50
    swatch_size = 220

    c = pdf_canvas.Canvas(str(filepath), pagesize=A4)

    # Letterhead, top right
    c.setFont("Times-Italic", 10)
    c.setFillColorRGB(*PDF_MUTED)
    c.drawRightString(width - margin, height - margin + 6, "StudioArte - Color Bench")

    # Title
    c.setFont("Times-Bold", 22)
    c.setFillColorRGB(*PDF_INK)
    y = height - margin
    c.drawString(margin, y, color["name"])
    y -= 22

    # Card number + creation date
    c.setFont("Times-Italic", 11)
    c.setFillColorRGB(*PDF_MUTED)
    created = recipe["created_at"] or ""
    c.drawString(margin, y, f"Card #{color['number']}   --   created {created}")
    y -= 36

    info_x = margin + swatch_size + 30
    info_width = width - margin - info_x

    photo_only = bool(recipe["photo_only"]) if "photo_only" in recipe.keys() else False
    physical_mix = bool(recipe["physical_mix"]) if "physical_mix" in recipe.keys() else False

    if photo_only:
        # Request 3.3, revised per feedback: no Predicted block and no
        # Kept/Replaced line (there was never a decision to make, the
        # photo is always authoritative) -- but the suggested recipe
        # and its match quality DO stay, in full, same as an ordinary
        # mix's card. Everything Prediction found gets written down.
        photo_crop_filename = inspect_photo.crop_filename(recipe["photo_filename"]) if recipe["photo_filename"] else None
        photo_path = Path(photos_dir) / photo_crop_filename if photo_crop_filename else None
        if physical_mix:
            # goal_colorimeter_card_fixes.md item 2 -- this path may
            # have no photo at all (the CSV case) or one that's only
            # supporting reference, not the authoritative display, so
            # the swatch itself always paints as a plain color box from
            # the value Enrico actually chose, never the photo-or-
            # dashed-placeholder treatment genuine Inspect+Accept cards
            # use below. The PDF keeps this simple (no secondary photo
            # panel, unlike the on-screen card) -- a print export is
            # already a condensed record, not the live page.
            note = f"Measured on {recipe['verified_at']}." if recipe["verified_at"] else "Measured."
            y = draw_swatch_block(
                c, margin, y, swatch_size, "Measured",
                recipe["measured_hex"] or color["hex_value"],
                note,
                info_x, info_width,
                fill_color=recipe["measured_hex"] or color["hex_value"],
            )
        elif photo_path and photo_path.exists():
            note = f"Catalogued from a photograph on {recipe['verified_at']}." if recipe["verified_at"] else "Catalogued from a photograph."
            original_name = recipe["original_photo_filename"] if "original_photo_filename" in recipe.keys() else None
            if original_name:
                note += f" Source: {original_name}."
            y = draw_swatch_block(
                c, margin, y, swatch_size, "Measured by photo",
                recipe["measured_hex"] or color["hex_value"],
                note,
                info_x, info_width,
                image_path=photo_path,
            )
        else:
            y = draw_swatch_block(
                c, margin, y, swatch_size, "Measured by photo",
                recipe["measured_hex"] or color["hex_value"],
                "",
                info_x, info_width,
                dashed_empty=True,
            )
        y -= 20

        # Suggested recipe's match quality, if Accept was used after a
        # Suggest result -- same badge wording as the Prediction page.
        de = recipe["delta_e"] if "delta_e" in recipe.keys() else None
        tier = match_tier(de)
        if tier:
            c.setFont("Times-Italic", 10)
            c.setFillColorRGB(*PDF_MUTED)
            achieved = recipe["achieved_hex"] if "achieved_hex" in recipe.keys() else None
            c.drawString(margin, y, f"Suggested recipe achieves {achieved} -- {tier['label']}, \u0394E {de}")
            y -= 26
        else:
            y -= 6

        # Ingredients -- the same list a normal mix's card shows,
        # since feedback on the first version of this asked for the
        # full recipe to stay visible, not be hidden.
        c.setFont("Times-Roman", 12)
        c.setFillColorRGB(*PDF_MUTED)
        c.drawString(margin, y, "Ingredients")
        y -= 22
        sw = 16
        for ing in ingredients:
            r, g, b = hex_to_rgb(ing["hex"])
            c.setFillColorRGB(r / 255, g / 255, b / 255)
            c.setStrokeColorRGB(*PDF_LINE)
            c.roundRect(margin, y - sw + 3, sw, sw, 3, fill=1, stroke=1)
            c.setFillColorRGB(*PDF_INK)
            c.setFont("Times-Roman", 10)
            label = f"#{ing['number']} {ing['name']}"
            if ing.get("brand"):
                label += f" ({ing['brand']})"
            label += f"  --  {ing['percentage']}%"
            c.drawString(margin + sw + 10, y - sw + 7, label)
            y -= sw + 12
        if not ingredients:
            c.setFont("Times-Italic", 10)
            c.setFillColorRGB(*PDF_MUTED_LIGHT)
            c.drawString(margin, y, "No recipe -- Accept was used without a Suggest result.")
            y -= sw + 12

        y -= 10
    else:
        # Exactly one swatch block, chosen by the Keep/Replace decision
        # already made on the card page -- the PDF is a printed record
        # of that choice, not the decision itself. The live card page
        # keeps showing both possibilities so there's still something
        # to decide between; the PDF only ever shows the one that was
        # picked (or Predicted, the sensible default, if nothing's
        # been decided yet).
        vstate = recipe["verification_state"] if "verification_state" in recipe.keys() else None
        photo_crop_filename = inspect_photo.crop_filename(recipe["photo_filename"]) if recipe["photo_filename"] else None
        photo_path = Path(photos_dir) / photo_crop_filename if photo_crop_filename else None

        if vstate == "replace" and photo_path and photo_path.exists():
            # Replaced with a real photo -- from here on this card
            # looks exactly like one that came from Inspect, because
            # as far as the printed record is concerned, it is the
            # same thing: a real, photographed color.
            replace_note = f"Verified {recipe['verified_at']}." if recipe["verified_at"] else ""
            replace_original_name = recipe["original_photo_filename"] if "original_photo_filename" in recipe.keys() else None
            if replace_original_name:
                replace_note = (replace_note + f" Source: {replace_original_name}.").strip()
            y = draw_swatch_block(
                c, margin, y, swatch_size, "Measured by photo",
                recipe["measured_hex"] or color["hex_value"],
                replace_note,
                info_x, info_width,
                image_path=photo_path,
            )
        else:
            # Kept, or not yet decided -- the predicted, mixbox-computed
            # color is what's official. No photo block at all: printing
            # an empty dashed placeholder here would just be inviting a
            # comparison that was never made.
            y = draw_swatch_block(
                c, margin, y, swatch_size, "Predicted",
                color["hex_value"],
                "Computed by mixbox from the recipe. Never changes, whatever you decide on the card.",
                info_x, info_width,
                fill_color=color["hex_value"],
            )
        y -= 20

        # Match against a target, if there is one -- set when Accept
        # was used after a Suggest result with no photo behind it (the
        # "found this color somewhere, no real paint to photograph"
        # case). An ordinary Mixer mix has no target at all -- nothing
        # to compare against, so nothing prints here for those, same
        # as before. This is independent of which block is shown above:
        # it's always the recipe's own fidelity to the original target,
        # whether the card ended up Kept or Replaced.
        de = recipe["delta_e"] if "delta_e" in recipe.keys() else None
        tier = match_tier(de)
        if tier:
            c.setFont("Times-Italic", 10)
            c.setFillColorRGB(*PDF_MUTED)
            achieved = recipe["achieved_hex"] if "achieved_hex" in recipe.keys() else None
            target = recipe["target_hex"] if "target_hex" in recipe.keys() else None
            if target:
                c.drawString(margin, y, f"Suggested recipe achieves {achieved} against target {target} -- {tier['label']}, \u0394E {de}")
            else:
                c.drawString(margin, y, f"Suggested recipe achieves {achieved} -- {tier['label']}, \u0394E {de}")
            y -= 26
        else:
            y -= 10

        # Kept / Replaced -- worth keeping on paper as an explicit
        # label, even though which block got drawn above already says
        # the same thing -- a plain word is easier to notice at a
        # glance than inferring it from which swatch is which.
        if vstate in ("keep", "replace"):
            c.setFont("Times-Italic", 10)
            c.setFillColorRGB(*PDF_MUTED)
            c.drawString(margin, y, "Kept" if vstate == "keep" else "Replaced")
            y -= 26
        else:
            y -= 6

        # Ingredients
        c.setFont("Times-Roman", 12)
        c.setFillColorRGB(*PDF_MUTED)
        c.drawString(margin, y, "Ingredients")
        y -= 22
        sw = 16
        for ing in ingredients:
            r, g, b = hex_to_rgb(ing["hex"])
            c.setFillColorRGB(r / 255, g / 255, b / 255)
            c.setStrokeColorRGB(*PDF_LINE)
            c.roundRect(margin, y - sw + 3, sw, sw, 3, fill=1, stroke=1)
            c.setFillColorRGB(*PDF_INK)
            c.setFont("Times-Roman", 10)
            label = f"#{ing['number']} {ing['name']}"
            if ing.get("brand"):
                label += f" ({ing['brand']})"
            # Same formatting the web page gets for free from Jinja just
            # printing the stored number -- 100.0, not :g's trimmed 100.
            label += f"  --  {ing['percentage']}%"
            c.drawString(margin + sw + 10, y - sw + 7, label)
            y -= sw + 12

        y -= 10

    # Bottom left: explicit application release (independent from the
    # app.py file revision) and a copyright line underneath it.
    app_version = APP_VERSION
    c.setFont("Times-Roman", 8)
    c.setFillColorRGB(*PDF_MUTED)
    c.drawString(margin, margin / 2 + 12, f"Ver. {app_version}")
    c.setFont("Times-Roman", 7)
    c.setFillColorRGB(*PDF_MUTED_LIGHT)
    c.drawString(margin, margin / 2, "\u00a9 2026 StudioArte. All rights reserved.")

    # Bottom right: revision / export stamp, unchanged in spirit
    c.setFont("Times-Roman", 8)
    c.setFillColorRGB(*PDF_MUTED)
    c.drawRightString(width - margin, margin / 2, f"rev {revision}   --   exported {exported_at}")

    c.showPage()
    c.save()
