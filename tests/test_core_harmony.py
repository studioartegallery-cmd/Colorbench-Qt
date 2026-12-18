# rev 1.1
"""colorbench.core.harmony (Qt migration step 4j)."""
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from color_guess import hex_to_lab
from colorbench.core import database, harmony
from fixture_db import fixture_db_path

BRAND = "Golden Heavy Body"


class Base(unittest.TestCase):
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

    def compute(self, number="1-9", scheme="triadic", **kw):
        with self.conn() as conn:
            return harmony.compute(conn, number, scheme, **kw)


class HueMathTests(unittest.TestCase):
    def test_circular_distance_and_side(self):
        self.assertEqual(harmony.circular_hue_distance(350, 10), 20)
        self.assertEqual(harmony.circular_hue_distance(10, 350), 20)
        self.assertEqual(harmony.circular_hue_distance(0, 180), 180)
        self.assertEqual(harmony.hue_side(0, 90), "cw")
        self.assertEqual(harmony.hue_side(0, 270), "ccw")
        self.assertEqual(harmony.hue_side(350, 10), "cw")
        self.assertEqual(harmony.hue_side(0, 180), "cw")

    def test_a_near_neutral_has_no_hue_in_either_mode(self):
        for mode in ("pure", "munsell"):
            self.assertIsNone(harmony.color_hue("#FFFFFF", None, mode))
            self.assertIsNone(harmony.color_hue("#808080", None, mode))
            self.assertIsNone(harmony.color_hue("#7A7B7A", None, mode))
        self.assertIsNotNone(harmony.color_hue("#C0392B", None, "pure"))
        self.assertIsNotNone(harmony.color_hue("#C0392B", None, "munsell"))

    def test_pure_hue_is_the_lab_angle(self):
        L, a, b = hex_to_lab("#336699")
        import math
        self.assertAlmostEqual(harmony.color_hue("#336699", None, "pure"), math.degrees(math.atan2(b, a)) % 360, places=3)

    def test_nearest_by_hue_and_two_sided_borrowing(self):
        pool = [{"number": str(i), "hue": h} for i, h in enumerate([10, 20, 30, 100, 200, 350])]
        near = harmony.nearest_by_hue(pool, 25, 3)
        self.assertEqual([p["hue"] for p in near], [20, 30, 10])
        cw = harmony.nearest_by_hue(pool, 25, 5, side="cw")
        self.assertTrue(all(harmony.hue_side(25, p["hue"]) == "cw" for p in cw))
        cw, ccw = harmony.two_sided(pool, 25, 3)
        self.assertEqual((len(cw), len(ccw)), (3, 3), "a thin side borrows leftovers from the other")
        self.assertEqual(len({p["number"] for p in cw + ccw}), 6)
        one_sided = [{"number": str(i), "hue": h} for i, h in enumerate([30, 40, 50, 60])]
        cw, ccw = harmony.two_sided(one_sided, 25, 3)
        self.assertEqual((len(cw), len(ccw)), (3, 1))
        other_way = [{"number": str(i), "hue": h} for i, h in enumerate([350, 340, 330, 320])]
        cw, ccw = harmony.two_sided(other_way, 25, 3)
        self.assertEqual((len(cw), len(ccw)), (1, 3))

    def test_mono_theoretical_moves_toward_white_and_black_in_lab(self):
        L, a, b = hex_to_lab("#336699")
        tint, shade = harmony.mono_theoretical("#336699", 40)
        self.assertAlmostEqual(tint["lab"]["L"], L + (100 - L) * 0.4, delta=0.6)
        self.assertAlmostEqual(shade["lab"]["L"], L * 0.6, delta=0.6)
        self.assertIsNone(tint["wide"])
        L, a, b = hex_to_lab("#C0392B")
        tint, shade = harmony.mono_theoretical("#C0392B", 40)
        for card in (tint, shade):
            self.assertAlmostEqual(card["lab"]["a"], a * 0.6, delta=1.0)
            self.assertAlmostEqual(card["lab"]["b"], b * 0.6, delta=1.0)
        self.assertGreater(tint["lab"]["L"], L)
        self.assertLess(shade["lab"]["L"], L)
        tint, _ = harmony.mono_theoretical("#336699", 40, wide=lambda h, *labs: "color(p3 1 0 0)")
        self.assertEqual(tint["wide"], "color(p3 1 0 0)")


