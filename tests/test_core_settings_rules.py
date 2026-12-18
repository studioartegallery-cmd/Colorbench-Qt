# rev 1.0
"""Direct rules of colorbench/core/settings.py: saving, the lists, presets, screens and the activity log.
(These were checked against the Flask routes while both existed; the expected values below are what the two agreed on.)"""
import csv
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path

from colorbench.core import database, settings as cs
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def conn(self):
        return database.connection(self.db)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall(); c.commit(); return rows

    def outcome(self, fn, *a):
        try:
            with self.conn() as conn:
                fn(conn, *a)
            return None
        except cs.SettingsError as exc:
            return str(exc)


class SaveSettingsTests(Base):
    def saved(self, username, pcts, max_basic, pool):
        with self.conn() as conn:
            cs.save_settings(conn, username, pcts, max_basic, pool)
            s = cs.get_settings(conn)
        return s["username"], s["percentages"], s["max_basic_colors"], s["prediction_pool"]

    def test_values_are_trimmed_and_bad_percentages_become_zero(self):
        self.assertEqual(self.saved("  Rico ", ["10", "20.5", "", "abc", "nan"], "12", "library"),
                         ("Rico", [10.0, 20.5, 0.0, 0.0, 0.0], 12, "library"))

    def test_out_of_range_or_non_finite_values_fall_back(self):
        self.assertEqual(self.saved("", ["-5", "inf", "100001", "0", "7"], "0", "other"),
                         ("", [0.0, 0.0, 0.0, 0.0, 7.0], 500, "basic"))

    def test_a_non_integer_or_negative_basic_set_size_means_the_default(self):
        self.assertEqual(self.saved("x", ["1", "2", "3", "4", "5"], "3.5", "")[2:], (500, "basic"))
        self.assertEqual(self.saved("y", ["1", "2", "3", "4", "5"], "-2", "basic")[2:], (500, "basic"))

    def test_defaults(self):
        with self.conn() as conn:
            s = cs.get_settings(conn)
        self.assertEqual((s["percentages"], s["max_basic_colors"], s["prediction_pool"]),
                         ([50.0, 50.0, 25.0, 25.0, 12.5], 500, "basic"))
        self.assertEqual((cs.DEFAULT_BASIC_SET_MAX, cs.DEFAULT_PREDICTION_POOL), (500, "basic"))
        self.assertEqual(cs.GAMUT_MODES, ("srgb", "display-p3", "a98-rgb"))
        self.assertEqual(cs.DEFAULT_SLOT_PERCENTAGES, [50, 50, 25, 25, 12.5])

    def test_username_none_leaves_the_stored_name(self):
        with self.conn() as conn:
            cs.save_settings(conn, "Keep", [1, 2, 3, 4, 5], 5, "basic")
            cs.save_settings(conn, None, [1, 2, 3, 4, 6], 5, "basic")
            self.assertEqual(cs.get_settings(conn)["username"], "Keep")
            self.assertEqual(cs.get_settings(conn)["percentages"][4], 6)

    def test_welcome_flag(self):
        for show in (False, True):
            with self.conn() as conn:
                cs.set_welcome_at_launch(conn, show)
                self.assertEqual(cs.get_settings(conn)["welcome_at_launch"], show)
            self.assertEqual(self.sql("SELECT welcome_at_launch FROM settings")[0][0], int(show))


