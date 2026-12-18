# rev 1.2
"""
colorbench/core/admin.py

Qt migration step 4q. The Admin page's work, without Flask or Qt: the list of maintenance operations, an inspection
("preview") of each one, and the execution of the seven that change something. The checks (integrity, audit, duplicates,
naming, metadata ...) live in admin_maintenance.py unchanged; this module decides what each operation shows and does.

Every operation that changes data first takes a verified safety backup and refuses to run without it; a failure rolls the
whole change back. Nothing here commits for a read-only operation.
"""

import logging

import admin_maintenance as ops
from colorbench.core import backups, colors as core_colors, database, renumber

logger = logging.getLogger(__name__)

OPERATIONS = [
    {"key": "renumber", "name": "Renumber Library", "badge": "STRUCTURAL"},
    {"key": "delete_custom", "name": "Delete Custom Colors", "badge": "DESTRUCTIVE"},
    {"key": "delete_extracted", "name": "Delete Extracted Colors", "badge": "DESTRUCTIVE"},
    {"key": "integrity", "name": "Database Integrity Check", "badge": "DIAGNOSTIC"},
    {"key": "audit", "name": "Data Audit", "badge": "DIAGNOSTIC"},
    {"key": "duplicates", "name": "Find Duplicate Colors", "badge": "DIAGNOSTIC"},
    {"key": "near_duplicates", "name": "Find Near-Duplicate Colors", "badge": "DIAGNOSTIC"},
    {"key": "orphans", "name": "Find Orphan Records", "badge": "DIAGNOSTIC"},
    {"key": "names", "name": "Rebuild Color Names", "badge": "REBUILD"},
    {"key": "metadata", "name": "Recalculate Color Metadata", "badge": "REBUILD"},
    {"key": "delete_range", "name": "Delete Colors by Number Range", "badge": "DESTRUCTIVE"},
    {"key": "search", "name": "Rebuild Search Index", "badge": "REBUILD"},
    {"key": "statistics", "name": "Database Statistics", "badge": "DIAGNOSTIC"},
]
KNOWN = {item["key"] for item in OPERATIONS}
EXECUTING = {"renumber", "delete_custom", "delete_extracted", "names", "metadata", "delete_range", "search"}
CHANGING = EXECUTING - {"search"}

INTROS = {
    "renumber": "Recalculate all ColorBench identifiers using the current brand, family, and alphabetical ordering. "
                "Custom and Extracted colors must be removed first.",
    "delete_custom": "Choose a Brand, select the Custom (M) colors to remove, and inspect their dependent records.",
    "delete_extracted": "Choose a Brand and select committed Extracted (E) colors to remove. Pending extraction results remain intact.",
    "integrity": "Read-only SQLite integrity, foreign-key, required-value, and logical-reference checks.",
    "audit": "Read-only ColorBench data-quality inspection across colors and their metadata.",
    "duplicates": "Find exact colors that share the same authoritative HEX value within the selected Brand scope. Nothing is deleted.",
    "near_duplicates": "Find perceptually similar, non-identical colors using the application’s CIEDE2000 calculation.",
    "orphans": "Inspect every actual ColorBench color and project relationship for missing referenced records.",
    "names": "Preview and regenerate eligible generated names in the selected Brand using the production naming engine.",
    "metadata": "Preview and recalculate Lab values and manufacturer paint families in the selected Brand. Families are read from the paint's name, then its pigments. Families you chose by hand, and your own colors' families, are kept.",
    "delete_range": "Preview and safely delete an inclusive ColorBench number range and all affected dependent records.",
    "search": "Validate and refresh the current global-search source set. Search is dynamic and has no persistent index.",
    "statistics": "Read-only compact totals, counters, database size, and backup status.",
}
ACTIONS = {"renumber": "Renumber Library", "delete_custom": "Delete Selected Colors", "delete_extracted": "Delete Selected Colors",
           "names": "Rebuild Names", "metadata": "Recalculate Metadata", "delete_range": "Delete Range",
           "search": "Validate Search Sources"}