class MonochromaticSelectionTests(unittest.TestCase):
    @staticmethod
    def p(number, hue, L, C):
        return {"number": number, "hue": hue, "L": L, "C": C}

    def test_same_family_lighter_and_darker_nearest_to_the_theoretical_pair(self):
        origin = self.p("o", 100, 50, 30)
        pool = [self.p("light_near", 105, 70, 28), self.p("light_far", 100, 95, 5), self.p("dark_near", 95, 30, 28),
                self.p("dark_far", 100, 5, 5), self.p("other_hue", 160, 70, 30), self.p("edge", 115, 60, 30),
                self.p("just_outside", 116, 60, 30)]
        tint = {"lab": {"L": 70, "a": 28, "b": 0}}
        shade = {"lab": {"L": 30, "a": 28, "b": 0}}
        tints, shades = harmony.monochromatic(pool, origin, tint, shade)
        self.assertEqual([p["number"] for p in tints], ["light_near", "edge", "light_far"])
        self.assertEqual([p["number"] for p in shades], ["dark_near", "dark_far"])
        self.assertNotIn("other_hue", [p["number"] for p in tints + shades])
        self.assertNotIn("just_outside", [p["number"] for p in tints + shades], "15 degrees is the limit")


class ComputeTests(Base):
    def test_each_scheme_has_the_right_targets_and_three_matches(self):
        expected = {"split_complementary": [150, 210], "analogous": [-30, 30], "triadic": [120, 240],
                    "tetradic": [90, 180, 270], "rectangle": [60, 180, 240]}
        for scheme, offsets in expected.items():
            r = self.compute("1-9", scheme)
            self.assertEqual([t["offset"] for t in r["targets"]], offsets, scheme)
            hue = r["origin"]["hue"]
            for t in r["targets"]:
                self.assertAlmostEqual(t["angle"], round((hue + t["offset"]) % 360, 1), places=1)
                self.assertLessEqual(len(t["matches"]), 3)
                self.assertTrue(t["matches"])
            self.assertEqual(r["scheme"], scheme)
            self.assertEqual(r["hue_mode"], "pure")

    def test_matches_are_the_nearest_by_hue_of_the_same_brand_and_never_the_origin(self):
        r = self.compute("1-9", "triadic")
        for t in r["targets"]:
            dists = []
            for m in t["matches"]:
                row = self.sql("SELECT brand, hex_value FROM colors WHERE number = ?", m["number"])[0]
                self.assertEqual(row[0], BRAND)
                self.assertNotEqual(m["number"], "1-9")
                dists.append(harmony.circular_hue_distance(t["angle"], harmony.color_hue(row[1], None, "pure")))
            self.assertEqual(dists, sorted(dists))

    def test_complementary_gives_both_sides_around_one_target(self):
        r = self.compute("1-9", "complementary")
        t = r["targets"][0]
        self.assertEqual(t["offset"], 180)
        self.assertEqual(set(t["sides"]), {"cw", "ccw"})
        self.assertEqual(len(t["sides"]["cw"]) + len(t["sides"]["ccw"]), 6)

    def test_the_pool_follows_basic_only_and_excludes_near_neutrals(self):
        full = self.compute("1-9", "triadic")["pool_size"]
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-1', '1-2', '1-3', '1-12', '1-20')")
        basic = self.compute("1-9", "triadic", basic_only=True)["pool_size"]
        self.assertLess(basic, full)
        self.assertLessEqual(basic, 5)
        in_pool = self.sql("SELECT COUNT(*) FROM colors WHERE in_brand_library = 1 AND brand = ? AND number != '1-9'", BRAND)[0][0]
        self.assertLess(full, in_pool, "near-neutral colors are not in the pool")

    def test_munsell_mode_works_and_reports_its_mode(self):
        r = self.compute("1-3", "triadic", hue_mode="munsell")
        self.assertEqual(r["hue_mode"], "munsell")
        self.assertTrue(r["targets"][0]["matches"])

    def test_monochromatic(self):
        r = self.compute("1-9", "monochromatic", mono_percent=35.0)
        t = r["targets"][0]
        self.assertEqual((t["offset"], t["mono_percent"]), (0, 35.0))
        origin_L = r["origin"]["lab"]["L"]
        self.assertTrue(all(c["lab"]["L"] > origin_L - 0.01 for c in t["sides"]["tints"]))
        self.assertTrue(all(c["lab"]["L"] < origin_L + 0.01 for c in t["sides"]["shades"]))
        self.assertLessEqual(len(t["sides"]["tints"]), 3)
        for bad in (None, 0, 100, 150, -3):
            self.assertEqual(self.compute("1-9", "monochromatic", mono_percent=bad)["targets"][0]["mono_percent"], 35)
        self.assertEqual(self.compute("1-9", "monochromatic", mono_percent=99.0)["targets"][0]["mono_percent"], 99.0)

    def test_refusals(self):
        for args, text in [
            (dict(number="", scheme="triadic"), "missing color number"),
            (dict(number=None, scheme="triadic"), "missing color number"),
            (dict(number="1-9", scheme="triadic", hue_mode="weird"), "hue_mode must be"),
            (dict(number="1-9", scheme="bogus"), "unknown scheme 'bogus'"),
            (dict(number="99-99", scheme="triadic"), "no color numbered 99-99"),
            (dict(number="1-1", scheme="triadic"), "no usable hue"),
        ]:
            with self.assertRaisesRegex(harmony.HarmonyError, text):
                self.compute(**args)
        self.sql("UPDATE colors SET brand = NULL WHERE number = '1-9'")
        with self.assertRaisesRegex(harmony.HarmonyError, "no brand on file"):
            self.compute("1-9", "triadic")

    def test_a_card_has_lab_munsell_flags_and_a_wide_value_only_when_asked(self):
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number = '1-12'")
        r = self.compute("1-12", "triadic")
        self.assertTrue(r["origin"]["custom"])
        self.assertIsNone(r["origin"]["wide"])
        self.assertEqual(set(r["origin"]["lab"]), {"L", "a", "b"})
        r = self.compute("1-12", "triadic", wide=lambda hx, *labs: f"w:{hx}")
        self.assertEqual(r["origin"]["wide"], f"w:{r['origin']['hex']}")
        self.assertTrue(r["targets"][0]["matches"][0]["wide"].startswith("w:#"))
        self.assertTrue(r["targets"][0]["theoretical"]["wide"].startswith("w:#"))