class ListTests(Base):
    def test_families(self):
        self.assertIsNone(self.outcome(cs.add_family, "  Metallics "))
        self.assertEqual(self.outcome(cs.add_family, ""), "A family needs a name.")
        for dup in ("blues", "BLUES", "blacks"):
            self.assertEqual(self.outcome(cs.add_family, dup), f'"{dup.lower()}" is already in the list.'
                             if dup != "BLUES" else '"blues" is already in the list.')
        with self.conn() as conn:
            names = [f["name"] for f in cs.families(conn)]
        self.assertEqual(names[5], "metallics", "stored trimmed and lower case, in order")
        self.assertEqual(len(names), 11)
        self.assertRegex(self.outcome(cs.delete_family, "blacks"), r'^"blacks" is still on \d+ colors -- reassign them first\.$')
        self.assertIsNone(self.outcome(cs.delete_family, "nonexistent"), "deleting something that is not there is harmless")
        self.assertIsNone(self.outcome(cs.delete_family, "metallics"))
        with self.conn() as conn:
            self.assertEqual(len(cs.families(conn)), 10)

    def test_brands(self):
        self.assertIsNone(self.outcome(cs.add_brand, "Winsor & Newton"))
        self.assertEqual(self.outcome(cs.add_brand, ""), "A brand needs a name.")
        self.assertEqual(self.outcome(cs.add_brand, "golden heavy body"), '"golden heavy body" is already in the list.')
        self.assertIsNone(self.outcome(cs.add_brand, "  New Brand  "))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM brands WHERE name = 'New Brand'")[0][0], 1, "trimmed")
        self.assertEqual(self.outcome(cs.delete_brand, "Golden Heavy Body"),
                         '"Golden Heavy Body" is still on 128 colors -- reassign them first.')
        self.assertIsNone(self.outcome(cs.delete_brand, "ghost"))
        self.assertIsNone(self.outcome(cs.delete_brand, "Winsor & Newton"))

    def test_a_new_brand_gets_a_sort_order_and_an_unused_one_can_go(self):
        with self.conn() as conn:
            cs.add_brand(conn, "Fresh Brand")
            row = conn.execute("SELECT sort_order FROM brands WHERE name='Fresh Brand'").fetchone()
            self.assertIsNotNone(row["sort_order"])
            cs.delete_brand(conn, "Fresh Brand")
            self.assertIsNone(conn.execute("SELECT 1 FROM brands WHERE name='Fresh Brand'").fetchone())

    def test_a_brand_with_a_project_stays(self):
        self.assertIsNone(self.outcome(cs.add_brand, "Empty Brand"))
        self.sql("INSERT INTO projects (name, brand, created_at) VALUES ('Sea', 'Empty Brand', 'now')")
        self.assertEqual(self.outcome(cs.delete_brand, "Empty Brand"), '"Empty Brand" still has 1 project -- delete it first.')

    def test_mediums_and_the_acrylic_null_rule(self):
        self.assertIsNone(self.outcome(cs.add_medium, "Pastel"))
        self.assertEqual(self.outcome(cs.add_medium, ""), "A medium needs a name.")
        self.assertEqual(self.outcome(cs.add_medium, "acrylic"), '"acrylic" is already in the list.')
        self.assertIsNone(self.outcome(cs.add_medium, " Gouache "))
        self.sql("UPDATE colors SET medium = NULL WHERE medium = 'Acrylic'")        # old rows carry no medium: they are Acrylic
        self.assertEqual(self.outcome(cs.delete_medium, "Acrylic"), '"Acrylic" is still on 785 colors -- reassign them first.')
        self.assertEqual(self.outcome(cs.delete_medium, "Oil"), '"Oil" is still on 55 colors -- reassign them first.')
        self.assertIsNone(self.outcome(cs.delete_medium, "ghost"))
        self.assertIsNone(self.outcome(cs.delete_medium, "Pastel"))
        with self.conn() as conn:
            self.assertEqual([(m["name"], m["color_count"]) for m in cs.mediums(conn)],
                             [("Acrylic", 785), ("Gouache", 0), ("Oil", 55), ("Watercolor", 24)])

    def test_singular_and_plural_in_the_message(self):
        with self.conn() as conn:
            conn.execute("UPDATE colors SET family = 'solo fam' WHERE number = '1-1'")
            conn.execute("INSERT INTO families (name) VALUES ('solo fam')")
            with self.assertRaisesRegex(cs.SettingsError, "still on 1 color --"):
                cs.delete_family(conn, "solo fam")
            with self.assertRaisesRegex(cs.SettingsError, "colors --"):
                cs.delete_brand(conn, "Golden Heavy Body")


SLOTS = [("1-1", "50"), ("1-2", "25.5"), ("", ""), (None, None), ("1-3", "")]


class PresetTests(Base):
    def setUp(self):
        super().setUp()
        self.sql("DELETE FROM presets")

    def test_add_update_delete(self):
        with self.conn() as conn:
            first = cs.add_preset(conn, "  Jar ", SLOTS)
            second = cs.add_preset(conn, "", [])
            cs.update_preset(conn, first, "Jar2", [("1-4", "10")] * 5)
            cs.delete_preset(conn, second)
            rows = cs.presets(conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["id"], rows[0]["name"]), (first, "Jar2"))
        self.assertEqual([(rows[0][f"slot{i}_num"], rows[0][f"slot{i}_pct"]) for i in range(1, 6)], [("1-4", 10.0)] * 5)

    def test_slots_are_stored_trimmed_with_blanks_as_null(self):
        with self.conn() as conn:
            cs.add_preset(conn, "  Jar ", SLOTS)
            row = cs.presets(conn)[0]
        self.assertEqual(row["name"], "Jar")
        self.assertEqual([(row[f"slot{i}_num"], row[f"slot{i}_pct"]) for i in range(1, 6)],
                         [("1-1", 50.0), ("1-2", 25.5), (None, None), (None, None), ("1-3", None)])

    def test_blank_slots_are_null_and_untitled_is_the_default_name(self):
        with self.conn() as conn:
            pid = cs.add_preset(conn, "", [("", ""), (None, " ")])
            row = cs.presets(conn)[0]
        self.assertEqual(row["name"], "Untitled")
        self.assertTrue(all(row[f"slot{i}_{p}"] is None for i in range(1, 6) for p in ("num", "pct")))
        self.assertEqual(pid, row["id"])

    def test_deliberate_stricter_rules(self):
        with self.conn() as conn:
            for bad, msg in ((("1-1", "nan"), "Slot 1: the percentage"), (("1-1", "inf"), "Slot 1"),
                             (("1-1", "-1"), "Slot 1"), (("1-1", "abc"), "Slot 1"),
                             (("99-999", "5"), "no color numbered 99-999")):
                with self.assertRaisesRegex(cs.SettingsError, msg):
                    cs.add_preset(conn, "x", [bad])
            self.assertEqual(cs.presets(conn), [])
            pid = cs.add_preset(conn, "ok", [("1-1", "5")])
            with self.assertRaises(cs.SettingsError):
                cs.update_preset(conn, pid, "ok", [("1-1", "nan")])
            self.assertEqual(cs.presets(conn)[0]["slot1_pct"], 5.0, "a refused update leaves the row alone")

    def test_slot_errors_name_the_right_slot(self):
        with self.conn() as conn:
            with self.assertRaisesRegex(cs.SettingsError, "Slot 3"):
                cs.add_preset(conn, "x", [("1-1", "1"), ("1-2", "2"), ("1-3", "zzz")])


