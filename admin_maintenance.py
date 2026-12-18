# rev 1.2
"""Read-only reports and preview calculations for ColorBench Admin.

Database mutations remain orchestrated by app.py so they reuse its backup,
transaction, activity-log, renumbering and deletion services. This module
contains the schema-aware inspection work shared by Admin endpoints and tests.
"""

import json
import math
import re
from collections import defaultdict
from pathlib import Path

from color_guess import hex_to_family, hex_to_lab, hex_to_lch
from colorbench.core.catalog_family import recalculated_family
from mix_naming import generate_color_name
from solver import delta_e


HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
COLOR_REF_COLUMNS = {
    "recipes": ("color_number",),
    "card_exports": ("color_number",),
    "project_colors": ("color_number",),
    "extraction_swatches": ("library_color_number",),
    "presets": tuple(f"slot{i}_num" for i in range(1, 6)),
    "settings": ("compare_slot_1", "compare_slot_2"),
    "shades_exports": ("start_number", "end_number"),
}
PROJECT_REF_COLUMNS = {
    "project_colors": ("project_id",),
    "extraction_swatches": ("project_id",),
    "shades_exports": ("project_id",),
    "settings": ("active_project_id",),
}


def _rows(conn, sql, params=()):
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def color_source(row):
    if row.get("is_extracted"):
        return "Extracted (E)"
    if row.get("is_custom_mix"):
        return "Custom (M)"
    return "Library"


def color_summary(row):
    return {
        "number": str(row["number"]),
        "name": row.get("name") or "",
        "hex": (row.get("hex_value") or "").upper(),
        "brand": row.get("brand") or "",
        "family": row.get("family") or "",
        "source": color_source(row),
    }


def normalize_brand(brand):
    value = (brand or "").strip()
    return None if not value or value.lower() == "all" else value


def all_colors(conn, brand=None):
    brand = normalize_brand(brand)
    if brand is None:
        return _rows(conn, "SELECT * FROM colors ORDER BY number")
    return _rows(conn, "SELECT * FROM colors WHERE brand=? ORDER BY number", (brand,))


def flag_delete_preview(conn, flag, brand=None):
    if flag not in ("is_custom_mix", "is_extracted"):
        raise ValueError("Unsupported color type.")
    brand = normalize_brand(brand)
    sql = f"SELECT * FROM colors WHERE {flag}=1"
    params = ()
    if brand is not None:
        sql += " AND brand=?"
        params = (brand,)
    colors = _rows(conn, sql + " ORDER BY number", params)
    numbers = [str(row["number"]) for row in colors]
    return {
        "scope": brand or "All",
        "count": len(numbers),
        "colors": [color_summary(row) for row in colors],
        "dependents": dependent_counts(conn, numbers),
        "dependents_by_number": {number: dependent_counts(conn, [number]) for number in numbers},
    }


def dependent_counts(conn, numbers):
    result = {"recipes": 0, "card_exports": 0, "project_memberships": 0,
              "extraction_links": 0, "shade_sets": 0, "preset_slots": 0,
              "compare_slots": 0}
    if not numbers:
        return result
    marks = ",".join("?" for _ in numbers)
    result["recipes"] = conn.execute(
        f"SELECT COUNT(*) FROM recipes WHERE color_number IN ({marks})", numbers).fetchone()[0]
    result["card_exports"] = conn.execute(
        f"SELECT COUNT(*) FROM card_exports WHERE color_number IN ({marks})", numbers).fetchone()[0]
    result["project_memberships"] = conn.execute(
        f"SELECT COUNT(*) FROM project_colors WHERE color_number IN ({marks})", numbers).fetchone()[0]
    result["extraction_links"] = conn.execute(
        f"SELECT COUNT(*) FROM extraction_swatches WHERE library_color_number IN ({marks})", numbers).fetchone()[0]
    result["shade_sets"] = conn.execute(
        f"SELECT COUNT(*) FROM shades_exports WHERE start_number IN ({marks}) OR end_number IN ({marks})",
        numbers + numbers).fetchone()[0]
    for i in range(1, 6):
        result["preset_slots"] += conn.execute(
            f"SELECT COUNT(*) FROM presets WHERE slot{i}_num IN ({marks})", numbers).fetchone()[0]
    for column in ("compare_slot_1", "compare_slot_2"):
        result["compare_slots"] += conn.execute(
            f"SELECT COUNT(*) FROM settings WHERE {column} IN ({marks})", numbers).fetchone()[0]
    return result