class PickerTests(Base):
    def test_origin_choices_are_library_colors_of_the_brand_any_medium(self):
        self.sql("UPDATE colors SET in_brand_library = 0 WHERE number = '1-1'")
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-2', '1-9')")
        with self.conn() as conn:
            allc = harmony.origin_choices(conn, BRAND)
            self.assertTrue(allc and all(c["brand"] == BRAND for c in allc))
            self.assertNotIn("1-1", [c["number"] for c in allc])
            self.assertEqual({c["number"] for c in harmony.origin_choices(conn, BRAND, basic_only=True)}, {"1-2", "1-9"})
            found = harmony.origin_choices(conn, "golden heavy body", text="ULTRAMARINE")
            self.assertIn("Ultramarine Blue", [c["name"] for c in found])
            self.assertTrue(all("ultramarine" in c["name"].lower() for c in found))
            fam = allc[0]["family"]
            self.assertTrue(all(c["family"] == fam for c in harmony.origin_choices(conn, BRAND, family=fam.upper())))
            self.assertEqual(harmony.origin_choices(conn, "Nobody"), [])


class AddTheoreticalTests(Base):
    def add(self, hex_value="#336699", **kw):
        kw.setdefault("brand", BRAND)
        with self.conn() as conn:
            return harmony.add_theoretical(conn, hex_value, **kw)

    def test_adds_a_custom_color_in_the_library(self):
        res = self.add("336699", name_override="Harmony Blue", family_override="blues")
        row = self.sql("SELECT name, brand, family, hex_value, is_custom_mix, in_brand_library FROM colors WHERE number = ?", res["number"])[0]
        self.assertEqual(row, ("Harmony Blue", BRAND, "blues", "#336699", 1, 1))
        self.assertEqual(res["name"], "Harmony Blue")
        self.assertIn(("color_added", f"Harmony Blue ({BRAND})"), self.sql("SELECT event_type, label FROM activity_log"))

    def test_auto_name_and_family_when_blank_and_an_unknown_family_is_ignored(self):
        res = self.add("#336699", family_override="nonsense")
        row = self.sql("SELECT name, family FROM colors WHERE number = ?", res["number"])[0]
        from colorbench.core import mixing
        self.assertEqual(row, mixing.guess_name("#336699"))

    def test_the_same_name_and_hex_is_not_added_twice(self):
        first = self.add(name_override="Twin")
        count = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        again = self.add(name_override="  twin ")
        self.assertEqual(again["number"], first["number"])
        self.assertTrue(again["already_existed"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], count)

    def test_the_same_name_with_another_hex_is_a_duplicate(self):
        first = self.add(name_override="Twin")
        with self.assertRaises(harmony.DuplicateName) as cm:
            self.add("#445566", name_override="Twin")
        self.assertEqual((cm.exception.existing_number, cm.exception.proposed_name), (first["number"], "Twin"))
        self.assertIn("already exists for this brand", str(cm.exception))

    def test_bad_hex(self):
        for bad in ("", "zzz", "#12345", None):
            with self.assertRaisesRegex(harmony.HarmonyError, "valid hex color"):
                self.add(bad)

    def test_blank_brand_uses_the_working_brand(self):
        res = self.add(brand="", name_override="No Brand")
        self.assertEqual(self.sql("SELECT brand FROM colors WHERE number = ?", res["number"])[0][0],
                         self.sql("SELECT active_brand FROM settings")[0][0])

    def test_save_to_project_only_when_the_open_project_has_the_same_brand(self):
        self.sql("INSERT INTO projects (name, brand) VALUES ('Sunset', ?)", BRAND)
        pid = self.sql("SELECT id FROM projects")[0][0]
        self.sql("UPDATE settings SET active_project_id = ?", pid)
        res = self.add(name_override="In Project", save_to_project=True)
        self.assertEqual(res["added_to_project"], "Sunset")
        self.assertEqual(self.sql("SELECT color_number FROM project_colors"), [(res["number"],)])
        res2 = self.add("#112233", brand="Liquitex", name_override="Other Brand", save_to_project=True)
        self.assertIsNone(res2["added_to_project"])
        again = self.add(name_override="In Project", save_to_project=True)
        self.assertTrue(again["already_existed"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 1, "no second link")

    def test_an_existing_color_is_not_linked_to_a_project_of_another_brand(self):
        self.add(name_override="Late")
        self.sql("INSERT INTO projects (name, brand) VALUES ('Elsewhere', 'Liquitex')")
        self.sql("UPDATE settings SET active_project_id = (SELECT id FROM projects)")
        again = self.add(name_override="Late", save_to_project=True)
        self.assertIsNone(again["added_to_project"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 0)

    def test_an_existing_color_can_still_be_added_to_the_open_project(self):
        res = self.add(name_override="Late")
        self.sql("INSERT INTO projects (name, brand) VALUES ('Sunset', ?)", BRAND)
        self.sql("UPDATE settings SET active_project_id = (SELECT id FROM projects)")
        again = self.add(name_override="Late", save_to_project=True)
        self.assertEqual((again["number"], again["added_to_project"]), (res["number"], "Sunset"))


if __name__ == "__main__":
    unittest.main()
