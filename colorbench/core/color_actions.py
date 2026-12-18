# rev 1.0
"""
colorbench/core/color_actions.py

Qt migration step 4s. The actions a selected color offers in the Library and the Palette, without Flask or Qt:

  view_record       what the swatch view shows (electronic and measured values, creation date)
  family_position   every color of this one's family, brand and medium, lightest to darkest
  project_choices   the projects this color could be saved to, and where it already is
  swatch_filename   the file name Save Image uses
"""

from colorbench.core.filenames import sanitize_filename
from colorbench.core.library import effective_medium
from color_guess import hex_to_lab


class ActionError(ValueError):
    """A refusal with a message to show."""


def view_record(conn, number):
    row = conn.execute("SELECT number, name, brand, hex_value, measured_hex, verified_at, created_at FROM colors "
                       "WHERE number = ?", (number,)).fetchone()
    if row is None:
        raise ActionError(f"no color numbered {number}")
    return {k: row[k] for k in row.keys()}


def family_position(conn, number):
    """{"family", "brand", "medium", "selected_number", "colors": [{number, name, brand, hex, lightness}]} with the lightest
    color first. Raises ActionError when the color is unknown or has no family or brand."""
    color = conn.execute("SELECT number, family, medium, brand FROM colors WHERE number = ?", (number,)).fetchone()
    if color is None:
        raise ActionError(f"no color numbered {number}")
    if not color["family"]:
        raise ActionError("this color has no family assigned")
    if not color["brand"]:
        raise ActionError("this color has no brand assigned")
    family, brand, medium = color["family"], color["brand"], effective_medium(color["medium"])
    if medium.lower() == "acrylic":
        rows = conn.execute("SELECT number, name, brand, hex_value FROM colors WHERE family = ? AND brand = ? "
                            "AND (medium = ? OR medium IS NULL)", (family, brand, medium)).fetchall()
    else:
        rows = conn.execute("SELECT number, name, brand, hex_value FROM colors WHERE family = ? AND brand = ? AND medium = ?",
                            (family, brand, medium)).fetchall()
    items = [{"number": r["number"], "name": r["name"], "brand": r["brand"], "hex": r["hex_value"],
              "lightness": round(hex_to_lab(r["hex_value"])[0], 1)} for r in rows]
    items.sort(key=lambda it: it["lightness"], reverse=True)
    return {"family": family, "brand": brand, "medium": medium, "selected_number": number, "colors": items}


def project_choices(conn, number):
    """{"brand", "projects": [{id, name, color_count, already_in, is_open}]}: every project of the color's own brand,
    by name. Raises ActionError when the color is unknown or has no brand."""
    color = conn.execute("SELECT number, brand FROM colors WHERE number = ?", (number,)).fetchone()
    if color is None:
        raise ActionError(f"no color numbered {number}")
    if not color["brand"]:
        raise ActionError("this color has no brand on file")
    settings = conn.execute("SELECT active_project_id FROM settings WHERE id = 1").fetchone()
    open_id = settings["active_project_id"] if settings else None
    rows = conn.execute("""
        SELECT p.id, p.name,
               (SELECT COUNT(*) FROM project_colors pc WHERE pc.project_id = p.id) AS color_count,
               EXISTS(SELECT 1 FROM project_colors pc2 WHERE pc2.project_id = p.id AND pc2.color_number = ?) AS already_in
        FROM projects p WHERE p.brand = ? ORDER BY p.name COLLATE NOCASE
    """, (number, color["brand"])).fetchall()
    return {"brand": color["brand"],
            "projects": [{"id": r["id"], "name": r["name"], "color_count": r["color_count"],
                          "already_in": bool(r["already_in"]), "is_open": r["id"] == open_id} for r in rows]}


def swatch_filename(number, name):
    return sanitize_filename(f"{number} {name}") + ".png"
