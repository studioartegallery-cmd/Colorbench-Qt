# rev 1.2
"""colorbench.core.palette (Qt migration step 4c), with parity against the web routes."""
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from colorbench.core import database, library, palette, schema
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def seed_palette(self, numbers=("1-1", "1-2", "1-3", "1-4", "1-5", "1-6")):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE colors SET is_basic = 0")
            conn.executemany("UPDATE colors SET is_basic = 1 WHERE number = ?", [(n,) for n in numbers])
            conn.commit()

    def flags(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return {r[0]: r[1] for r in conn.execute("SELECT number, is_basic FROM colors")}


class RuleTests(Base):
    def test_origin_wins_extracted_over_custom(self):
        self.assertEqual(palette.origin_of({"is_extracted": 1, "is_custom_mix": 1}), "Extracted")
        self.assertEqual(palette.origin_of({"is_custom_mix": 1}), "Custom")
        self.assertEqual(palette.origin_of({}), "Regular")

    def test_load_and_split(self):
        self.seed_palette()
        with database.connection(self.db) as conn:
            conn.execute("UPDATE colors SET is_custom_mix = 1 WHERE number = '1-1'")
            conn.execute("UPDATE colors SET is_extracted = 1 WHERE number = '1-2'")
            pal = palette.load_palette(conn)
        self.assertEqual(len(pal), 6)
        self.assertTrue(all(c["is_basic"] == 1 for c in pal))
        keys = [library.number_key(c["number"]) for c in pal]
        self.assertEqual(keys, sorted(keys))
        cols = palette.split_by_origin(pal)
        self.assertEqual(sum(len(v) for v in cols.values()), len(pal))
        self.assertIn("1-1", [c["number"] for c in cols["Custom"]])
        self.assertIn("1-2", [c["number"] for c in cols["Extracted"]])

    def test_context_filter_is_exact(self):
        self.seed_palette()
        with database.connection(self.db) as conn:
            pal = palette.load_palette(conn)
        shown = palette.in_context(pal, "Acrylic", "Golden Heavy Body")
        self.assertEqual(len(shown), 6)
        self.assertTrue(all(c["brand"] == "Golden Heavy Body" and c["medium_effective"] == "Acrylic" for c in shown))
        self.assertEqual(palette.in_context(pal, "Oil", "Golden Heavy Body"), [])
        self.assertEqual(palette.in_context(pal, "Acrylic", "Liquitex Basics Acrylic"), [])

    def test_capacity(self):
        self.assertEqual(palette.capacity(3, 12), {"visible": 3, "maximum": 12, "remaining": 9, "at_limit": False, "percent": 25})
        self.assertTrue(palette.capacity(12, 12)["at_limit"])
        self.assertEqual(palette.capacity(15, 12)["remaining"], 0)
        self.assertEqual(palette.capacity(0, 0)["percent"], 100)
        self.assertTrue(palette.capacity(0, 0)["at_limit"])

    def test_addable_is_manufacturer_only_in_context_and_not_already_in(self):
        with database.connection(self.db) as conn:
            conn.execute("UPDATE colors SET is_basic = 0")
            conn.execute("UPDATE colors SET is_custom_mix = 1 WHERE number = '1-1'")
            conn.execute("UPDATE colors SET is_basic = 1 WHERE number = '1-2'")
            got = palette.addable(conn, "Acrylic", "Golden Heavy Body")
        nums = [c["number"] for c in got]
        self.assertNotIn("1-1", nums, "custom colors join automatically, not by hand")
        self.assertNotIn("1-2", nums, "already in the Palette")
        self.assertTrue(all(c["brand"] == "Golden Heavy Body" for c in got))
        self.assertGreater(len(got), 100)
        fams = [(c["family"] or "zzz").lower() for c in got]
        self.assertEqual(fams, sorted(fams), "grouped by family")

    def test_addable_search_matches_name_brand_number_case_insensitively(self):
        with database.connection(self.db) as conn:
            conn.execute("UPDATE colors SET is_basic = 0")
            by_name = palette.addable(conn, "Acrylic", "Golden Heavy Body", "ZINC")
            by_num = palette.addable(conn, "acrylic", "golden heavy body", "1-4")
            none = palette.addable(conn, "Acrylic", "Golden Heavy Body", "qqqq")
        self.assertTrue(by_name and all("zinc" in c["name"].lower() for c in by_name))
        self.assertIn("1-4", [c["number"] for c in by_num])
        self.assertEqual(none, [])

    def test_add_remove_and_the_cap(self):
        with database.connection(self.db) as conn:
            conn.execute("UPDATE colors SET is_basic = 0")
            self.assertEqual(palette.add_to_palette(conn, "1-1"), palette.ADDED)
            self.assertEqual(palette.add_to_palette(conn, "1-1"), palette.ALREADY)
            self.assertEqual(palette.add_to_palette(conn, "nope"), palette.MISSING)
            conn.execute("UPDATE settings SET max_basic_colors = 1")
            self.assertEqual(palette.add_to_palette(conn, "1-2"), palette.FULL)
            self.assertEqual(palette.add_to_palette(conn, "1-1"), palette.ALREADY, "re-adding is never blocked by the cap")
            self.assertEqual(palette.read_max(conn), 1)
            self.assertTrue(palette.remove_from_palette(conn, "1-1"))
            self.assertFalse(palette.remove_from_palette(conn, "nope"))
            self.assertEqual(palette.add_to_palette(conn, "1-2"), palette.ADDED)
        self.assertEqual(self.flags()["1-1"], 0)
        self.assertEqual(self.flags()["1-2"], 1)

    def test_the_cap_is_per_medium(self):
        with database.connection(self.db) as conn:
            conn.execute("UPDATE colors SET is_basic = 0")
            oil = conn.execute("SELECT number FROM colors WHERE medium = 'Oil' LIMIT 1").fetchone()[0]
            conn.execute("UPDATE settings SET max_basic_colors = 1")
            self.assertEqual(palette.add_to_palette(conn, "1-1"), palette.ADDED)
            self.assertEqual(palette.add_to_palette(conn, oil), palette.ADDED, "Acrylic being full does not block Oil")

    def test_the_cap_is_per_brand(self):
        with database.connection(self.db) as conn:
            conn.execute("UPDATE colors SET is_basic = 0")
            other = conn.execute("SELECT number FROM colors WHERE brand = 'Liquitex Soft Body' LIMIT 1").fetchone()[0]
            conn.execute("UPDATE settings SET max_basic_colors = 1")
            self.assertEqual(palette.add_to_palette(conn, "1-1"), palette.ADDED)
            self.assertEqual(palette.add_to_palette(conn, "1-2"), palette.FULL)
            self.assertEqual(palette.add_to_palette(conn, other), palette.ADDED, "one brand being full does not block another")

    def test_the_limit_becomes_500_once_and_a_later_choice_stays(self):
        def start_again():
            with mock.patch.object(schema, "connect", lambda: database.connect(self.db)):
                schema.init_settings()
            with database.connection(self.db) as conn:
                return palette.read_max(conn)
        with database.connection(self.db) as conn:
            conn.execute("UPDATE settings SET max_basic_colors = 25")
            conn.execute("PRAGMA user_version = 0")
        self.assertEqual(start_again(), 500)
        with database.connection(self.db) as conn:
            conn.execute("UPDATE settings SET max_basic_colors = 40")
        self.assertEqual(start_again(), 40)



class LimitToPaletteTests(unittest.TestCase):
    """"Only my Palette" holds only while the Palette has a paint the search could use."""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.addCleanup(self.conn.close)
        self.conn.execute("CREATE TABLE colors (number TEXT, brand TEXT, medium TEXT, is_basic INT, "
                          "in_brand_library INT, is_custom_mix INT, is_extracted INT)")

    def add(self, number, brand="Golden", medium=None, custom=0):
        self.conn.execute("INSERT INTO colors VALUES (?, ?, ?, 1, 1, ?, 0)", (number, brand, medium, custom))

    def test_an_empty_palette_means_the_whole_library(self):
        self.assertFalse(palette.limit_to_palette(self.conn, True, "Golden", "Acrylic"))
        self.assertEqual(palette.pool_label(self.conn, "basic", "Golden", "Acrylic"), "Whole library (your Palette is empty)")

    def test_a_paint_of_the_brand_and_medium_keeps_the_search_to_the_palette(self):
        self.add("1-1")
        self.assertTrue(palette.limit_to_palette(self.conn, True, "golden", "Acrylic"))
        self.assertEqual(palette.pool_label(self.conn, "basic", "Golden", "Acrylic"), "Palette only")
        self.assertFalse(palette.limit_to_palette(self.conn, False, "Golden", "Acrylic"), "the setting says library")
        self.assertFalse(palette.limit_to_palette(self.conn, True, "Liquitex", "Acrylic"))
        self.assertFalse(palette.limit_to_palette(self.conn, True, "Golden", "Oil"))
        self.assertFalse(palette.limit_to_palette(self.conn, True, "Golden", exclude_number="1-1"))

    def test_a_palette_of_ignored_colors_counts_as_empty(self):
        self.add("1-2", custom=1)
        self.assertFalse(palette.limit_to_palette(self.conn, True, "Golden", ignore_custom=True))
        self.assertTrue(palette.limit_to_palette(self.conn, True, "Golden"))

if __name__ == "__main__":
    unittest.main()
