# rev 1.4
"""
colorbench/core/projects.py

Qt migration steps 4f and 4l. Projects: a named set of colors of one brand, of which at most one
is open ("active", settings.active_project_id) so "save to project" knows where to put things.

  * a project's identity is its name and brand together: names are unique per brand,
    case-insensitively, and the same name may exist under another brand;
  * a project holds only colors of its own brand, each at most once; removing one only ends the
    membership -- colors are never deleted by anything here;
  * deleting a project removes its memberships, extraction swatches and extraction source image,
    closes it if it was open, and leaves every color where it was;
  * notes are free text, at most NOTES_MAX_WORDS words.
Every refusal raises ProjectError with the message to show.
"""

import json
from datetime import datetime

from colorbench.core import palette as core_palette
from colorbench.core import colors as core_colors

NOTES_MAX_WORDS = 3000
GONE = "That project no longer exists."


class ProjectError(ValueError):
    pass


def word_count(text):
    """Whitespace-separated words, as a word processor counts them."""
    return len((text or "").split())


def set_active_project(conn, project_id):
    """Open a project, or close it (None)."""
    conn.execute("UPDATE settings SET active_project_id = ? WHERE id = 1", (project_id,))


def active_project(conn):
    """The open project as {id, name, brand}, or None. An id that points at a
    project that no longer exists counts as nothing open, and is cleared."""
    row = conn.execute("SELECT active_project_id FROM settings WHERE id = 1").fetchone()
    project_id = row["active_project_id"] if row else None
    if project_id is None:
        return None
    project = conn.execute("SELECT id, name, brand FROM projects WHERE id = ?", (project_id,)).fetchone()
    if project is None:
        set_active_project(conn, None)
        return None
    return {"id": project["id"], "name": project["name"], "brand": project["brand"]}


def list_projects(conn):
    """Projects of the working Brand, by name, each with its color count and whether it
    is the open one: {"brand", "open_project_id", "projects": [{id, name, brand, created_at,
    color_count, is_open}]}."""
    row = conn.execute("SELECT active_brand, active_project_id FROM settings WHERE id = 1").fetchone()
    brand, open_id = (row["active_brand"], row["active_project_id"]) if row else (None, None)
    rows = conn.execute("""
        SELECT p.id, p.name, p.brand, p.created_at,
               (SELECT COUNT(*) FROM project_colors pc WHERE pc.project_id = p.id) AS color_count
        FROM projects p WHERE p.brand = ? ORDER BY p.name COLLATE NOCASE
    """, (brand,)).fetchall()
    return {"brand": brand, "open_project_id": open_id,
            "projects": [{"id": r["id"], "name": r["name"], "brand": r["brand"], "created_at": r["created_at"],
                          "color_count": r["color_count"], "is_open": r["id"] == open_id} for r in rows]}


def get(conn, project_id):
    """One project as {id, name, brand, created_at, notes, extraction_source_image, is_open}, or None."""
    row = conn.execute("SELECT id, name, brand, created_at, notes, extraction_source_image FROM projects WHERE id = ?",
                       (project_id,)).fetchone()
    if row is None:
        return None
    open_id = conn.execute("SELECT active_project_id FROM settings WHERE id = 1").fetchone()
    return {"id": row["id"], "name": row["name"], "brand": row["brand"], "created_at": row["created_at"],
            "notes": row["notes"] or "", "extraction_source_image": row["extraction_source_image"],
            "is_open": bool(open_id) and open_id["active_project_id"] == row["id"]}


def _name_taken(conn, name, brand, except_id=None):
    sql, args = "SELECT 1 FROM projects WHERE LOWER(name) = LOWER(?) AND brand = ?", [name, brand]
    if except_id is not None:
        sql, args = sql + " AND id != ?", args + [except_id]
    return conn.execute(sql, args).fetchone() is not None


def create(conn, name, brand):
    """A new project under `brand`. Returns {id, name, brand, created_at, color_count}."""
    name = (name or "").strip()
    if not name:
        raise ProjectError("A project needs a name.")
    if _name_taken(conn, name, brand):
        raise ProjectError(f'"{name}" already exists for {brand}.')
    now = datetime.now().isoformat(timespec="seconds")
    new_id = conn.execute("INSERT INTO projects (name, brand, created_at) VALUES (?, ?, ?)", (name, brand, now)).lastrowid
    core_colors.log_activity(conn, "project_created", f"{name} ({brand})")
    return {"id": new_id, "name": name, "brand": brand, "created_at": now, "color_count": 0}


