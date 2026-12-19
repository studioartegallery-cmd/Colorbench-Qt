# rev 1.1
"""
colorbench/core/references.py

Colors are referenced by their "brand-sequence" number in two ways: as real
database columns (recipes.color_number, project_colors.color_number, ...) and
inside saved JSON ingredient lists (recipes.ingredients_json,
card_exports.ingredients_snapshot, extraction_swatches.nearest_json and
recipe_json). Renumber Library used to remap only the columns, so the saved
ingredient lists kept the old numbers: cards printed color numbers that no
longer match the library (and a later new color could reuse an old number).
remap_snapshot_numbers() fixes the JSON side, and
ingredient_reference_count() tells a caller how many saved lists would be
affected by deleting colors, and referenced_numbers() which numbers they still
mention, so that a new color is never given one of them.
"""
import json

# (table, JSON column) pairs that hold saved ingredient/color dictionaries.
JSON_REFERENCE_COLUMNS = [
    ("recipes", "ingredients_json"),
    ("card_exports", "ingredients_snapshot"),
    ("extraction_swatches", "nearest_json"),
    ("extraction_swatches", "recipe_json"),
]


def _is_color_entry(node):
    """A saved ingredient/nearest-color entry: has a number and a name."""
    return isinstance(node, dict) and "number" in node and "name" in node


def _walk(node, visit):
    """Calls visit(entry) for every color entry in a decoded JSON value."""
    if _is_color_entry(node):
        visit(node)
    if isinstance(node, dict):
        for value in node.values():
            _walk(value, visit)
    elif isinstance(node, list):
        for value in node:
            _walk(value, visit)


def _existing_columns(conn):
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    found = []
    for table, column in JSON_REFERENCE_COLUMNS:
        if table not in tables:
            continue
        columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column in columns:
            found.append((table, column))
    return found


def remap_snapshot_numbers(conn, mapping):
    """Rewrites color numbers inside every saved JSON ingredient list.

    mapping: old number -> new number. Entries whose number is not in the
    mapping, and values that are not valid JSON, are left exactly as they
    are. Returns the number of rows changed. The caller owns the
    transaction.
    """
    changed_rows = 0
    mapping = {str(old): str(new) for old, new in mapping.items() if str(old) != str(new)}
    if not mapping:
        return 0
    for table, column in _existing_columns(conn):
        rows = conn.execute(
            f"SELECT rowid, {column} FROM {table} WHERE {column} IS NOT NULL").fetchall()
        for rowid, raw in rows:
            try:
                data = json.loads(raw)
            except (TypeError, ValueError):
                continue
            touched = []

            def visit(entry):
                new = mapping.get(str(entry["number"]))
                if new is not None:
                    touched.append((entry, new))

            _walk(data, visit)
            if not touched:
                continue
            # Apply after the walk, so a swap (A->B, B->A) cannot chain.
            for entry, new in touched:
                entry["number"] = new
            conn.execute(
                f"UPDATE {table} SET {column} = ? WHERE rowid = ?",
                (json.dumps(data), rowid))
            changed_rows += 1
    return changed_rows


def referenced_numbers(conn):
    """Every color number written in any saved ingredient list."""
    found = set()
    for table, column in _existing_columns(conn):
        for (raw,) in conn.execute(f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL"):
            try:
                data = json.loads(raw)
            except (TypeError, ValueError):
                continue
            _walk(data, lambda entry: found.add(str(entry["number"])))
    return found


def ingredient_reference_count(conn, numbers):
    """How many saved ingredient lists mention any of these color numbers."""
    wanted = {str(n) for n in numbers}
    if not wanted:
        return 0
    count = 0
    for table, column in _existing_columns(conn):
        for (raw,) in conn.execute(f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL"):
            try:
                data = json.loads(raw)
            except (TypeError, ValueError):
                continue
            hit = []
            _walk(data, lambda entry: hit.append(1) if str(entry["number"]) in wanted else None)
            if hit:
                count += 1
    return count