def integrity_report(conn):
    integrity_rows = [row[0] for row in conn.execute("PRAGMA integrity_check").fetchall()]
    fk_rows = _rows(conn, "PRAGMA foreign_key_check")
    required = []
    for table in ("colors", "projects", "recipes", "activity_log"):
        columns = [dict(r) for r in conn.execute(f"PRAGMA table_info({table})")]
        for column in columns:
            if not column["notnull"]:
                continue
            count = conn.execute(
                f'SELECT COUNT(*) FROM "{table}" WHERE "{column["name"]}" IS NULL'
            ).fetchone()[0]
            if count:
                required.append({"table": table, "column": column["name"], "count": count})
    orphans = orphan_report(conn)
    orphan_count = sum(group["count"] for group in orphans)
    checks = [
        {"name": "SQLite integrity_check", "status": "pass" if integrity_rows == ["ok"] else "error",
         "detail": "ok" if integrity_rows == ["ok"] else "; ".join(integrity_rows)},
        {"name": "Declared foreign keys", "status": "pass" if not fk_rows else "error",
         "detail": f"{len(fk_rows)} violation(s)"},
        {"name": "Required values", "status": "pass" if not required else "error",
         "detail": f"{sum(item['count'] for item in required)} invalid row(s)"},
        {"name": "Logical references", "status": "pass" if not orphan_count else "warning",
         "detail": f"{orphan_count} orphan reference(s)"},
    ]
    return {"ok": all(c["status"] == "pass" for c in checks), "checks": checks,
            "foreign_keys": fk_rows, "required": required, "orphans": orphans}


def orphan_report(conn):
    groups = []
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, columns in COLOR_REF_COLUMNS.items():
        if table not in tables:
            continue
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column not in existing:
                continue
            found = _rows(conn,
                f'SELECT rowid AS row_id, "{column}" AS missing_value FROM "{table}" '
                f'WHERE "{column}" IS NOT NULL AND NOT EXISTS '
                f'(SELECT 1 FROM colors WHERE colors.number = "{table}"."{column}")')
            if found:
                groups.append({"relationship": f"{table}.{column} → colors.number",
                               "count": len(found), "records": found})
    for table, columns in PROJECT_REF_COLUMNS.items():
        if table not in tables:
            continue
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column not in existing:
                continue
            found = _rows(conn,
                f'SELECT rowid AS row_id, "{column}" AS missing_value FROM "{table}" '
                f'WHERE "{column}" IS NOT NULL AND NOT EXISTS '
                f'(SELECT 1 FROM projects WHERE projects.id = "{table}"."{column}")')
            if found:
                groups.append({"relationship": f"{table}.{column} → projects.id",
                               "count": len(found), "records": found})
    return groups


def data_audit(conn, brand=None):
    brand = normalize_brand(brand)
    colors = all_colors(conn, brand)
    findings = defaultdict(list)
    for row in colors:
        number = str(row["number"])
        if not (row.get("name") or "").strip():
            findings["Missing names"].append(number)
        value = row.get("hex_value") or ""
        if not HEX_RE.fullmatch(value):
            findings["Malformed HEX"].append(number)
            continue
        try:
            lab = hex_to_lab(value)
        except (TypeError, ValueError):
            findings["Malformed HEX"].append(number)
            continue
        stored_lab = (row.get("lab_l"), row.get("lab_a"), row.get("lab_b"))
        try:
            stored_lab_valid = all(component is not None and math.isfinite(float(component)) for component in stored_lab)
        except (TypeError, ValueError):
            stored_lab_valid = False
        if not stored_lab_valid:
            findings["Missing or invalid Lab"].append(number)
        elif max(abs(float(stored_lab[i]) - lab[i]) for i in range(3)) > .15:
            findings["Inconsistent Lab"].append(number)
        if not row.get("family"):
            findings["Missing family"].append(number)
        elif row["family"] != recalculated_family(row):
            findings["Inconsistent family"].append(number)
        if not row.get("brand") and not row.get("is_custom_mix") and not row.get("is_extracted"):
            findings["Missing source/brand"].append(number)
    duplicates = exact_duplicates(conn, brand)
    if duplicates:
        findings["Exact duplicate colors"] = [group["hex"] for group in duplicates]
    # Orphan relationships are global and have their own dedicated tool.
    # Keep them in an all-Brands audit, but do not leak other brands into a
    # specifically scoped color audit.
    orphans = orphan_report(conn) if brand is None else []
    return {"scope": brand or "All", "examined": len(colors), "categories": [
        {"name": name, "count": len(items), "records": items}
        for name, items in findings.items()
    ], "orphans": orphans}