def rename(conn, project_id, name):
    """Rename in place; the new name may not clash with another project of the same brand."""
    name = (name or "").strip()
    if not name:
        raise ProjectError("A project needs a name.")
    row = conn.execute("SELECT id, brand FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise ProjectError(GONE)
    if _name_taken(conn, name, row["brand"], except_id=project_id):
        raise ProjectError(f'"{name}" already exists for {row["brand"]}.')
    conn.execute("UPDATE projects SET name = ? WHERE id = ?", (name, project_id))
    return {"id": project_id, "name": name}


def delete(conn, project_id):
    """Delete a project with its memberships and extraction swatches (colors stay), close it if it
    was open. Returns {"was_active", "source_image"}: the project's extraction source image file name
    (None if it has none), to be removed with remove_source_image once the delete is committed.
    Deleting a project that is already gone is not an error."""
    row = conn.execute("SELECT active_project_id FROM settings WHERE id = 1").fetchone()
    was_active = row is not None and row["active_project_id"] == project_id
    project = conn.execute("SELECT name, extraction_source_image FROM projects WHERE id = ?", (project_id,)).fetchone()
    conn.execute("DELETE FROM project_colors WHERE project_id = ?", (project_id,))
    conn.execute("DELETE FROM extraction_swatches WHERE project_id = ?", (project_id,))
    conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    if was_active:
        conn.execute("UPDATE settings SET active_project_id = NULL WHERE id = 1")
    if project is not None:
        core_colors.log_activity(conn, "project_deleted", project["name"])
    return {"was_active": was_active, "source_image": _source_image_of(project, project_id)}


def _source_image_of(project, project_id):
    from pathlib import Path
    name = project["extraction_source_image"] if project is not None else None
    if name and name == f".extraction_source_{project_id}{Path(name).suffix}":
        return name
    return None


def remove_source_image(source_image, photos_dir):
    """After the delete is committed: remove the project's extraction source image file."""
    if source_image:
        (photos_dir / source_image).unlink(missing_ok=True)


def open_project(conn, project_id):
    """Make this the open project. Returns {id, name, brand}."""
    project = conn.execute("SELECT id, name, brand FROM projects WHERE id = ?", (project_id,)).fetchone()
    if project is None:
        raise ProjectError(GONE)
    set_active_project(conn, project_id)
    return {"id": project["id"], "name": project["name"], "brand": project["brand"]}


def close_project(conn):
    set_active_project(conn, None)


def save_notes(conn, project_id, notes):
    """Save the notes (at most NOTES_MAX_WORDS words). Returns the word count."""
    words = word_count(notes)
    if words > NOTES_MAX_WORDS:
        raise ProjectError(f"That's {words} words -- notes are capped at {NOTES_MAX_WORDS}.")
    if conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
        raise ProjectError(GONE)
    conn.execute("UPDATE projects SET notes = ? WHERE id = ?", (notes, project_id))
    return words


def delete_notes(conn, project_id):
    conn.execute("UPDATE projects SET notes = NULL WHERE id = ?", (project_id,))


def add_color(conn, project_id, number):
    """Add a library color of the project's own brand. Adding one already in is a harmless no-op.
    Returns {"added", "already_in", "color_count"}."""
    number = (number or "").strip()
    if not number:
        raise ProjectError("That's not a valid color number.")
    project = conn.execute("SELECT id, name, brand FROM projects WHERE id = ?", (project_id,)).fetchone()
    if project is None:
        raise ProjectError(GONE)
    color = conn.execute("SELECT number, name, brand FROM colors WHERE number = ?", (number,)).fetchone()
    if color is None:
        raise ProjectError(f"No color numbered {number}.")
    if color["brand"] != project["brand"]:
        raise ProjectError(f'That color belongs to {color["brand"]}, not {project["brand"]} -- '
                           f"a project can only hold colors from its own brand.")
    cur = conn.execute("INSERT OR IGNORE INTO project_colors (project_id, color_number, added_at) VALUES (?, ?, ?)",
                       (project_id, number, datetime.now().isoformat(timespec="seconds")))
    if cur.rowcount:
        core_colors.log_activity(conn, "color_added_to_project", f"{color['name']} → {project['name']}")
    count = conn.execute("SELECT COUNT(*) FROM project_colors WHERE project_id = ?", (project_id,)).fetchone()[0]
    return {"added": bool(cur.rowcount), "already_in": not bool(cur.rowcount), "color_count": count}


def remove_color(conn, project_id, number):
    """End a color's membership (the color itself is untouched). Not being a member is fine."""
    number = (number or "").strip()
    if not number:
        raise ProjectError("That's not a valid color number.")
    color = conn.execute("SELECT name FROM colors WHERE number = ?", (number,)).fetchone()
    project = conn.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
    cur = conn.execute("DELETE FROM project_colors WHERE project_id = ? AND color_number = ?", (project_id, number))
    if cur.rowcount and color is not None and project is not None:
        core_colors.log_activity(conn, "color_removed_from_project", f"{color['name']} → {project['name']}")


def member_cards(conn, project_id, wide=None):
    """The project's colors as display cards (see harmony.color_card), oldest addition first, each with
    the latest recipe's delta_e, its match tier ({"key", "label"} or None) and its ingredients (None
    for a color with no recipe)."""
    rows = conn.execute("""
        SELECT c.number, c.name, c.brand, c.hex_value, c.is_custom_mix, c.is_extracted, pc.added_at,
               c.lab_l, c.lab_a, c.lab_b, c.measured_lab_l, c.measured_lab_a, c.measured_lab_b, r.delta_e,
               r.ingredients_json
        FROM project_colors pc
        JOIN colors c ON c.number = pc.color_number
        LEFT JOIN recipes r ON r.id = (SELECT id FROM recipes WHERE color_number = c.number ORDER BY id DESC LIMIT 1)
        WHERE pc.project_id = ?
        ORDER BY pc.added_at, c.name
    """, (project_id,)).fetchall()
    from colorbench.core import harmony, prediction     # imported here: mixing imports this module
    cards = []
    for r in rows:
        card = harmony.color_card({
            "number": r["number"], "name": r["name"], "brand": r["brand"], "hex": r["hex_value"],
            "custom": bool(r["is_custom_mix"]), "extracted": bool(r["is_extracted"]),
            "lab_l": r["lab_l"], "lab_a": r["lab_a"], "lab_b": r["lab_b"],
            "measured_lab_l": r["measured_lab_l"], "measured_lab_a": r["measured_lab_a"],
            "measured_lab_b": r["measured_lab_b"]}, wide)
        card["delta_e"] = r["delta_e"]
        card["ingredients"] = None if r["ingredients_json"] is None else json.loads(r["ingredients_json"])
        card["match_tier"] = None
        if r["delta_e"] is not None:
            key, label = prediction.match_tier(r["delta_e"])
            card["match_tier"] = {"cls": key, "label": label}
        cards.append(card)
    return cards


def extraction_rows(conn, project_id):
    """The project's extraction swatch rows (unreviewed and committed), in swatch order."""
    return conn.execute("SELECT * FROM extraction_swatches WHERE project_id = ? ORDER BY swatch_number",
                        (project_id,)).fetchall()


def stats(conn, project_id):
    """{colors, extracted, pending, shades} counts for the project's header."""
    extracted, pending = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(CASE WHEN COALESCE(added_to_library, 0) = 0 THEN 1 ELSE 0 END), 0) "
        "FROM extraction_swatches WHERE project_id = ?", (project_id,)).fetchone()
    return {"colors": conn.execute("SELECT COUNT(*) FROM project_colors pc JOIN colors c ON c.number = pc.color_number "
                                   "WHERE pc.project_id = ?", (project_id,)).fetchone()[0],
            "extracted": extracted, "pending": pending,
            "shades": conn.execute("SELECT COUNT(*) FROM shades_exports WHERE project_id = ?", (project_id,)).fetchone()[0]}


