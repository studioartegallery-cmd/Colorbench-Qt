# rev 1.1
"""
colorbench/core/measurement.py

Qt migration step 4o. Recording a measured value for a library color, without Flask or Qt. Under the
"measured is truth" model these only record the raw reading (measured_*, verified_at); pulling the reading
into the color's own hex/Lab/Munsell, and keeping it, is the edit dialog's Save. The first time a color is
ever verified its catalog value is frozen as the Electronic snapshot (electronic_*), which Delete restores.

  record_photo     a calibration photo (whole-image average), kept in calibration_dir as "<number><ext>"
  record_reading   an instrument reading (hex plus optional Lab), e.g. from a Color Muse CSV
  parse_colormuse_csv   the one data row of a Color Muse export: a plain reading, or a standard/sample pair
  delete_calibration    clear the reading, the photo and the snapshot; restore hex/Munsell from the snapshot
  set_physical_mix      pair a physical paint mix with the reading as a measured (photo_only) card
"""

import json
import re
from datetime import datetime
from pathlib import Path

from color_guess import hex_to_lab, lab_to_munsell
from colorbench.core import images, inspect_photo, mixing
from colorbench.core.library import effective_medium
from colorbench.core.validation import finite_float

ALLOWED_EXTENSIONS = inspect_photo.ALLOWED_EXTENSIONS


class MeasurementError(ValueError):
    pass


def _color(conn, number, columns="number"):
    row = conn.execute(f"SELECT {columns} FROM colors WHERE number = ?", (number,)).fetchone()
    if row is None:
        raise MeasurementError(f"no color numbered {number}")
    return row


def ensure_electronic_snapshot(conn, number):
    """Freeze hex_value/munsell (and their Lab) as the Electronic snapshot, the first time only."""
    row = conn.execute("SELECT hex_value, munsell, electronic_hex FROM colors WHERE number = ?", (number,)).fetchone()
    if row is None or row["electronic_hex"] is not None:
        return
    eL, ea, eb = hex_to_lab(row["hex_value"])
    conn.execute("UPDATE colors SET electronic_hex = ?, electronic_lab_l = ?, electronic_lab_a = ?, "
                 "electronic_lab_b = ?, electronic_munsell = ? WHERE number = ?",
                 (row["hex_value"], round(eL, 2), round(ea, 2), round(eb, 2), row["munsell"], number))


def _snapshot(conn, number):
    row = conn.execute("SELECT electronic_hex, electronic_munsell FROM colors WHERE number = ?", (number,)).fetchone()
    return {} if row is None else {"electronic_hex": row["electronic_hex"], "electronic_munsell": row["electronic_munsell"]}


def _result(conn, number, hex_value, lab, munsell, now):
    out = {"measured_hex": hex_value, "verified_at": now,
           "measured_lab": {"L": round(lab[0], 2), "a": round(lab[1], 2), "b": round(lab[2], 2)},
           "measured_munsell": munsell}
    out.update(_snapshot(conn, number))
    return out


def record_photo(conn, number, photo_path, calibration_dir):
    """Measure a calibration photo and record it. The caller commits. Returns the reading
    ({measured_hex, verified_at, measured_lab, measured_munsell, electronic_hex, electronic_munsell}).
    A bad photo never destroys an earlier one (it is measured under a temporary name first).
    Raises MeasurementError."""
    _color(conn, number)
    photo_path = Path(photo_path)
    ext = photo_path.suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        ext = ".jpg"
    ensure_electronic_snapshot(conn, number)
    calibration_dir = Path(calibration_dir)
    calibration_dir.mkdir(parents=True, exist_ok=True)
    final_name = f"{number}{ext}"
    final_path = calibration_dir / final_name
    temp_path = calibration_dir / f".{number}.uploading{ext}"
    try:
        temp_path.write_bytes(photo_path.read_bytes())
        try:
            measured = inspect_photo.measure_image(temp_path)
        except images.IMAGE_ERRORS as exc:
            raise MeasurementError(f"could not read that photo -- {exc}")
        for old_ext in ALLOWED_EXTENSIONS:
            stale = calibration_dir / f"{number}{old_ext}"
            if stale != final_path:
                stale.unlink(missing_ok=True)
        temp_path.replace(final_path)
    finally:
        temp_path.unlink(missing_ok=True)
    mL, ma, mb = hex_to_lab(measured)
    munsell = lab_to_munsell(mL, ma, mb)
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("UPDATE colors SET measured_hex = ?, measured_lab_l = ?, measured_lab_a = ?, measured_lab_b = ?, "
                 "measured_munsell = ?, calibration_photo_filename = ?, verified_at = ? WHERE number = ?",
                 (measured, round(mL, 2), round(ma, 2), round(mb, 2), munsell, final_name, now, number))
    return _result(conn, number, measured, (mL, ma, mb), munsell, now)


def normalise_hex(value):
    """'#RRGGBB' upper-case from 'rrggbb' or '#rrggbb'; None when it is not a hex color."""
    value = (value or "").strip()
    if not re.fullmatch(r"#?[0-9A-Fa-f]{6}", value):
        return None
    return ("" if value.startswith("#") else "#") + value.upper()