DESTRUCTIVE = {"delete_custom", "delete_extracted", "delete_range"}
SELECTABLE = {"delete_custom", "delete_extracted"}
BRAND_SCOPED = {"delete_custom", "delete_extracted", "audit", "duplicates", "near_duplicates", "names", "metadata"}
PARAMETERS = {"near_duplicates": "threshold", "delete_range": "range"}


class AdminError(ValueError):
    """A refusal the person can act on (bad scope, nothing selected, blocked renumber ...)."""


def preview(conn, operation, params, db_path, backups_dir):
    """What an operation would examine or change, as a dict. Read-only. Raises AdminError."""
    if operation not in KNOWN:
        raise AdminError("Unknown maintenance operation.")
    params = params or {}
    brand = (params.get("brand") or "All").strip()
    if brand.lower() == "all":
        brand = "All"
    elif conn.execute("SELECT 1 FROM brands WHERE name=?", (brand,)).fetchone() is None:
        raise AdminError("Unknown Brand scope.")
    if operation == "renumber":
        custom = conn.execute("SELECT COUNT(*) FROM colors WHERE is_custom_mix=1").fetchone()[0]
        extracted = conn.execute("SELECT COUNT(*) FROM colors WHERE is_extracted=1").fetchone()[0]
        total = conn.execute("SELECT COUNT(*) FROM colors").fetchone()[0]
        return {"total": total, "custom": custom, "extracted": extracted, "allowed": custom == 0 and extracted == 0}
    if operation == "delete_custom":
        return ops.flag_delete_preview(conn, "is_custom_mix", brand)
    if operation == "delete_extracted":
        result = ops.flag_delete_preview(conn, "is_extracted", brand)
        result["pending_extractions_preserved"] = conn.execute(
            "SELECT COUNT(*) FROM extraction_swatches WHERE added_to_library=0").fetchone()[0]
        return result
    if operation == "integrity":
        return ops.integrity_report(conn)
    if operation == "audit":
        return ops.data_audit(conn, brand)
    if operation == "duplicates":
        groups = ops.exact_duplicates(conn, brand)
        return {"scope": brand, "count": len(groups), "groups": groups}
    if operation == "near_duplicates":
        return ops.near_duplicates(conn, params.get("threshold", 2.0), brand)
    if operation == "orphans":
        groups = ops.orphan_report(conn)
        return {"count": sum(group["count"] for group in groups), "groups": groups}
    if operation == "names":
        return ops.naming_preview(conn, brand)
    if operation == "metadata":
        return ops.metadata_preview(conn, brand)
    if operation == "delete_range":
        start, end = params.get("start", ""), params.get("end", "")
        if not start and not end:
            return {"requires_parameters": True, "count": 0, "colors": [], "dependents": {}}
        return ops.range_preview(conn, start, end)
    if operation == "search":
        counts = {name: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for name, table in (("colors", "colors"), ("recipes", "recipes"),
                                      ("shades", "shades_exports"), ("projects", "projects"))}
        return {"dynamic": True, "records": sum(counts.values()), "counts": counts,
                "message": "Global Search queries current source tables directly; there is no stale persistent index to rebuild."}
    return ops.statistics(conn, db_path, backups.list_backups(backups_dir))


def _safety_backup(db_path, backups_dir, operation):
    try:
        backup = backups.create_backup(db_path, backups_dir, f"admin-{operation}")
    except Exception as exc:
        logger.exception("Admin safety backup failed before %s", operation)
        raise RuntimeError(f"Safety backup failed; operation aborted: {exc}") from exc
    if backup is None:
        raise RuntimeError("Safety backup could not be created; operation aborted.")
    return backup.name


