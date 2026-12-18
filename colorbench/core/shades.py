# rev 1.1
"""
colorbench/core/shades.py

Qt migration step 4h. Shades: a gradient card between two colors, 20 evenly
spaced steps interpolated in CIE L*a*b* (equal steps read as perceptually equal,
which equal steps in raw RGB do not). Without Flask or Qt:

  * generate: either end is a library color number or a typed hex;
  * save an image (a PNG the caller renders), save a PDF (drawn here, vector),
    save the pair to a project; each records one row per (start, end) pair in
    shades_exports and logs the action;
  * list / delete / remove from project.
Every refusal raises ShadesError with the message to show. Saving needs two
LIBRARY colors (the saved list is keyed on library numbers).

Deviation from the web page: saving an image for two identical colors is refused,
as saving a PDF or a project link already was.
"""

import re
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as pdf_canvas

from color_guess import hex_to_lab, lab_to_hex
from colorbench.core import colors as core_colors
from colorbench.core import projects as core_projects
from colorbench.core.filenames import sanitize_filename
from colorbench.core.pdf_style import PDF_INK, PDF_LINE, PDF_MUTED, PDF_MUTED_LIGHT, pdf_color

SHADES_STEPS = 20
NEED_LIBRARY = "add both colors to the library first -- custom hex colors can't be saved yet"
SAME_COLOR = "start and end need to be two different colors"
GONE = "one of the two colors no longer exists"


class ShadesError(ValueError):
    """A refused action; str(error) is the message to show."""


def normalise_hex(text):
    """'#RRGGBB' upper case from a typed 6-digit hex (the # is optional), else None."""
    text = (text or "").strip()
    if not re.fullmatch(r"#?[0-9A-Fa-f]{6}", text):
        return None
    return ("#" + text.lstrip("#")).upper()


def cielab_gradient(start_hex, end_hex, steps=SHADES_STEPS):
    """`steps` evenly spaced stops between two hex colors, as
    [{index, hex, percent_start, percent_end}] (100/0 at the first stop, 0/100 at the last)."""
    L1, a1, b1 = hex_to_lab(start_hex)
    L2, a2, b2 = hex_to_lab(end_hex)
    result = []
    for i in range(steps):
        t = i / (steps - 1) if steps > 1 else 0
        percent_end = round(t * 100)
        result.append({
            "index": i + 1,
            "hex": lab_to_hex(L1 + (L2 - L1) * t, a1 + (a2 - a1) * t, b1 + (b2 - b1) * t),
            "percent_start": 100 - percent_end,
            "percent_end": percent_end,
        })
    return result


def step_caption(step, start_name, end_name, steps_count=SHADES_STEPS):
    """The share line under a swatch: '100% Start', '30% / 70%' or '100% End'."""
    if step["index"] == 1:
        return f"100% {start_name}"
    if step["index"] == steps_count:
        return f"100% {end_name}"
    return f"{step['percent_start']}% / {step['percent_end']}%"


def filename_stub(start_name, end_name):
    """'TitaniumWhite_to_BlueMarine_20step'."""
    def compact(name):
        return re.sub(r"\s+", "", sanitize_filename(name))
    return f"{compact(start_name)}_to_{compact(end_name)}_{SHADES_STEPS}step"


def _row(conn, number):
    return conn.execute("SELECT number, name, hex_value FROM colors WHERE number = ?", (number,)).fetchone()


def lookup_pair(conn, start_number, end_number):
    """(start_row, end_row) for two library numbers; ShadesError if either is gone."""
    start, end = _row(conn, start_number), _row(conn, end_number)
    if start is None or end is None:
        raise ShadesError(GONE)
    return start, end


def resolve_side(conn, number_raw, hex_raw):
    """One end of a pair from a library number (wins) or a typed hex:
    {number, name, hex_value}, number None for a typed hex."""
    number_raw = (number_raw or "").strip()
    if number_raw:
        row = _row(conn, number_raw)
        if row is None:
            raise ShadesError(GONE)
        return {"number": row["number"], "name": row["name"], "hex_value": row["hex_value"]}
    hex_raw = (hex_raw or "").strip()
    if not re.match(r"^#?[0-9A-Fa-f]{6}$", hex_raw):
        raise ShadesError("choose a start and an end color first")
    if not hex_raw.startswith("#"):
        hex_raw = "#" + hex_raw
    return {"number": None, "name": "Custom hex " + hex_raw.upper(), "hex_value": hex_raw}


def generate(conn, start_number="", start_hex="", end_number="", end_hex=""):
    """The gradient between two colors: {steps_count, steps, start, end}."""
    start = resolve_side(conn, start_number, start_hex)
    end = resolve_side(conn, end_number, end_hex)
    same_library = start["number"] is not None and start["number"] == end["number"]
    same_hex = (start["number"] is None and end["number"] is None
                and start["hex_value"].lower() == end["hex_value"].lower())
    if same_library or same_hex:
        raise ShadesError(SAME_COLOR)
    return {
        "steps_count": SHADES_STEPS,
        "steps": cielab_gradient(start["hex_value"], end["hex_value"], SHADES_STEPS),
        "start": {"number": start["number"], "name": start["name"], "hex": start["hex_value"]},
        "end": {"number": end["number"], "name": end["name"], "hex": end["hex_value"]},
    }


