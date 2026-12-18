# rev 1.0
"""core.gamut: wide-gamut swatch colors (step 4t), checked against the Flask app's own conversion."""
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import database, gamut
from color_guess import hex_to_lab, lab_to_wide_gamut_css
from fixture_db import fixture_db_path


class WideHexTests(unittest.TestCase):
    def test_srgb_and_no_screen_draw_the_plain_hex(self):
        for mode in (None, "", "srgb", "nonsense"):
            self.assertIsNone(gamut.wide_hex("#336699", mode))
            self.assertIsNone(gamut.row_wide_hex({"hex_value": "#336699"}, mode))

    def test_matches_the_css_the_web_app_produced(self):
        L, a, b = 55.0, 60.0, 40.0                    # a strong red, outside sRGB
        for mode in ("display-p3", "a98-rgb"):
            css = lab_to_wide_gamut_css(L, a, b, mode)
            r, g, bl = (round(float(v) * 255) for v in re.findall(r"[\d.]+", css.split(" ", 1)[1]))
            self.assertEqual(gamut.wide_hex("#808080", mode, L, a, b), f"#{r:02X}{g:02X}{bl:02X}")

    def test_wide_differs_from_srgb_for_a_saturated_source_lab(self):
        self.assertNotEqual(gamut.wide_hex("#FF0000", "display-p3", 55.0, 80.0, 70.0), "#FF0000")

    def test_best_lab_wins_measured_then_source_then_hex(self):
        self.assertEqual(gamut.effective_lab("#336699", 1, 2, 3, 4, 5, 6), (4, 5, 6))
        self.assertEqual(gamut.effective_lab("#336699", 1, 2, 3, 4, None, 6), (1, 2, 3))
        self.assertEqual(gamut.effective_lab("#336699", 1, 2, 3, 4, 5, None), (1, 2, 3))
        self.assertEqual(gamut.effective_lab("#336699", 1, None, 3), hex_to_lab("#336699"))
        self.assertEqual(gamut.wide_hex("#336699", "display-p3", 1, 2, 3, 40, 30, -50),
                         gamut.wide_hex("#000000", "display-p3", 40, 30, -50))

    def test_a_hex_only_color_looks_almost_the_same_wide(self):
        wide = gamut.wide_hex("#336699", "display-p3")
        base = [int("336699"[i:i + 2], 16) for i in (0, 2, 4)]
        got = [int(wide[1:][i:i + 2], 16) for i in (0, 2, 4)]
        self.assertTrue(all(abs(x - y) < 40 for x, y in zip(base, got)), (base, got))

    def test_wide_function_matches_wide_hex_and_is_none_for_srgb(self):
        self.assertIsNone(gamut.wide_function(None))
        self.assertIsNone(gamut.wide_function("srgb"))
        f = gamut.wide_function("display-p3")
        self.assertEqual(f("#336699", 50.0, 10.0, -30.0), gamut.wide_hex("#336699", "display-p3", 50.0, 10.0, -30.0))
        self.assertEqual(f("#336699"), gamut.wide_hex("#336699", "display-p3"))

    def test_a_row_without_lab_columns_still_works(self):
        self.assertEqual(gamut.row_wide_hex({"hex_value": "#336699"}, "display-p3"), gamut.wide_hex("#336699", "display-p3"))
        row = {"hex_value": "#336699", "lab_l": 50.0, "lab_a": 10.0, "lab_b": -30.0}
        self.assertEqual(gamut.row_wide_hex(row, "a98-rgb"), gamut.wide_hex("#336699", "a98-rgb", 50.0, 10.0, -30.0))
        self.assertIsNone(gamut.row_wide_hex(None, "display-p3"))


class ActiveModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute(q, a); c.commit()

    def mode(self):
        with database.connection(self.db) as conn:
            return gamut.active_mode(conn)

    def test_follows_the_active_screen(self):
        self.sql("DELETE FROM screens")
        self.assertIsNone(self.mode())
        self.sql("INSERT INTO screens (name, gamut_mode, is_active) VALUES ('A', 'display-p3', 0), ('B', 'a98-rgb', 1)")
        self.assertEqual(self.mode(), "a98-rgb")
        self.sql("UPDATE screens SET is_active = CASE name WHEN 'A' THEN 1 ELSE 0 END")
        self.assertEqual(self.mode(), "display-p3")
        self.sql("UPDATE screens SET is_active = 0")
        self.assertIsNone(self.mode())

    def test_if_two_are_somehow_active_the_first_one_counts(self):
        self.sql("DELETE FROM screens")
        self.sql("INSERT INTO screens (name, gamut_mode, is_active) VALUES ('A', 'display-p3', 1), ('B', 'a98-rgb', 1)")
        self.assertEqual(self.mode(), "display-p3")

    def test_an_srgb_screen_counts_as_none(self):
        self.sql("DELETE FROM screens")
        self.sql("INSERT INTO screens (name, gamut_mode, is_active) VALUES ('A', 'srgb', 1)")
        self.assertIsNone(self.mode())


if __name__ == "__main__":
    unittest.main()
