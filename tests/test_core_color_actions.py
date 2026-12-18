# rev 1.1
"""core.color_actions: swatch-view record, family position, project choices, Save Image name."""
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import color_actions as ca, database
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def conn(self):
        cm = database.connection(self.db)
        c = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        return c

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall(); c.commit(); return rows


class ViewRecordTests(Base):
    def test_gives_the_fields_the_swatch_view_shows(self):
        self.sql("UPDATE colors SET measured_hex = '#112233', verified_at = '2026-02-03T04:05:06' WHERE number = '1-1'")
        r = ca.view_record(self.conn(), "1-1")
        self.assertEqual((r["name"], r["brand"], r["measured_hex"], r["verified_at"]),
                         ("Zinc White", "Golden Heavy Body", "#112233", "2026-02-03T04:05:06"))
        self.assertTrue(r["hex_value"] and r["created_at"])

    def test_unknown_color_is_refused(self):
        with self.assertRaisesRegex(ca.ActionError, "no color numbered 99-99"):
            ca.view_record(self.conn(), "99-99")


class FamilyPositionTests(Base):
    def test_lists_the_family_of_this_brand_lightest_first_and_marks_the_selection(self):
        d = ca.family_position(self.conn(), "1-2")
        self.assertEqual((d["family"], d["brand"], d["medium"], d["selected_number"]),
                         ("yellows", "Golden Heavy Body", "Acrylic", "1-2"))
        expected = {r[0] for r in self.sql("SELECT number FROM colors WHERE family='yellows' AND brand='Golden Heavy Body' "
                                           "AND (medium='Acrylic' OR medium IS NULL)")}
        self.assertEqual({c["number"] for c in d["colors"]}, expected)
        self.assertIn("1-2", expected)
        lights = [c["lightness"] for c in d["colors"]]
        self.assertEqual(lights, sorted(lights, reverse=True))
        self.assertGreater(len(lights), 1)

    def test_lightness_is_the_lab_L_to_one_decimal(self):
        from color_guess import hex_to_lab
        for c in ca.family_position(self.conn(), "1-2")["colors"]:
            self.assertEqual(c["lightness"], round(hex_to_lab(c["hex"])[0], 1))
        self.assertTrue(any(c["lightness"] != round(c["lightness"]) for c in ca.family_position(self.conn(), "1-2")["colors"]))

    def test_other_brands_and_media_do_not_appear(self):
        brands = {c["brand"] for c in ca.family_position(self.conn(), "1-2")["colors"]}
        self.assertEqual(brands, {"Golden Heavy Body"})
        self.sql("UPDATE colors SET medium = 'Oil' WHERE number = '1-3'")
        numbers = [c["number"] for c in ca.family_position(self.conn(), "1-2")["colors"]]
        self.assertNotIn("1-3", numbers)
        self.sql("UPDATE colors SET medium = 'Oil', family = 'yellows' WHERE number = '2-1'")
        self.assertNotEqual(self.sql("SELECT brand FROM colors WHERE number = '2-1'"), [("Golden Heavy Body",)])
        oil = ca.family_position(self.conn(), "1-3")
        self.assertEqual(oil["medium"], "Oil")
        self.assertEqual([c["number"] for c in oil["colors"]], ["1-3"])

    def test_refusals(self):
        c = self.conn()
        with self.assertRaisesRegex(ca.ActionError, "no color numbered"):
            ca.family_position(c, "99-1")
        self.sql("UPDATE colors SET family = NULL WHERE number = '1-2'")
        with self.assertRaisesRegex(ca.ActionError, "no family"):
            ca.family_position(c, "1-2")
        self.sql("UPDATE colors SET brand = NULL WHERE number = '1-3'")
        with self.assertRaisesRegex(ca.ActionError, "no brand"):
            ca.family_position(c, "1-3")


class ProjectChoicesTests(Base):
    def setUp(self):
        super().setUp()
        self.sql("INSERT INTO projects (id, name, brand) VALUES (1, 'beta', 'Golden Heavy Body'), (2, 'Alpha', 'Golden Heavy Body'), "
                 "(3, 'Elsewhere', 'Liquitex Heavy Body')")
        self.sql("INSERT INTO project_colors (project_id, color_number, added_at) VALUES (1, '1-1', 't'), (1, '1-2', 't'), (2, '1-2', 't')")

    def test_lists_only_this_brand_by_name_with_counts_and_membership(self):
        d = ca.project_choices(self.conn(), "1-1")
        self.assertEqual(d["brand"], "Golden Heavy Body")
        self.assertEqual([(p["name"], p["color_count"], p["already_in"], p["is_open"]) for p in d["projects"]],
                         [("Alpha", 1, False, False), ("beta", 2, True, False)])

    def test_names_sort_without_regard_to_case(self):
        self.sql("INSERT INTO projects (id, name, brand) VALUES (10, 'apple', 'Golden Heavy Body'), (11, 'Banana', 'Golden Heavy Body')")
        names = [p["name"] for p in ca.project_choices(self.conn(), "1-1")["projects"]]
        self.assertEqual(names, ["Alpha", "apple", "Banana", "beta"])

    def test_the_open_project_is_flagged(self):
        self.sql("UPDATE settings SET active_project_id = 2")
        d = ca.project_choices(self.conn(), "1-2")
        self.assertEqual([(p["name"], p["is_open"], p["already_in"]) for p in d["projects"]],
                         [("Alpha", True, True), ("beta", False, True)])

    def test_refusals(self):
        with self.assertRaisesRegex(ca.ActionError, "no color numbered"):
            ca.project_choices(self.conn(), "99-1")
        self.sql("UPDATE colors SET brand = '' WHERE number = '1-3'")
        with self.assertRaisesRegex(ca.ActionError, "no brand"):
            ca.project_choices(self.conn(), "1-3")


class FilenameTests(unittest.TestCase):
    def test_name_is_sanitised_and_ends_in_png(self):
        self.assertEqual(ca.swatch_filename("1-1", "Zinc White"), "1-1 Zinc White.png")
        name = ca.swatch_filename("1-1", 'A/B: "C"')
        self.assertTrue(name.endswith(".png"))
        self.assertFalse(set('/:"') & set(name))


if __name__ == "__main__":
    unittest.main()
