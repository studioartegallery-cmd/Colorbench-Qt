# rev 1.1
"""colorbench.core.colors and color_edit (Qt migration step 4b), with parity
against the web routes they replace (/new_color/create, /update, /delete)."""
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from color_guess import hex_to_family
from colorbench.core import color_edit as ce
from colorbench.core import colors as core_colors
from colorbench.core import database
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def row(self, number):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.row_factory = sqlite3.Row
            r = conn.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone()
            return dict(r) if r else None

    def log(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute("SELECT event_type, label FROM activity_log ORDER BY id").fetchall()


FORM = {"name": "Test Teal", "brand": "Golden Heavy Body", "family": "", "medium": "Acrylic",
        "hex_value": "#1a8c7e", "opacity": "opaque", "lightfastness": "I", "undertone": "",
        "pigment_code": "PG7", "item_number": "1234", "munsell": "", "viscosity": "",
        "tinting_strength": "55.5", "gloss": "10", "series": "2"}


class ParseFormTests(unittest.TestCase):
    def test_a_good_form(self):
        p = ce.parse_form(FORM)
        self.assertTrue(p.ok, p.errors)
        u = p.updates
        self.assertEqual((u["name"], u["hex_value"], u["tinting_strength"], u["series"]), ("Test Teal", "#1A8C7E", 55.5, 2))
        self.assertEqual(u["family"], hex_to_family("#1A8C7E"), "blank family is derived from the hex")
        self.assertIsNone(u["undertone"])

    def test_name_is_required_and_trimmed(self):
        self.assertIn("name", ce.parse_form({**FORM, "name": "   "}).errors)
        self.assertEqual(ce.parse_form({**FORM, "name": "  X  "}).updates["name"], "X")

    def test_hex_forms(self):
        self.assertEqual(ce.parse_form({**FORM, "hex_value": "#abc"}).updates["hex_value"], "#AABBCC")
        self.assertIn("hex_value", ce.parse_form({**FORM, "hex_value": "teal"}).errors)
        blank = ce.parse_form({**FORM, "hex_value": ""})
        self.assertTrue(blank.ok)
        self.assertNotIn("hex_value", blank.updates, "blank hex leaves the stored one alone")
        self.assertIn("hex_value", ce.parse_form({**FORM, "hex_value": ""}, require_hex=True).errors)

    def test_numbers_are_checked_not_silently_dropped(self):
        for key in ("tinting_strength", "gloss", "series"):
            p = ce.parse_form({**FORM, key: "abc"})
            self.assertIn(key, p.errors, key)
        for bad in ("nan", "inf", "-1", "1e9"):
            self.assertIn("gloss", ce.parse_form({**FORM, "gloss": bad}).errors, bad)
        self.assertIn("series", ce.parse_form({**FORM, "series": "2.5"}).errors)
        self.assertEqual(ce.parse_form({**FORM, "series": "3.0"}).updates["series"], 3)
        self.assertIsNone(ce.parse_form({**FORM, "gloss": ""}).updates["gloss"])

    def test_blank_text_fields_become_null(self):
        p = ce.parse_form({"name": "X", "brand": "  ", "medium": ""})
        self.assertTrue(p.ok)
        self.assertIsNone(p.updates["brand"])
        self.assertIsNone(p.updates["medium"])

    def test_fields_not_in_the_form_are_left_out_of_the_update(self):
        u = ce.parse_form({"name": "X"}).updates
        self.assertEqual(set(u), {"name"})
        u = ce.parse_form({"name": "X", "hex_value": "#123456"}).updates
        self.assertEqual(set(u), {"name", "hex_value", "family"})



class HelperTests(unittest.TestCase):
    def test_guess_for_a_known_golden_name_fills_paint_data(self):
        d = ce.guess_defaults("Cadmium Red Light")
        self.assertEqual(d["source"], "golden")
        self.assertTrue(d["pigment_code"] and d["munsell"] and d["lab_l"] is not None)

    def test_guess_for_unknown_name_is_just_a_hex(self):
        d = ce.guess_defaults("qqqqq")
        self.assertEqual(d["source"], "fallback")
        self.assertIsNone(d["pigment_code"])
        self.assertEqual(ce.guess_defaults("")["source"], "fallback")

    def test_hex_from_lab_and_its_limits(self):
        self.assertEqual(ce.hex_from_lab("50", "0", "0"), "#777777")
        for bad in (("101", 0, 0), ("50", "x", 0), ("50", 0, 999), ("nan", 0, 0)):
            with self.assertRaises(ValueError):
                ce.hex_from_lab(*bad)

    def test_munsell_from_hex_uses_the_catalog_spacing(self):
        self.assertRegex(ce.munsell_from_hex("#1D5D53"), r"^\d+(\.\d+)? [A-Z]+ \d+(\.\d+)?/\d+(\.\d+)?$")
        self.assertIsNone(ce.munsell_from_hex("nope"))
        self.assertTrue(ce.munsell_from_hex("#808080").startswith("N"))


class UpdateTests(Base):

    def test_hex_edit_clears_lab_but_other_edits_keep_it(self):
        before = self.row("1-4")
        self.assertIsNotNone(before["lab_l"])
        with database.connection(self.db) as conn:
            ce.update_color(conn, "1-4", ce.parse_form({"name": "Renamed", "hex_value": before["hex_value"]}).updates)
        after = self.row("1-4")
        self.assertEqual((after["lab_l"], after["lab_a"], after["lab_b"]), (before["lab_l"], before["lab_a"], before["lab_b"]))
        self.assertEqual(after["name"], "Renamed")
        with database.connection(self.db) as conn:
            ce.update_color(conn, "1-4", ce.parse_form({"name": "Renamed", "hex_value": "#010203"}).updates)
        self.assertIsNone(self.row("1-4")["lab_l"])

    def test_an_edit_without_pigment_in_the_form_keeps_the_stored_pigment(self):
        before = self.row("1-4")
        self.assertTrue(before["pigment_code"])
        with database.connection(self.db) as conn:
            ce.update_color(conn, "1-4", ce.parse_form({"name": "Z", "hex_value": before["hex_value"]}).updates)
        self.assertEqual(self.row("1-4")["pigment_code"], before["pigment_code"])
        with database.connection(self.db) as conn:
            ce.update_color(conn, "1-4", ce.parse_form({"name": "Z", "pigment_code": ""}).updates)
        self.assertIsNone(self.row("1-4")["pigment_code"], "an explicitly blank box does clear it")

    def test_untouched_columns_are_left_alone(self):
        before = self.row("1-4")
        with database.connection(self.db) as conn:
            ce.update_color(conn, "1-4", ce.parse_form({"name": "Z"}).updates)
        after = self.row("1-4")
        for k in ("number", "hex_value", "is_basic", "electronic_hex", "measured_hex", "verified_at", "created_at",
                  "is_custom_mix", "in_brand_library", "calibration_photo_filename"):
            self.assertEqual(after[k], before[k], k)

    def test_missing_color_is_an_error(self):
        with database.connection(self.db) as conn:
            with self.assertRaises(ce.NotFound):
                ce.update_color(conn, "99-99999", {"name": "x"})

    def test_new_color_confirm_logging_flag(self):
        with database.connection(self.db) as conn:
            ce.update_color(conn, "1-4", {"name": "Quiet"})
            ce.update_color(conn, "1-5", {"name": "Loud", "brand": "B"}, log_new_color=True)
        self.assertEqual(self.log(), [("color_added", "Loud (B)")])


class CreateTests(Base):

    def test_new_color_is_a_custom_mix_in_the_brand_library_and_numbered_after_the_last(self):
        with database.connection(self.db) as conn:
            last = conn.execute("SELECT number FROM colors WHERE brand='Golden Heavy Body' ORDER BY "
                                + core_colors.__dict__.get("NUMBER_SORT_SQL", "number") + " DESC LIMIT 1").fetchone()
        with database.connection(self.db) as conn:
            n = ce.create_color(conn, ce.parse_form({"name": "A", "brand": "Golden Heavy Body", "hex_value": "#123456"}).updates)
        r = self.row(n)
        self.assertEqual((r["is_custom_mix"], r["in_brand_library"], r["medium"]), (1, 1, "Acrylic"))
        prefix, seq = n.split("-")
        self.assertEqual(prefix, "1")
        self.assertEqual(int(seq), 1 + max(int(x[0].split("-")[1]) for x in
                                           sqlite3.connect(self.db).execute("SELECT number FROM colors WHERE brand='Golden Heavy Body' AND number <> ?", (n,))))

    def test_new_color_joins_the_palette_only_while_there_is_room(self):
        with database.connection(self.db) as conn:
            conn.execute("UPDATE settings SET max_basic_colors = (SELECT COUNT(*) FROM colors WHERE is_basic = 1 AND (medium='Acrylic' OR medium IS NULL))")
            full = ce.create_color(conn, ce.parse_form({"name": "Full", "brand": "Golden Heavy Body", "hex_value": "#111111"}).updates)
            conn.execute("UPDATE settings SET max_basic_colors = max_basic_colors + 1")
            roomy = ce.create_color(conn, ce.parse_form({"name": "Roomy", "brand": "Golden Heavy Body", "hex_value": "#222222"}).updates)
        self.assertFalse(self.row(full)["is_basic"])
        self.assertEqual(self.row(roomy)["is_basic"], 1)

    def test_guessed_catalog_lab_is_kept_only_while_the_hex_is_the_guess(self):
        g = ce.guess_defaults("Cadmium Red Light")
        with database.connection(self.db) as conn:
            same = ce.create_color(conn, ce.parse_form({"name": "Cadmium Red Light", "hex_value": g["hex_value"]}).updates, g)
            other = ce.create_color(conn, ce.parse_form({"name": "Cadmium Red Light", "hex_value": "#010101"}).updates, g)
        self.assertAlmostEqual(self.row(same)["lab_l"], g["lab_l"])
        self.assertIsNone(self.row(other)["lab_l"])

    def test_create_is_one_transaction_and_logs_once(self):
        with self.assertRaises(RuntimeError):
            with database.connection(self.db) as conn:
                ce.create_color(conn, ce.parse_form({"name": "Gone", "hex_value": "#123456"}).updates)
                raise RuntimeError("cancelled")
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM colors WHERE name='Gone'").fetchone()[0], 0)
        self.assertEqual(self.log(), [])
        with database.connection(self.db) as conn:
            ce.create_color(conn, ce.parse_form({"name": "Kept", "hex_value": "#123456"}).updates)
        self.assertEqual(self.log(), [("color_added", "Kept")])

    def test_blank_brand_color_gets_the_zero_bucket(self):
        with database.connection(self.db) as conn:
            n = ce.create_color(conn, ce.parse_form({"name": "Orphan", "hex_value": "#123456"}).updates)
        self.assertTrue(n.startswith("0-"))


class DeleteTests(Base):
    def _populate(self, number):
        with database.connection(self.db) as conn:
            conn.execute("INSERT INTO projects (id, name, brand) VALUES (1, 'P', 'Golden Heavy Body')")
            conn.execute("INSERT INTO project_colors (project_id, color_number) VALUES (1, ?)", (number,))
            conn.execute("UPDATE presets SET slot1_num = ? WHERE id = (SELECT MIN(id) FROM presets)", (number,))
            conn.execute("UPDATE settings SET compare_slot_1 = ?", (number,))
            conn.execute("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES (?, 'now', ?)",
                         (number, '[{"number": "1-2", "name": "y", "percentage": 50}]'))

    def test_dependents_report_counts_what_would_go(self):
        self._populate("1-3")
        with database.connection(self.db) as conn:
            d = core_colors.dependents_of(conn, ["1-3"])
            self.assertEqual((d["recipes"], d["project_memberships"], d["preset_slots"], d["compare_slots"]), (1, 1, 1, 1))
            conn.execute("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES ('1-5', 'now', ?)",
                         ('[{"number": "1-3", "name": "x", "percentage": 50}]',))
            self.assertEqual(core_colors.dependents_of(conn, ["1-3"])["ingredient_references"], 1)
            self.assertEqual(core_colors.dependents_of(conn, [])["recipes"], 0)

    def test_a_color_in_use_is_not_deleted(self):
        self._populate("1-3")
        with database.connection(self.db) as conn:
            conn.execute("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES ('1-5', 'now', ?)",
                         ('[{"number": "1-3", "name": "x", "percentage": 50}]',))
            with self.assertRaises(ce.InUse) as caught:
                ce.delete_color(conn, "1-3")
            places = " | ".join(caught.exception.places)
            for wanted in ("the recipe of", "the project P", "the Mixer preset"):
                self.assertIn(wanted, places)
            self.assertNotIn("1-3", core_colors.uses_of(conn, ["1-9"]))
            self.assertIn("1-3", core_colors.uses_of(conn, ["1-3"]))
            self.assertNotIn("the recipe of", " ".join(core_colors.uses_of(conn, ["1-3", "1-5"])["1-3"]),
                             "a mix deleted along with its ingredient does not hold it back")
        self.assertIsNotNone(self.row("1-3"))

    def test_delete_cleans_its_own_records_and_logs(self):
        self._populate("1-3")
        with database.connection(self.db) as conn:
            conn.execute("DELETE FROM project_colors")
            conn.execute("UPDATE presets SET slot1_num = NULL")
            report = ce.delete_color(conn, "1-3")
        self.assertEqual(report["deleted"], 1)
        self.assertIsNone(self.row("1-3"))
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM project_colors").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM recipes WHERE color_number='1-3'").fetchone()[0], 0)
            self.assertIsNone(conn.execute("SELECT compare_slot_1 FROM settings").fetchone()[0])
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.log()[-1][0], "color_deleted")

    def test_deleting_a_missing_color_is_an_error(self):
        with database.connection(self.db) as conn:
            with self.assertRaises(ce.NotFound):
                ce.delete_color(conn, "99-99999")


if __name__ == "__main__":
    unittest.main()