def exact_duplicates(conn, brand=None):
    brand = normalize_brand(brand)
    groups = []
    rows = all_colors(conn, brand)
    by_hex = defaultdict(list)
    for row in rows:
        value = (row.get("hex_value") or "").upper()
        if HEX_RE.fullmatch(value):
            by_hex[value].append(color_summary(row))
    for value, colors in sorted(by_hex.items()):
        if len(colors) > 1:
            projects = _project_memberships(conn, [c["number"] for c in colors])
            for color in colors:
                color["projects"] = projects.get(color["number"], [])
            groups.append({"hex": value, "count": len(colors), "colors": colors})
    return groups


def _project_memberships(conn, numbers):
    result = defaultdict(list)
    if not numbers:
        return result
    marks = ",".join("?" for _ in numbers)
    for row in conn.execute(
        f"SELECT pc.color_number, p.id, p.name FROM project_colors pc JOIN projects p ON p.id=pc.project_id "
        f"WHERE pc.color_number IN ({marks})", numbers):
        result[str(row["color_number"])].append({"id": row["id"], "name": row["name"]})
    return result


def near_duplicates(conn, threshold=2.0, brand=None):
    brand = normalize_brand(brand)
    try:
        threshold = float(threshold)
    except (TypeError, ValueError):
        raise ValueError("Delta E threshold must be a number.")
    if threshold <= 0 or threshold > 25:
        raise ValueError("Delta E threshold must be greater than 0 and no more than 25.")
    colors = [row for row in all_colors(conn, brand) if HEX_RE.fullmatch(row.get("hex_value") or "")]
    pairs = []
    for i, first in enumerate(colors):
        for second in colors[i + 1:]:
            if first["hex_value"].upper() == second["hex_value"].upper():
                continue
            distance = float(delta_e(first["hex_value"], second["hex_value"]))
            if distance <= threshold:
                pairs.append({"first": color_summary(first), "second": color_summary(second),
                              "delta_e": round(distance, 3)})
    pairs.sort(key=lambda item: item["delta_e"])
    return {"scope": brand or "All", "threshold": threshold, "count": len(pairs), "pairs": pairs}


def naming_preview(conn, brand=None):
    brand = normalize_brand(brand)
    # The schema has no manual-name protection flag. Restrict eligibility to
    # generated sources; physical/catalog Library names remain untouched.
    rows = [row for row in all_colors(conn, brand) if row.get("is_custom_mix") or row.get("is_extracted")]
    changes = []
    errors = []
    for row in rows:
        value = row.get("hex_value") or ""
        try:
            L, C, h = hex_to_lch(value)
            family = hex_to_family(value)
            proposed = generate_color_name(L, C, h, family)
        except Exception as exc:
            errors.append({"number": str(row["number"]), "error": str(exc)})
            continue
        if proposed != row.get("name"):
            item = color_summary(row)
            item.update({"current_name": row.get("name") or "", "proposed_name": proposed})
            changes.append(item)
    return {"scope": brand or "All", "eligible": len(rows), "examined": len(rows),
            "unchanged": len(rows) - len(changes) - len(errors),
            "count": len(changes), "changes": changes, "errors": errors}