def title_of(data):
    return f"{data['start']['name']} → {data['end']['name']} ({data['steps_count']}-Step CIELAB Gradient)"


# ----- saving -----------------------------------------------------------------------------------------------
def record_export(conn, start_row, end_row, png_filename=None, pdf_filename=None, project_id=None,
                  set_project_id=False, activity_label=None):
    """One row per (start, end) pair in shades_exports. Saving the PNG and the PDF
    of a pair share the row; whatever was not just saved keeps its filename, and the
    project link is only written when set_project_id is True. Every call is logged."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    existing = conn.execute(
        "SELECT png_filename, pdf_filename, project_id FROM shades_exports WHERE start_number = ? AND end_number = ?",
        (start_row["number"], end_row["number"])).fetchone()
    final_png = png_filename if png_filename is not None else (existing["png_filename"] if existing else None)
    final_pdf = pdf_filename if pdf_filename is not None else (existing["pdf_filename"] if existing else None)
    final_project = project_id if set_project_id else (existing["project_id"] if existing else None)
    conn.execute("""
        INSERT INTO shades_exports
            (start_number, start_name, end_number, end_name, steps_count, png_filename, pdf_filename, project_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(start_number, end_number) DO UPDATE SET
            start_name = excluded.start_name, end_name = excluded.end_name, steps_count = excluded.steps_count,
            png_filename = excluded.png_filename, pdf_filename = excluded.pdf_filename,
            project_id = excluded.project_id, created_at = excluded.created_at
    """, (start_row["number"], start_row["name"], end_row["number"], end_row["name"],
          SHADES_STEPS, final_png, final_pdf, final_project, now))
    core_colors.log_activity(conn, "shade_exported", activity_label or f"{start_row['name']} → {end_row['name']}")


def checked_pair(conn, start_number, end_number):
    """Both numbers given, different, and still in the library: (start_row, end_row)."""
    start_number, end_number = (start_number or "").strip(), (end_number or "").strip()
    if not start_number or not end_number:
        raise ShadesError(NEED_LIBRARY)
    if start_number == end_number:
        raise ShadesError(SAME_COLOR)
    return lookup_pair(conn, start_number, end_number)


def save_image(conn, shades_dir, start_number, end_number, write):
    """Save the card as a PNG named after the pair. `write(path)` produces the file
    (the caller renders it). Returns the file name."""
    start, end = checked_pair(conn, start_number, end_number)
    filename = filename_stub(start["name"], end["name"]) + ".png"
    try:
        shades_dir.mkdir(parents=True, exist_ok=True)
        write(shades_dir / filename)
    except OSError as exc:
        raise ShadesError(f"could not save the image -- {exc}")
    record_export(conn, start, end, png_filename=filename)
    return filename


def save_pdf(conn, shades_dir, start_number, end_number):
    """Draw the card as a one-page PDF (vector), recomputed from the colors in the
    library, never from what a screen showed. Returns the file name."""
    start_row, end_row = checked_pair(conn, start_number, end_number)
    start = {"name": start_row["name"], "hex": start_row["hex_value"]}
    end = {"name": end_row["name"], "hex": end_row["hex_value"]}
    steps = cielab_gradient(start["hex"], end["hex"], SHADES_STEPS)
    filename = filename_stub(start["name"], end["name"]) + ".pdf"
    try:
        shades_dir.mkdir(parents=True, exist_ok=True)
        draw_pdf(shades_dir / filename, start, end, steps, SHADES_STEPS)
    except OSError as exc:
        raise ShadesError(f"could not save the PDF -- {exc}")
    record_export(conn, start_row, end_row, pdf_filename=filename)
    return filename


def save_to_project(conn, start_number, end_number, project_id=None):
    """Link the pair to a project (the open one when project_id is None).
    Returns {"project_id", "project_name"}."""
    start, end = checked_pair(conn, start_number, end_number)
    if project_id is not None:
        row = conn.execute("SELECT id, name FROM projects WHERE id = ?", (project_id,)).fetchone()
        project = dict(row) if row else None
    else:
        project = core_projects.active_project(conn)
    if project is None:
        raise ShadesError("no project open and none chosen -- pick a project to save to")
    record_export(conn, start, end, project_id=project["id"], set_project_id=True,
                  activity_label=f"{start['name']} → {end['name']} (saved to {project['name']})")
    return {"project_id": project["id"], "project_name": project["name"]}


# ----- the saved list ------------------------------------------------------------------------------------------
def list_saved(conn, project_id=None, brand=None):
    """Saved shade sets, newest first, with each end's current hex (None if its color was deleted). With `brand`, only
    that brand's (by the start color); a set whose start color is gone shows under every brand, so it is not lost."""
    sql = """
        SELECT se.*, sc.hex_value AS start_hex, ec.hex_value AS end_hex
        FROM shades_exports se
        LEFT JOIN colors sc ON sc.number = se.start_number
        LEFT JOIN colors ec ON ec.number = se.end_number
    """
    if project_id is not None:
        return [dict(r) for r in conn.execute(sql + " WHERE se.project_id = ? ORDER BY se.created_at DESC", (project_id,))]
    where, params = "", ()
    if brand:
        where, params = " WHERE (sc.brand = ? OR sc.number IS NULL)", (brand,)
    return [dict(r) for r in conn.execute(sql + where + " ORDER BY se.created_at DESC", params)]


def delete_saved(conn, shades_dir, export_id):
    """Remove a saved set and whichever of its files still exist (missing files are fine)."""
    row = conn.execute("SELECT * FROM shades_exports WHERE id = ?", (export_id,)).fetchone()
    if row is None:
        raise ShadesError("already deleted")
    for filename in (row["png_filename"], row["pdf_filename"]):
        if filename:
            try:
                (shades_dir / filename).unlink(missing_ok=True)
            except OSError:
                pass                      # in use or inaccessible; the row still clears
    conn.execute("DELETE FROM shades_exports WHERE id = ?", (export_id,))
    core_colors.log_activity(conn, "shade_deleted", f"{row['start_name']} → {row['end_name']}")


def remove_from_project(conn, export_id, project_id):
    """Unlink a saved set from a project (the set and its files stay). Refused if it
    is no longer linked to that project."""
    row = conn.execute("SELECT project_id FROM shades_exports WHERE id = ?", (export_id,)).fetchone()
    if row is None:
        raise ShadesError("that shade set no longer exists")
    if row["project_id"] != project_id:
        raise ShadesError("that shade set is no longer linked to this project")
    conn.execute("UPDATE shades_exports SET project_id = NULL WHERE id = ?", (export_id,))


# ----- the PDF ---------------------------------------------------------------------------------------------------
def draw_pdf(filepath, start, end, steps, steps_count):
    """The gradient card as a single A4 page: vector swatches and text throughout."""
    width, height = A4
    margin = 40
    c = pdf_canvas.Canvas(str(filepath), pagesize=A4)

    c.setFont("TenorSans", 20)
    c.setFillColorRGB(*PDF_INK)
    y = height - margin
    c.drawCentredString(width / 2, y, "StudioArte - Color Bench")
    y -= 36

    c.setFillColorRGB(*PDF_INK)
    line1 = f"{start['name']}  →  {end['name']}"
    line2 = f"({steps_count}-Step CIELAB Gradient)"
    avail_width = width - 2 * margin
    font_size1 = 17
    while c.stringWidth(line1, "Times-Bold", font_size1) > avail_width and font_size1 > 10:
        font_size1 -= 1
    c.setFont("Times-Bold", font_size1)
    c.drawCentredString(width / 2, y, line1)
    y -= font_size1 + 9
    c.setFont("Times-Bold", 13)
    c.drawCentredString(width / 2, y, line2)
    y -= 26

    cols = min(steps_count, 10)
    rows = -(-steps_count // cols)
    gutter = 8
    swatch_w = (avail_width - gutter * (cols - 1)) / cols
    swatch_h = 68
    row_height = swatch_h + 44

    for step in steps:
        i = step["index"] - 1
        x = margin + (i % cols) * (swatch_w + gutter)
        top_y = y - (i // cols) * row_height
        c.setFillColorRGB(*pdf_color(step["hex"]))
        c.setStrokeColorRGB(*PDF_LINE)
        c.rect(x, top_y - swatch_h, swatch_w, swatch_h, stroke=1, fill=1)
        c.setFont("Times-Roman", 7.5)
        c.setFillColorRGB(*PDF_MUTED_LIGHT)
        c.drawString(x, top_y + 3, str(step["index"]))
        c.setFont("Courier", 7.5)
        c.setFillColorRGB(*PDF_INK)
        c.drawString(x, top_y - swatch_h - 12, step["hex"])
        c.setFont("Times-Roman", 7.5)
        c.setFillColorRGB(*PDF_MUTED)
        pct_text = step_caption(step, start["name"], end["name"], steps_count)
        max_chars = int(swatch_w / 3.6)
        if len(pct_text) > max_chars:
            pct_text = pct_text[:max_chars - 1] + "…"
        c.drawString(x, top_y - swatch_h - 24, pct_text)

    grid_bottom = y - (rows - 1) * row_height - swatch_h
    c.setFont("Times-Italic", 9)
    c.setFillColorRGB(*PDF_MUTED)
    c.drawCentredString(width / 2, grid_bottom - 44, "CIELAB interpolation for a perceptually uniform gradient.")
    c.setFont("Times-Roman", 9.5)
    c.setFillColorRGB(*PDF_INK)
    c.drawString(margin, grid_bottom - 64, f"Start: {start['name']} ({start['hex']})")
    c.drawRightString(width - margin, grid_bottom - 64, f"End: {end['name']} ({end['hex']})")
    c.showPage()
    c.save()
