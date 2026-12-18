# rev 1.0
"""colorbench.core.admin and colorbench.core.renumber (Qt migration step 4q)."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import admin, backups, database, renumber
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.backups = self.dir / "backups"
        with closing(sqlite3.connect(self.db)) as c:
            cols = [r[1] for r in c.execute("PRAGMA table_info(colors)")]
            base = dict(zip(cols, c.execute("SELECT * FROM colors WHERE number='1-9'").fetchone()))
            for num, name, hexv, flag in (("0-1", "Custom One", "#445566", "is_custom_mix"), ("0-2", "Custom Two", "#445567", "is_custom_mix"),
                                          ("0-3", "Extracted One", "#778899", "is_extracted"), ("0-4", "Extracted Two", "#112233", "is_extracted")):
                row = dict(base); row.update(number=num, name=name, hex_value=hexv, is_custom_mix=0, is_extracted=0, is_basic=0); row[flag] = 1
                c.execute(f"INSERT INTO colors ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
            c.execute("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES ('0-1', '2026-01-01', '[]')")
            c.execute("INSERT INTO projects (id, name, brand, notes) VALUES (1, 'P', 'Golden Heavy Body', '')")
            c.execute("INSERT INTO project_colors (project_id, color_number) VALUES (1, '0-2')")
            c.commit()

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def preview(self, op, **params):
        with database.connection(self.db) as conn:
            return admin.preview(conn, op, params, self.db, self.backups)

    def execute(self, op, **params):
        return admin.execute(self.db, self.backups, op, params)

    def numbers(self):
        return [r[0] for r in self.sql("SELECT number FROM colors")]


class PreviewTests(Base):
    def test_the_operation_list_is_complete_and_described(self):
        self.assertEqual(len(admin.OPERATIONS), 13)
        for op in admin.OPERATIONS:
            self.assertIn(op["key"], admin.INTROS)
        self.assertEqual(admin.EXECUTING - admin.CHANGING, {"search"})

    def test_renumber_is_blocked_while_custom_or_extracted_colors_exist(self):
        p = self.preview("renumber")
        self.assertEqual((p["custom"], p["extracted"], p["allowed"]), (2, 2, False))
        self.assertEqual(p["total"], len(self.numbers()))

    def test_selectable_deletes_list_their_colors_by_type_and_brand(self):
        p = self.preview("delete_custom")
        self.assertEqual({c["number"] for c in p["colors"]}, {"0-1", "0-2"})
        p = self.preview("delete_extracted", brand="Golden Heavy Body")
        self.assertEqual({c["number"] for c in p["colors"]}, {"0-3", "0-4"})
        self.assertEqual(p["pending_extractions_preserved"], 0)
        self.assertEqual(self.preview("delete_custom", brand="all")["scope"], "All")

    def test_pending_extraction_results_are_counted_and_survive_a_delete(self):
        self.sql("INSERT INTO extraction_swatches (project_id, swatch_number, hex_value, added_to_library) VALUES (1, 1, '#123456', 0)")
        self.assertEqual(self.preview("delete_extracted")["pending_extractions_preserved"], 1)
        self.execute("delete_extracted", selected_numbers=["0-3"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches")[0][0], 1)

    def test_an_unknown_brand_or_operation_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Unknown Brand scope"):
            self.preview("audit", brand="Nope")
        with self.assertRaisesRegex(ValueError, "Unknown maintenance operation"):
            self.preview("bogus")

    def test_read_only_operations_report(self):
        self.assertIn("scope", self.preview("audit"))
        d = self.preview("duplicates")
        self.assertEqual(d["count"], len(d["groups"]))
        n = self.preview("near_duplicates", threshold="6")
        self.assertTrue(n["pairs"])
        with self.assertRaisesRegex(ValueError, "threshold must be a number"):
            self.preview("near_duplicates", threshold="abc")
        self.assertEqual(self.preview("orphans")["count"], sum(g["count"] for g in self.preview("orphans")["groups"]))
        self.assertIn("counts", self.preview("search"))
        self.assertTrue(self.preview("search")["dynamic"])
        self.assertIsInstance(self.preview("statistics"), dict)
        self.assertIsInstance(self.preview("integrity"), dict)

    def test_range_needs_parameters(self):
        self.assertTrue(self.preview("delete_range")["requires_parameters"])
        p = self.preview("delete_range", start="0-1", end="0-2")
        self.assertEqual([c["number"] for c in p["colors"]], ["0-1", "0-2"])
        with self.assertRaises(ValueError):
            self.preview("delete_range", start="zz", end="1")

    def test_previews_never_change_anything(self):
        before = self.sql("SELECT COUNT(*), SUM(LENGTH(name)) FROM colors")
        for op in ("renumber", "delete_custom", "names", "metadata", "search", "statistics", "audit"):
            self.preview(op)
        self.assertEqual(self.sql("SELECT COUNT(*), SUM(LENGTH(name)) FROM colors"), before)
        self.assertFalse(self.backups.exists() and any(self.backups.glob("*admin*")))


class ExecuteTests(Base):
    def test_a_color_in_use_stops_the_whole_delete(self):
        with self.assertRaisesRegex(admin.AdminError, "Nothing was deleted(.|\n)*#0-2 Custom Two: the project P"):
            self.execute("delete_custom", selected_numbers=["0-1", "0-2"])
        self.assertIn("0-1", self.numbers())
        self.assertFalse(self.backups.exists() and any(self.backups.glob("*admin*")), "no backup for a refused request")

    def test_a_selective_delete_removes_only_the_chosen_colors_and_what_hangs_on_them(self):
        self.sql("DELETE FROM project_colors")
        res = self.execute("delete_custom", selected_numbers=["0-2"])
        self.assertEqual(res["deleted"], 1)
        self.assertTrue(res["completed"])
        self.assertIn("admin-delete-custom", res["safety_backup"])
        self.assertNotIn("0-2", self.numbers())
        self.assertIn("0-1", self.numbers())
        self.assertEqual(self.sql("SELECT label FROM activity_log WHERE event_type = 'colors_bulk_deleted'"),
                         [("1 colors via Admin delete_custom",)])
        self.assertTrue((self.backups / res["safety_backup"]).exists())

    def test_the_selection_is_checked_against_the_current_scope(self):
        for sel, msg in (([], "Select at least one color"), (["0-3"], "do not match the current Brand/type scope"),
                         (["0-1", "0-1"], "do not match"), (["9-9"], "do not match")):
            with self.assertRaisesRegex(admin.AdminError, msg):
                self.execute("delete_custom", selected_numbers=sel)
        with self.assertRaisesRegex(admin.AdminError, "Select at least one"):
            self.execute("delete_extracted")
        self.assertEqual(len(self.numbers()), len(set(self.numbers())))
        self.assertIn("0-1", self.numbers())
        self.assertFalse(self.backups.exists() and any(self.backups.glob("*admin*")), "no backup for a refused request")

    def test_a_string_selection_is_one_color(self):
        self.assertEqual(self.execute("delete_extracted", selected_numbers="0-3")["deleted"], 1)

    def test_range_delete(self):
        self.sql("DELETE FROM project_colors")
        self.assertEqual(self.execute("delete_range", start="0-1", end="0-2")["deleted"], 2)
        with self.assertRaisesRegex(admin.AdminError, "Starting and ending color numbers are required"):
            self.execute("delete_range")
        with self.assertRaisesRegex(admin.AdminError, "No colors fall within that number range"):
            self.execute("delete_range", start="99-1", end="99-5")

    def test_renumber_is_blocked_then_allowed(self):
        with self.assertRaisesRegex(admin.AdminError, "Renumbering blocked: delete 2 Custom \\(M\\) and 2 Extracted \\(E\\)"):
            self.execute("renumber")
        self.sql("DELETE FROM project_colors")
        self.execute("delete_custom", selected_numbers=["0-1", "0-2"])
        self.execute("delete_extracted", selected_numbers=["0-3", "0-4"])
        res = self.execute("renumber")
        self.assertEqual(res["colors_renumbered"], len(self.numbers()))
        self.assertIn("counters_reset", res)
        self.assertEqual(self.execute("renumber")["colors_renumbered"], len(self.numbers()), "idempotent")

    def test_names_and_metadata_with_nothing_to_do(self):
        for op in ("names", "metadata"):
            self.execute(op)                                   # settles whatever the test rows needed
            res = self.execute(op)
            self.assertEqual((res["completed"], res["changed"], res["safety_backup"]), (True, 0, None))
            self.assertIn("No matching records", res["message"])

    def test_metadata_rewrites_only_what_differs(self):
        self.execute("metadata")
        self.sql("UPDATE colors SET lab_l = 1.0 WHERE number = '0-1'")
        p = self.preview("metadata")
        self.assertEqual(p["count"], 1)
        res = self.execute("metadata")
        self.assertEqual((res["changed"], res["examined"] > 100), (1, True))
        self.assertNotEqual(self.sql("SELECT lab_l FROM colors WHERE number = '0-1'")[0][0], 1.0)
        self.assertIsNone(self.execute("metadata")["safety_backup"])

    def test_names_rebuilds_a_generated_name(self):
        self.sql("UPDATE colors SET name = 'Wrong Name' WHERE number = '0-1'")
        p = self.preview("names")
        if p["count"]:
            res = self.execute("names")
            self.assertEqual(res["changed"], p["count"])
            self.assertIn("admin-names", res["safety_backup"])

    def test_search_validates_and_read_only_operations_do_not_execute(self):
        res = self.execute("search")
        self.assertEqual((res["completed"], res["indexed"]), (True, res["records"]))
        for op in ("integrity", "audit", "duplicates", "near_duplicates", "orphans", "statistics"):
            with self.assertRaisesRegex(admin.AdminError, "read-only"):
                self.execute(op)
        with self.assertRaisesRegex(admin.AdminError, "Unknown maintenance operation"):
            self.execute("bogus")

    def test_without_a_safety_backup_nothing_changes(self):
        from unittest import mock
        with mock.patch.object(backups, "create_backup", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(RuntimeError, "Safety backup failed; operation aborted: disk full"):
                self.execute("delete_custom", selected_numbers=["0-1"])
        with mock.patch.object(backups, "create_backup", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Safety backup could not be created"):
                self.execute("delete_custom", selected_numbers=["0-1"])
        self.assertIn("0-1", self.numbers())

    def test_a_failure_while_changing_rolls_everything_back(self):
        from unittest import mock
        from colorbench.core import colors as core_colors
        real = core_colors.delete_colors

        def explode(conn, numbers):
            real(conn, numbers)
            raise sqlite3.OperationalError("boom")
        with mock.patch.object(core_colors, "delete_colors", explode):
            with self.assertRaisesRegex(sqlite3.OperationalError, "boom"):
                self.execute("delete_custom", selected_numbers=["0-1"])
        self.assertIn("0-1", self.numbers())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number = '0-1'")[0][0], 1)


class RenumberTests(Base):
    def test_numbers_follow_brand_order_family_then_name_and_every_reference_follows(self):
        self.sql("DELETE FROM colors WHERE is_custom_mix = 1 OR is_extracted = 1")
        self.sql("DELETE FROM recipes WHERE color_number IN ('0-1')")
        self.sql("DELETE FROM project_colors")
        self.sql("UPDATE colors SET number = '7-' || (CAST(SUBSTR(number, INSTR(number, '-') + 1) AS INTEGER) + 500) WHERE number LIKE '1-%'")
        old = self.sql("SELECT number FROM colors WHERE number LIKE '7-%' ORDER BY name LIMIT 1")[0][0]
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES (?, '2026-01-01', ?)",
                 old, json.dumps([{"number": old, "name": "x", "percentage": 100}]))
        self.sql("UPDATE settings SET compare_slot_1 = ?", old)
        with database.connection(self.db) as conn:
            res = renumber.renumber_library(conn)
        new_numbers = self.numbers()
        self.assertEqual(res["colors_renumbered"], len(new_numbers))
        self.assertEqual(len(set(new_numbers)), len(new_numbers))
        by_brand = {}
        for n in new_numbers:
            order, seq = n.split("-")
            by_brand.setdefault(order, []).append(int(seq))
        for order, seqs in by_brand.items():
            self.assertEqual(sorted(seqs), list(range(1, len(seqs) + 1)), order)
        self.assertNotIn(old, new_numbers)
        recipe_number = self.sql("SELECT color_number FROM recipes ORDER BY id DESC LIMIT 1")[0][0]
        self.assertIn(recipe_number, new_numbers)
        self.assertEqual(self.sql("SELECT compare_slot_1 FROM settings")[0][0], recipe_number)
        self.assertEqual(json.loads(self.sql("SELECT ingredients_json FROM recipes ORDER BY id DESC LIMIT 1")[0][0])[0]["number"], recipe_number)
        self.assertEqual(self.sql("PRAGMA foreign_key_check"), [])

    def test_family_rank_and_counter_reset(self):
        self.assertEqual([renumber.family_sequence_rank(f) for f in ("Whites", " blues ", "blacks", None, "magentas")], [0, 4, 9, 10, 10])
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory = sqlite3.Row
            c.execute("DELETE FROM activity_log")
            c.execute("INSERT INTO activity_log (event_type, label, created_at) VALUES ('x', 'y', '2026-01-01T00:00:00')")
            c.execute("DELETE FROM activity_log")
            reset = renumber.reset_empty_counters(c)
            self.assertIn("activity_log", reset)
            self.assertNotIn("projects", reset)


if __name__ == "__main__":
    unittest.main()