def metadata_preview(conn, brand=None):
    brand = normalize_brand(brand)
    rows = all_colors(conn, brand)
    changes, errors = [], []
    error_numbers = set()
    for row in rows:
        hex_value = row.get("hex_value") or ""
        try:
            L, a, b = hex_to_lab(hex_value)
            family = recalculated_family(row)
        except Exception as exc:
            errors.append({"number": str(row["number"]), "error": str(exc)})
            error_numbers.add(str(row["number"]))
            continue
        before, after = {}, {}
        generated = bool(row.get("is_custom_mix") or row.get("is_extracted"))
        base_values = {"lab_l": L, "lab_a": a, "lab_b": b}
        for key, expected_value in base_values.items():
            stored = row.get(key)
            try:
                valid = stored is not None and math.isfinite(float(stored))
            except (TypeError, ValueError):
                valid = False
            # Physical/catalog Lab can be the authoritative published value
            # from which rounded HEX was generated. Preserve any valid value.
            if not valid or (generated and abs(float(stored) - expected_value) > .01):
                before[key], after[key] = stored, expected_value
        stored_family = row.get("family")
        if stored_family != family:
            before["family"], after["family"] = stored_family, family
        for prefix in ("electronic", "measured"):
            source_hex = row.get(f"{prefix}_hex")
            if not source_hex:
                continue
            try:
                derived = hex_to_lab(source_hex)
            except Exception as exc:
                errors.append({"number": str(row["number"]), "field": f"{prefix}_hex", "error": str(exc)})
                error_numbers.add(str(row["number"]))
                continue
            for index, axis in enumerate(("l", "a", "b")):
                key = f"{prefix}_lab_{axis}"
                stored = row.get(key)
                # Electronic/measured Lab is frequently the authoritative
                # instrument reading behind its rounded HEX snapshot too.
                # Fill invalid/missing triplets, never overwrite valid source.
                try:
                    valid = stored is not None and math.isfinite(float(stored))
                except (TypeError, ValueError):
                    valid = False
                if not valid:
                    before[key], after[key] = stored, derived[index]
        if after:
            changes.append({"number": str(row["number"]), "name": row.get("name") or "",
                            "hex": hex_value, "brand": row.get("brand") or "",
                            "source": color_source(row), "before": before, "after": after})
    changed_numbers = {item["number"] for item in changes}
    unchanged = len(rows) - len(changed_numbers | error_numbers)
    return {"scope": brand or "All", "examined": len(rows),
            "unchanged": unchanged, "count": len(changes),
            "changes": changes, "errors": errors}


def parse_color_number(value):
    match = re.fullmatch(r"\s*(\d+)-(\d+)\s*", value or "")
    if not match:
        raise ValueError("Use a ColorBench number such as 3-42.")
    return int(match.group(1)), int(match.group(2))


def range_preview(conn, start, end):
    start_key, end_key = parse_color_number(start), parse_color_number(end)
    if start_key > end_key:
        raise ValueError("Starting number must not be after ending number.")
    selected = []
    for row in all_colors(conn):
        try:
            key = parse_color_number(str(row["number"]))
        except ValueError:
            continue
        if start_key <= key <= end_key:
            selected.append(row)
    numbers = [str(row["number"]) for row in selected]
    return {"start": start, "end": end, "count": len(selected),
            "colors": [color_summary(row) for row in selected],
            "dependents": dependent_counts(conn, numbers)}


def statistics(conn, db_path, backups):
    counts = {}
    for table in ("colors", "projects", "recipes", "shades_exports", "presets",
                  "extraction_swatches", "card_exports", "activity_log"):
        counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    counts.update({
        "library_colors": conn.execute("SELECT COUNT(*) FROM colors WHERE COALESCE(is_custom_mix,0)=0 AND COALESCE(is_extracted,0)=0").fetchone()[0],
        "custom_colors": conn.execute("SELECT COUNT(*) FROM colors WHERE is_custom_mix=1").fetchone()[0],
        "extracted_colors": conn.execute("SELECT COUNT(*) FROM colors WHERE is_extracted=1").fetchone()[0],
    })
    numbers = []
    for row in conn.execute("SELECT number FROM colors"):
        try:
            numbers.append((parse_color_number(str(row[0])), str(row[0])))
        except ValueError:
            pass
    sequences = {row[0]: row[1] for row in conn.execute("SELECT name, seq FROM sqlite_sequence")}
    return {"counts": counts, "highest_color_number": max(numbers)[1] if numbers else None,
            "table_counters": sequences, "database_size_kb": max(1, round(Path(db_path).stat().st_size / 1024)) if Path(db_path).exists() else 0,
            "backup_count": len(backups), "latest_backup": backups[0]["created_at"] if backups else None}
