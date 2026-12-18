# rev 1.1
"""
colorbench/core/search.py

Qt migration step 4d. Global Search, without Flask: the same six categories
and rules as the web page's /api/search.

  * case-insensitive substring match; % and _ typed by the person are literal;
  * a term starting with "#" is a hex fragment and matches only hex_value (and
    pending extraction swatches' hex); any other term never matches inside a hex;
  * Recipes, Shades and Projects return nothing for a hex term;
  * Library, Custom and Extracted partition the colors table (Extracted wins);
  * an empty term runs no query and returns empty lists.

Each result is {label, subtitle, hex, target}. `target` says where opening the
result goes instead of a web link: {"page": "library", "number": ...},
{"page": "project", "id": ...} or {"page": "shades", "id": ...}.
"""

import json

import color_guess
import mix_naming

CATEGORIES = ("library", "custom", "extracted", "recipes", "shades", "projects")
AREAS = ("all",) + CATEGORIES
TEXT_COLUMNS = ("name", "brand", "family", "pigment_code", "medium")
_ESC = "\\"


def escape_like(term):
    return term.replace(_ESC, _ESC * 2).replace("%", _ESC + "%").replace("_", _ESC + "_")


def normalise_area(area):
    area = (area or "all").strip().lower()
    return area if area in AREAS else "all"


def _suggested_name(row):
    if row["lab_l"] is not None:
        lab = (row["lab_l"], row["lab_a"], row["lab_b"])
    else:
        lab = color_guess.hex_to_lab(row["hex_value"])
    L, C, h = color_guess.lab_to_lch(*lab)
    return mix_naming.generate_color_name(L, C, h, row["family"])


def _color_result(row):
    return {
        "label": f"#{row['number']} — {row['name']}",
        "subtitle": " · ".join(p for p in (row["brand"], row["family"]) if p),
        "hex": row["hex_value"],
        "target": {"page": "library", "number": row["number"]},
    }


def run_search(conn, term, area="all", medium=None, brand=None):
    """{category: [result]}. With `brand` (the working brand) only its colors, recipes, shade sets and projects are
    searched; `medium` narrows the colors the same way the Library does."""
    area = normalise_area(area)
    wanted = CATEGORIES if area == "all" else (area,)
    term = (term or "").strip()
    if not term:
        return {cat: [] for cat in wanted}

    is_hex = term.startswith("#")
    like = "%" + escape_like(term) + "%"
    lower = term.lower()
    results = {}

    def colors(extra_where):
        if is_hex:
            where, params = f"({extra_where}) AND hex_value LIKE ? ESCAPE '\\'", (like,)
        else:
            text = " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in TEXT_COLUMNS)
            where, params = f"({extra_where}) AND ({text})", (like,) * len(TEXT_COLUMNS)
        if brand:
            where, params = f"({where}) AND brand = ?", params + (brand,)
        if medium:
            where, params = f"({where}) AND COALESCE(medium, 'Acrylic') = ?", params + (medium,)
        rows = conn.execute(
            "SELECT number, name, brand, family, hex_value, pigment_code, medium "
            f"FROM colors WHERE {where} ORDER BY name COLLATE NOCASE", params).fetchall()
        return [_color_result(r) for r in rows]

    if "library" in wanted:
        results["library"] = colors(
            "(is_custom_mix IS NULL OR is_custom_mix = 0) AND (is_extracted IS NULL OR is_extracted = 0)")
    if "custom" in wanted:
        results["custom"] = colors("is_custom_mix = 1")
    if "extracted" in wanted:
        found = colors("is_extracted = 1")
        pending = conn.execute(
            "SELECT es.*, p.name AS project_name FROM extraction_swatches es "
            "JOIN projects p ON p.id = es.project_id WHERE es.added_to_library = 0 "
            "AND (? IS NULL OR p.brand = ?)", (brand, brand)).fetchall()
        for r in pending:
            name = _suggested_name(r)
            if is_hex:
                hit = bool(r["hex_value"]) and lower in r["hex_value"].lower()
            else:
                hit = lower in (r["family"] or "").lower() or lower in (name or "").lower()
            if hit:
                found.append({"label": name, "subtitle": f"pending in {r['project_name']}",
                              "hex": r["hex_value"], "target": {"page": "project", "id": r["project_id"]}})
        results["extracted"] = found
    if "recipes" in wanted:
        out = []
        if not is_hex:
            rows = conn.execute(
                "SELECT r.id, r.color_number, r.ingredients_json, c.name, c.hex_value "
                "FROM recipes r JOIN colors c ON c.number = r.color_number WHERE (? IS NULL OR c.brand = ?)",
                (brand, brand)).fetchall()
            for row in rows:
                try:
                    ingredients = json.loads(row["ingredients_json"]) if row["ingredients_json"] else []
                except (TypeError, ValueError):
                    ingredients = []
                hit = next((i for i in ingredients if lower in (i.get("name") or "").lower()), None)
                if hit:
                    out.append({"label": f"#{row['color_number']} — {row['name']}",
                                "subtitle": f"made with {hit['name']}", "hex": row["hex_value"],
                                "target": {"page": "library", "number": row["color_number"]}})
        results["recipes"] = out
    if "shades" in wanted:
        out = []
        if not is_hex:
            rows = conn.execute(
                "SELECT se.id, se.start_name, se.end_name, se.steps_count, se.project_id FROM shades_exports se "
                "LEFT JOIN colors sc ON sc.number = se.start_number "
                "WHERE (se.start_name LIKE ? ESCAPE '\\' OR se.end_name LIKE ? ESCAPE '\\') "
                "AND (? IS NULL OR sc.brand = ? OR sc.number IS NULL)", (like, like, brand, brand)).fetchall()
            for r in rows:
                target = ({"page": "project", "id": r["project_id"]} if r["project_id"]
                          else {"page": "shades", "id": r["id"]})
                out.append({"label": f"{r['start_name']} → {r['end_name']}",
                            "subtitle": f"{r['steps_count']} steps", "hex": None, "target": target})
        results["shades"] = out
    if "projects" in wanted:
        out = []
        if not is_hex:
            rows = conn.execute(
                "SELECT id, name, brand FROM projects WHERE (name LIKE ? ESCAPE '\\' OR notes LIKE ? ESCAPE '\\') "
                "AND (? IS NULL OR brand = ?)", (like, like, brand, brand)).fetchall()
            out = [{"label": r["name"], "subtitle": r["brand"] or "", "hex": None,
                    "target": {"page": "project", "id": r["id"]}} for r in rows]
        results["projects"] = out
    return results
