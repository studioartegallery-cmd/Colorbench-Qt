# rev 1.2
"""colorbench.core.compare, and the /compare_colors route that now delegates to it (step 4g)."""
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import compare, database
from fixture_db import fixture_db_path


class CompareTests(unittest.TestCase):
    def test_identical_colors_have_no_difference(self):
        r = compare.compare_colors("#A3512F", "a3512f")
        self.assertEqual(r["delta_e"], 0)
        self.assertEqual(r["color1"], r["color2"])

    def test_the_report_has_lab_munsell_and_a_rounded_delta_e(self):
        r = compare.compare_colors("#FFFFFF", "#000000")
        self.assertGreater(r["color1"]["L"], 99)
        self.assertLess(r["color2"]["L"], 1)
        self.assertGreater(r["delta_e"], 90)
        self.assertEqual(r["delta_e"], round(r["delta_e"], 2))
        self.assertIn("munsell", r["color1"])

    def test_bad_input_is_refused(self):
        for a, b in (("", "#FFFFFF"), ("#FFF", "#000000"), (None, None), ("zzzzzz", "#000000")):
            with self.assertRaisesRegex(ValueError, "need two valid hex colors"):
                compare.compare_colors(a, b)

class PageRulesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def conn(self):
        return database.connection(self.db)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def test_candidates_are_every_color_not_only_the_library(self):
        self.sql("UPDATE colors SET in_brand_library = 0 WHERE number = '1-1'")
        with self.conn() as conn:
            everything = compare.candidates(conn)
        self.assertEqual(len(everything), self.sql("SELECT COUNT(*) FROM colors")[0][0])
        self.assertIn("1-1", [c["number"] for c in everything])
        fams = [c["family"] for c in everything]
        self.assertEqual(fams, sorted(fams))

    def test_candidate_filters(self):
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-1', '1-9')")
        with self.conn() as conn:
            self.assertEqual({c["number"] for c in compare.candidates(conn, basic_only=True)}, {"1-1", "1-9"})
            golden = compare.candidates(conn, brand="golden heavy body")
            self.assertTrue(golden and all(c["brand"] == "Golden Heavy Body" for c in golden))
            fam = golden[0]["family"]
            only = compare.candidates(conn, family=fam.upper())
            self.assertTrue(only and all(c["family"].lower() == fam.lower() for c in only))
            numbered = [c["number"] for c in compare.candidates(conn, text="1-9")]
            self.assertIn("1-9", numbered)
            self.assertTrue(all("1-9" in n for n in numbered))
            by_name = compare.candidates(conn, text="ULTRAMARINE")
            self.assertTrue(by_name and all("ultramarine" in c["name"].lower() for c in by_name))
            self.assertEqual(compare.candidates(conn, text="no such thing"), [])

    def test_brands_include_unregistered_ones_once_each_sorted(self):
        self.sql("UPDATE colors SET brand = 'zed maker' WHERE number = '1-1'")
        self.sql("UPDATE colors SET brand = '  ' WHERE number = '1-2'")
        self.sql("UPDATE colors SET brand = 'aardvark paints' WHERE number = '1-3'")
        with self.conn() as conn:
            b = compare.brands(conn)
        self.assertIn("zed maker", b)
        self.assertNotIn("  ", b)
        self.assertEqual(len(b), len(set(b)))
        self.assertEqual(b, sorted(b, key=str.lower))
        self.assertLess(b.index("aardvark paints"), b.index("Golden Heavy Body"), "ordered without regard to case")

    def test_records_and_typed_hex(self):
        with self.conn() as conn:
            rec = compare.color_record(conn, "1-3")
            self.assertEqual(rec["name"], "Yellow Ochre")
            self.assertTrue(rec["hex_value"].startswith("#"))
            self.assertIsNone(compare.color_record(conn, "99-99"))
        self.assertEqual(compare.typed_hex(" a3c29b "), {"number": None, "name": "Custom hex", "brand": "", "hex_value": "#A3C29B", "munsell": ""})
        self.assertIsNone(compare.typed_hex("A3C29"))
        self.assertIsNone(compare.munsell_of("nope"))
        self.assertTrue(compare.munsell_of("#336699"))

    def test_slot_refusals_say_why_and_change_nothing(self):
        with self.conn() as conn:
            for slot, number, text in [(1, "", "missing slot or color number"), (3, "1-1", "slot must be 1 or 2"),
                                       (1, "99-99", "no color numbered 99-99"), (0, "1-1", "slot must be 1 or 2")]:
                with self.assertRaisesRegex(compare.CompareError, text):
                    compare.set_slot(conn, slot, number)
            self.assertEqual(compare.get_slots(conn), {"slot1": None, "slot2": None})
            slots, both = compare.set_slot(conn, 1, " 1-1 ")
            self.assertEqual((slots["slot1"]["number"], both), ("1-1", False))
            self.assertTrue(compare.set_slot(conn, 2, "1-9")[1])
        self.assertEqual(self.sql("SELECT compare_slot_1, compare_slot_2 FROM settings"), [("1-1", "1-9")])

    def test_a_deleted_color_in_a_slot_counts_as_empty_and_reset_clears_both(self):
        with self.conn() as conn:
            compare.set_slot(conn, 1, "1-1")
            compare.set_slot(conn, 2, "1-9")
        self.sql("PRAGMA foreign_keys=OFF")
        self.sql("DELETE FROM colors WHERE number = '1-9'")
        with self.conn() as conn:
            slots = compare.get_slots(conn)
            self.assertEqual((slots["slot1"]["number"], slots["slot2"]), ("1-1", None))
            compare.reset_slots(conn)
            self.assertEqual(compare.get_slots(conn), {"slot1": None, "slot2": None})

if __name__ == "__main__":
    unittest.main()