class ScreenTests(Base):
    def test_add_update_delete_set_active(self):
        with self.conn() as conn:
            dell = cs.add_screen(conn, "Dell", "U2720Q", "display-p3")
            laptop = cs.add_screen(conn, "Laptop", "", "bogus")
            with self.assertRaisesRegex(cs.SettingsError, "needs a name"):
                cs.add_screen(conn, "  ", "x")
            cs.update_screen(conn, laptop, "Laptop2", "  M  ", "a98-rgb")
            cs.set_active_screen(conn, laptop)
            cs.delete_screen(conn, dell)
            rows = cs.screens(conn)
        self.assertEqual([(s["name"], s["model"], s["gamut_mode"], s["is_active"]) for s in rows],
                         [("Laptop2", "M", "a98-rgb", 1)])

    def test_an_unknown_gamut_is_stored_as_srgb_and_an_empty_model_as_null(self):
        with self.conn() as conn:
            cs.add_screen(conn, "Laptop", "", "bogus")
            row = cs.screens(conn)[0]
        self.assertEqual((row["gamut_mode"], row["model"]), ("srgb", None))

    def test_first_screen_is_active_and_only_one_ever_is(self):
        with self.conn() as conn:
            a = cs.add_screen(conn, "A")
            b = cs.add_screen(conn, "B")
            self.assertEqual([s["is_active"] for s in cs.screens(conn)], [0, 1], "newest first; A active")
            cs.set_active_screen(conn, b)
            self.assertEqual({s["name"]: s["is_active"] for s in cs.screens(conn)}, {"A": 0, "B": 1})
            cs.update_screen(conn, a, "A2", "", "srgb")
            self.assertEqual({s["name"]: s["is_active"] for s in cs.screens(conn)}, {"A2": 0, "B": 1})

    def test_unknown_screen_id_keeps_the_current_active_one(self):
        with self.conn() as conn:
            cs.add_screen(conn, "A")
            self.assertFalse(cs.set_active_screen(conn, 999))
            self.assertEqual(cs.screens(conn)[0]["is_active"], 1)


class ActivityLogTests(Base):
    def seed(self):
        self.sql("DELETE FROM activity_log")
        with closing(sqlite3.connect(self.db)) as c:
            c.executemany("INSERT INTO activity_log (event_type, label, created_at) VALUES (?,?,?)", [
                ("color_added", "Newer, with comma", "2026-05-02T10:00:00"),
                ("mix_saved", 'Old "quoted"', "2026-05-01T09:00:00"),
                ("color_added", "Today", datetime.now().strftime("%Y-%m-%dT08:00:00")),
            ])
            c.commit()

    def test_export_writes_all_rows_oldest_first(self):
        self.seed()
        out = self.dir / "out"
        with self.conn() as conn:
            path, count = cs.export_activity_log(conn, out, now=datetime(2026, 6, 1, 12, 30, 5))
        self.assertEqual(path.name, "activity_log_2026-06-01_123005.csv")
        self.assertEqual(count, 3)
        rows = list(csv.reader(open(path, newline="", encoding="utf-8")))
        self.assertEqual(rows[0], ["event_type", "label", "created_at"])
        self.assertEqual([r[1] for r in rows[1:3]], ['Old "quoted"', "Newer, with comma"])
        self.assertEqual(rows[3][1], "Today")

    def test_export_to_an_unwritable_place_says_so(self):
        blocker = self.dir / "file"
        blocker.write_text("x")
        with self.conn() as conn:
            with self.assertRaisesRegex(cs.SettingsError, "Could not save the CSV"):
                cs.export_activity_log(conn, blocker / "sub")

    def test_delete_past_keeps_today(self):
        self.seed()
        with self.conn() as conn:
            n = cs.delete_past_activity(conn)
        self.assertEqual(n, 2)
        self.assertEqual([r[0] for r in self.sql("SELECT label FROM activity_log")], ["Today"])


if __name__ == "__main__":
    unittest.main()
