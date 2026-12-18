# rev 1.1
"""colorbench.core.color_wheel and prediction.predict_recipe_for_hex (Qt migration step 4k)."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import color_wheel as cw, database, prediction
from fixture_db import fixture_db_path

BRAND = "Golden Heavy Body"


class ConversionTests(unittest.TestCase):
    def test_normalise_hex(self):
        for raw, want in [("a3512f", "#A3512F"), ("#a3512F", "#A3512F"), ("  #336699 ", "#336699"),
                          ("", None), (None, None), ("#12345", None), ("1234567", None), ("##123456", None),
                          ("#GGGGGG", None), ("abc", None)]:
            self.assertEqual(cw.normalise_hex(raw), want, raw)

    def test_hsv_to_hex_primaries_and_value(self):
        for (h, s, v), want in [((0, 1, 1), "#FF0000"), ((120, 1, 1), "#00FF00"), ((240, 1, 1), "#0000FF"),
                                ((60, 1, 1), "#FFFF00"), ((180, 1, 1), "#00FFFF"), ((300, 1, 1), "#FF00FF"),
                                ((0, 0, 1), "#FFFFFF"), ((0, 0, 0.5), "#808080"), ((200, 1, 0), "#000000"),
                                ((360, 1, 1), "#FF0000"), ((-120, 1, 1), "#0000FF"), ((30, 1, 1), "#FF8000"), ((90, 1, 1), "#80FF00"), ((150, 1, 1), "#00FF80"),
                                ((210, 1, 1), "#0080FF"), ((270, 1, 1), "#8000FF"), ((330, 1, 1), "#FF0080"),
                                ((0, .5, 1), "#FF8080"), ((120, 1, .5), "#008000")]:
            self.assertEqual(cw.hsv_to_hex(h, s, v), want, (h, s, v))

    def test_hex_to_hsv(self):
        self.assertEqual(cw.hex_to_hsv("#FF0000"), (0, 1, 1))
        h, s, v = cw.hex_to_hsv("#00FF80")
        self.assertAlmostEqual(h, 150.1176, places=3)
        self.assertEqual((round(s, 6), round(v, 6)), (1, 1))
        self.assertEqual(cw.hex_to_hsv("#000000"), (0, 0, 0))
        h, s, v = cw.hex_to_hsv("#FF00FF")
        self.assertEqual(h, 300)
        h, s, v = cw.hex_to_hsv("#FF0080")
        self.assertAlmostEqual(h, 329.8824, places=3)
        h, s, v = cw.hex_to_hsv("#404080")
        self.assertAlmostEqual(s, 0.5, places=2)
        self.assertAlmostEqual(v, 128 / 255, places=4)

    def test_round_trip(self):
        for hx in ["#A3512F", "#336699", "#010203", "#FEDCBA", "#7F7F7F", "#00FF00"]:
            self.assertEqual(cw.hsv_to_hex(*cw.hex_to_hsv(hx)), hx)

    def test_brightness_choice_and_clamp(self):
        self.assertEqual(cw.brightness_choice(1.0), ("preset", 100))
        self.assertEqual(cw.brightness_choice(0.75), ("preset", 75))
        self.assertEqual(cw.brightness_choice(0.25), ("preset", 25))
        self.assertEqual(cw.brightness_choice(0.62), ("custom", 62))
        self.assertEqual(cw.brightness_choice(0), ("custom", 1))
        self.assertEqual(cw.brightness_choice(5), ("preset", 100))
        self.assertEqual((cw.clamp_value(-1), cw.clamp_value(0.5), cw.clamp_value(2)), (0.01, 0.5, 1.0))

    def test_positions_put_hue_zero_at_the_top_going_clockwise(self):
        x, y = cw.position_of(0, 1, 100)
        self.assertEqual((round(x, 6), round(y, 6)), (0, -100))
        x, y = cw.position_of(90, 0.5, 100)
        self.assertEqual((round(x, 6), round(y, 6)), (50, 0))
        x, y = cw.position_of(180, 1, 100)
        self.assertEqual((round(x, 6), round(y, 6)), (0, 100))
        self.assertEqual(cw.position_of(77, 0, 100), (0, 0))

    def test_point_to_hs_inverts_position_and_ignores_outside(self):
        for h, s in [(0, 1), (45, .5), (90, .8), (181, .3), (359, 1), (270, .6)]:
            dx, dy = cw.position_of(h, s, 200)
            got = cw.point_to_hs(dx, dy, 200)
            self.assertAlmostEqual(got[0], h, places=6)
            self.assertAlmostEqual(got[1], s, places=6)
        self.assertIsNone(cw.point_to_hs(150, 150, 200))
        self.assertIsNotNone(cw.point_to_hs(200, 0, 200))
        self.assertEqual(cw.point_to_hs(0, 0, 200), (0.0, 0.0))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.sql("UPDATE settings SET prediction_pool = 'library'")  # the fixture has no Palette colors

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def add(self, hex_value, brand=BRAND, medium="Acrylic", **kw):
        with database.connection(self.db) as conn:
            return cw.add_to_library(conn, hex_value, brand, medium, **kw)


class AddToLibraryTests(Base):
    def test_creates_a_custom_color_in_the_working_brand_with_its_recipe(self):
        res = self.add("#a3512f")
        self.assertTrue(res["ok"])
        row = self.sql("SELECT brand, hex_value, medium, is_custom_mix, in_brand_library, name FROM colors WHERE number = ?", res["number"])[0]
        self.assertEqual(row[:5], (BRAND, row[1], "Acrylic", 1, 1))
        self.assertEqual(row[5], res["name"])
        recipe = self.sql("SELECT ingredients_json FROM recipes WHERE color_number = ?", res["number"])
        self.assertEqual(len(recipe), 1, "a color is never created without its recipe")
        ingredients = json.loads(recipe[0][0])
        self.assertTrue(1 <= len(ingredients) <= 5)
        self.assertAlmostEqual(sum(i["percentage"] for i in ingredients), 100, delta=0.5)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 0)
        self.assertIn(("color_added", f"{res['name']} ({BRAND})"), self.sql("SELECT event_type, label FROM activity_log"))

    def test_the_recipe_uses_only_the_working_brand(self):
        res = self.add("#336699")
        brands = {self.sql("SELECT brand FROM colors WHERE number = ?", i["number"])[0][0]
                  for i in json.loads(self.sql("SELECT ingredients_json FROM recipes WHERE color_number = ?", res["number"])[0][0])}
        self.assertEqual(brands, {BRAND})

    def test_a_hex_already_in_the_library_is_refused_with_its_number(self):
        existing = self.sql("SELECT number, hex_value FROM colors WHERE in_brand_library = 1 LIMIT 1")[0]
        before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        with self.assertRaises(cw.WheelError) as cm:
            self.add(existing[1].lower())
        self.assertTrue(cm.exception.duplicate)
        self.assertEqual(cm.exception.existing_number, existing[0])
        self.assertEqual(str(cm.exception), f"{existing[1]} is already in the library (#{existing[0]}).")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], before)

    def test_a_second_add_of_the_same_hex_is_a_duplicate(self):
        self.add("#336699")
        with self.assertRaises(cw.WheelError) as cm:
            self.add("336699")
        self.assertTrue(cm.exception.duplicate)

    def test_bad_hex(self):
        for bad in ("", "zz", "#12345", None):
            with self.assertRaisesRegex(cw.WheelError, "valid hex color") as cm:
                self.add(bad)
            self.assertFalse(cm.exception.duplicate)

    def test_nothing_is_created_when_no_recipe_can_be_found(self):
        before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        with self.assertRaisesRegex(cw.WheelError, "no colors available"):
            self.add("#123456", brand="Nobody Brand")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], before)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number NOT IN (SELECT number FROM colors)")[0][0], 0)

    def test_palette_only_limits_the_recipe_to_the_palette(self):
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-9', '1-3', '1-12')")
        res = self.add("#336699", basic_only=True)
        numbers = {i["number"] for i in json.loads(self.sql("SELECT ingredients_json FROM recipes WHERE color_number = ?", res["number"])[0][0])}
        self.assertLessEqual(numbers, {"1-9", "1-3", "1-12"})

    def test_ignore_custom_leaves_custom_colors_out_of_the_recipe(self):
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number IN ('1-9', '1-3')")
        res = self.add("#353464", ignore_custom=True)
        numbers = {i["number"] for i in json.loads(self.sql("SELECT ingredients_json FROM recipes WHERE color_number = ?", res["number"])[0][0])}
        self.assertFalse(numbers & {"1-9", "1-3"})

    def test_a_non_acrylic_medium_does_not_pull_in_never_set_colors(self):
        self.sql("UPDATE colors SET medium = NULL WHERE brand = ?", BRAND)
        with database.connection(self.db) as conn:
            self.assertFalse(prediction.predict_recipe_for_hex(conn, "#336699", BRAND, False, False, medium="Oil")["ok"])
            self.assertTrue(prediction.predict_recipe_for_hex(conn, "#336699", BRAND, False, False, medium="Acrylic")["ok"])
            self.assertTrue(prediction.predict_recipe_for_hex(conn, "#336699", BRAND, False, False, medium="all")["ok"])
        self.sql("UPDATE colors SET medium = 'Oil' WHERE number IN ('1-9', '1-3', '1-12')")
        with database.connection(self.db) as conn:
            res = prediction.predict_recipe_for_hex(conn, "#336699", BRAND, False, False, medium="Oil")
        self.assertTrue(res["ok"])
        self.assertEqual(res["medium"], "Oil")
        self.assertLessEqual({i["number"] for i in res["ingredients"]}, {"1-9", "1-3", "1-12"})

    def test_predict_can_exclude_a_color_from_its_own_pool(self):
        with database.connection(self.db) as conn:
            hx = conn.execute("SELECT hex_value FROM colors WHERE number = '1-9'").fetchone()[0]
            with_it = prediction.predict_recipe_for_hex(conn, hx, BRAND, False, False)
            without = prediction.predict_recipe_for_hex(conn, hx, BRAND, False, False, exclude_number="1-9")
        self.assertIn("1-9", [i["number"] for i in with_it["ingredients"]])
        self.assertNotIn("1-9", [i["number"] for i in without["ingredients"]])

if __name__ == "__main__":
    unittest.main()