def execute(db_path, backups_dir, operation, params):
    """Run one of the changing operations on exactly what its preview shows. `params` carries the preview's own
    parameters plus `selected_numbers` for the two selective deletes. Returns the result dict. Raises AdminError for a
    refusal, RuntimeError when the safety backup could not be made (nothing changed), anything else after a rollback."""
    params = params or {}
    if operation not in KNOWN:
        raise AdminError("Unknown maintenance operation.")
    with database.connection(db_path) as conn:
        plan = preview(conn, operation, params, db_path, backups_dir)
    if operation == "search":
        plan.update({"completed": True, "indexed": plan["records"]})
        return plan
    if operation not in CHANGING:
        raise AdminError("This operation is read-only and does not require execution.")
    if operation == "renumber" and not plan["allowed"]:
        raise AdminError(f"Renumbering blocked: delete {plan['custom']} Custom (M) and "
                         f"{plan['extracted']} Extracted (E) colors using their Admin operations first.")
    if operation == "delete_range" and plan.get("requires_parameters"):
        raise AdminError("Starting and ending color numbers are required.")
    if operation in SELECTABLE:
        selected = params.get("selected_numbers") or []
        if isinstance(selected, str):
            selected = [selected]
        selected = [str(number) for number in selected]
        available = {item["number"] for item in plan["colors"]}
        if not selected:
            raise AdminError("Select at least one color to delete.")
        if len(selected) != len(set(selected)) or any(number not in available for number in selected):
            raise AdminError("The selected colors do not match the current Brand/type scope.")
        plan["colors"] = [item for item in plan["colors"] if item["number"] in set(selected)]
        plan["count"] = len(selected)
        with database.connection(db_path) as conn:
            plan["dependents"] = ops.dependent_counts(conn, selected)
    if operation in {"names", "metadata"} and plan.get("count", 0) == 0:
        return {"completed": True, "changed": 0, "safety_backup": None, "message": "No matching records required changes."}
    if operation == "delete_range" and plan.get("count", 0) == 0:
        raise AdminError("No colors fall within that number range.")
    if operation in SELECTABLE | {"delete_range"}:
        going = [item["number"] for item in plan["colors"]]
        with database.connection(db_path) as conn:
            uses = core_colors.uses_of(conn, going)
        if uses:
            names = {str(item["number"]): item["name"] for item in plan["colors"]}
            lines = [f"#{number} {names.get(number, '')}: {', '.join(places)}" for number, places in uses.items()]
            raise AdminError("Nothing was deleted, because some of these colors are in use:\n"
                             + core_colors.describe_uses(lines))
    backup_name = _safety_backup(db_path, backups_dir, operation)
    conn = database.connect(db_path)
    try:
        if operation == "renumber":
            result = renumber.renumber_library(conn)
            result["counters_reset"] = renumber.reset_empty_counters(conn)
        elif operation in SELECTABLE | {"delete_range"}:
            result = core_colors.delete_colors(conn, [item["number"] for item in plan["colors"]])
            if result["deleted"]:
                core_colors.log_activity(conn, "colors_bulk_deleted", f"{result['deleted']} colors via Admin {operation}")
        elif operation == "names":
            for item in plan["changes"]:
                conn.execute("UPDATE colors SET name=? WHERE number=?", (item["proposed_name"], item["number"]))
            result = {"examined": plan["eligible"], "changed": len(plan["changes"]), "errors": plan["errors"]}
        else:
            for item in plan["changes"]:
                after = item["after"]
                columns = list(after)
                conn.execute(f"UPDATE colors SET {', '.join(column + '=?' for column in columns)} WHERE number=?",
                             [after[column] for column in columns] + [item["number"]])
            result = {"examined": plan["examined"], "changed": len(plan["changes"]), "errors": plan["errors"]}
        conn.commit()
    except Exception:
        conn.rollback()
        logger.exception("Admin maintenance operation failed: %s", operation)
        raise
    finally:
        conn.close()
    result.update({"completed": True, "safety_backup": backup_name})
    return result