def record_reading(conn, number, hex_value, lab=None):
    """Record an instrument reading: hex, and its own Lab when given (all three, in range), else the Lab
    derived from the hex. The calibration photo, if any, is left alone. The caller commits.
    Raises MeasurementError."""
    hex_value = normalise_hex(hex_value)
    if hex_value is None:
        raise MeasurementError("not a valid hex color")
    try:
        L, a, b = lab
        L, a, b = finite_float(L, 0, 100), finite_float(a, -200, 200), finite_float(b, -200, 200)
    except (ValueError, TypeError):
        L, a, b = hex_to_lab(hex_value)
    munsell = lab_to_munsell(L, a, b)
    _color(conn, number)
    ensure_electronic_snapshot(conn, number)
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("UPDATE colors SET measured_hex = ?, measured_lab_l = ?, measured_lab_a = ?, measured_lab_b = ?, "
                 "measured_munsell = ?, verified_at = ? WHERE number = ?",
                 (hex_value, round(L, 2), round(a, 2), round(b, 2), munsell, now, number))
    return _result(conn, number, hex_value, (L, a, b), munsell, now)


def parse_colormuse_csv(text):
    """Read a Color Muse export (header row, then one data row), D65 / 10 degree columns.
    {"ok": True, "compare": False, "hex", "L", "a", "b"} for a plain reading (hex None when unreadable),
    {"ok": True, "compare": True, "std": {...}, "smp": {...}} for a standard/sample pair, or
    {"ok": False, "error"}. L/a/b are the file's text (the recorder validates them)."""
    lines = [l for l in text.replace("\r", "").split("\n") if l]
    if len(lines) < 2:
        return {"ok": False, "error": "That file has no data row."}
    headers, cells = lines[0].split(","), lines[1].split(",")
    col = {h: (cells[i] if i < len(cells) else None) for i, h in enumerate(headers)}
    if "std_D65_10_hex" in col and "smp_D65_10_hex" in col:
        return {"ok": True, "compare": True,
                "std": {"L": col.get("std_D65_10_L"), "a": col.get("std_D65_10_a"), "b": col.get("std_D65_10_b"),
                        "hex": normalise_hex(col["std_D65_10_hex"])},
                "smp": {"L": col.get("smp_D65_10_L"), "a": col.get("smp_D65_10_a"), "b": col.get("smp_D65_10_b"),
                        "hex": normalise_hex(col["smp_D65_10_hex"])}}
    if "D65_10_hex" in col:
        return {"ok": True, "compare": False, "hex": normalise_hex(col["D65_10_hex"]),
                "L": col.get("D65_10_L"), "a": col.get("D65_10_a"), "b": col.get("D65_10_b")}
    return {"ok": False, "error": "Couldn't find D65 10° Lab columns in that file -- is it a Color Muse export?"}


def delete_calibration(conn, number, calibration_dir):
    """Clear the reading, photo and Electronic snapshot, restoring hex/Munsell from the snapshot (colors
    verified before snapshots existed keep what they have). The caller commits.
    Returns {"hex_value", "munsell"}. Raises MeasurementError."""
    row = _color(conn, number, "calibration_photo_filename, electronic_hex, electronic_munsell, hex_value, munsell")
    if row["calibration_photo_filename"]:
        (Path(calibration_dir) / row["calibration_photo_filename"]).unlink(missing_ok=True)
    restored_hex = row["electronic_hex"] or row["hex_value"]
    restored_munsell = row["electronic_munsell"] if row["electronic_hex"] else row["munsell"]
    conn.execute("UPDATE colors SET hex_value = ?, munsell = ?, measured_hex = NULL, measured_lab_l = NULL, "
                 "measured_lab_a = NULL, measured_lab_b = NULL, measured_munsell = NULL, electronic_hex = NULL, "
                 "electronic_lab_l = NULL, electronic_lab_a = NULL, electronic_lab_b = NULL, "
                 "electronic_munsell = NULL, calibration_photo_filename = NULL, verified_at = NULL WHERE number = ?",
                 (restored_hex, restored_munsell, number))
    return {"hex_value": restored_hex, "munsell": restored_munsell}


def set_physical_mix(conn, number, slots, calibration_dir, photos_dir):
    """Record the physical paint mix behind a measured color as a measured (photo_only, physical_mix) card.
    `slots` are (number, percentage) text pairs. Needs a reading and no recipe yet. The reading's hex, Lab
    time and photo (promoted from the calibration photo, if any) are copied at this moment. The caller
    commits. Returns the ingredients. Raises MeasurementError."""
    color = _color(conn, number, "number, medium, brand, measured_hex, verified_at")
    if not color["measured_hex"]:
        raise MeasurementError("this color has no measured calibration data yet")
    if conn.execute("SELECT id FROM recipes WHERE color_number = ?", (number,)).fetchone():
        raise MeasurementError("this color already has a recipe")
    try:
        ingredients, _ = mixing.slots_to_ingredients(conn, slots, effective_medium(color["medium"]),
                                                     brand=color["brand"])
    except ValueError as exc:
        raise MeasurementError(str(exc))
    if not ingredients:
        raise MeasurementError("enter at least one ingredient")
    photo_filename = None
    for ext in sorted(ALLOWED_EXTENSIONS):
        source = Path(calibration_dir) / f"{number}{ext}"
        if source.exists():
            photo_filename = inspect_photo.promote_photo(source, number, photos_dir)
            break
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_filename, measured_hex, "
                 "verified_at, photo_only, physical_mix) VALUES (?, ?, ?, ?, ?, ?, 1, 1)",
                 (number, now, json.dumps(ingredients), photo_filename, color["measured_hex"], color["verified_at"]))
    return ingredients