def addable_colors(conn, project_id, basic_only=False, ignore_custom=False, family="", text=""):
    """Library colors the Add Color picker offers: of the project's brand, not already in it, only the
    Palette when asked, without custom/extracted colors when asked, by family (any case) and by text
    (name, brand or number). Ordered by family then name."""
    project = conn.execute("SELECT brand FROM projects WHERE id = ?", (project_id,)).fetchone()
    if project is None:
        return []
    basic_only = core_palette.limit_to_palette(conn, basic_only, project["brand"], ignore_custom=ignore_custom)
    needle = (text or "").strip().lower()
    out = []
    for r in conn.execute("""
            SELECT number, name, brand, family, hex_value, is_basic, is_custom_mix, is_extracted FROM colors
            WHERE in_brand_library = 1 AND brand = ?
              AND number NOT IN (SELECT color_number FROM project_colors WHERE project_id = ?)
            ORDER BY family, name""", (project["brand"], project_id)):
        if basic_only and not r["is_basic"]:
            continue
        if ignore_custom and (r["is_custom_mix"] or r["is_extracted"]):
            continue
        if family and (r["family"] or "").lower() != family.lower():
            continue
        if needle and needle not in r["name"].lower() and needle not in (r["brand"] or "").lower() \
                and needle not in str(r["number"]):
            continue
        out.append({"number": r["number"], "name": r["name"], "brand": r["brand"] or "", "family": r["family"] or "",
                    "hex_value": r["hex_value"], "custom": bool(r["is_custom_mix"]), "extracted": bool(r["is_extracted"])})
    return out
