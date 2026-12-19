# rev 1.2
"""colorbench.core.projects (Qt migration step 4l)."""
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import database, projects as P
from fixture_db import fixture_db_path

BRAND = "Golden Heavy Body"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.photos = Path(self.tmp.name) / "photos"
        self.photos.mkdir()

    def conn(self):
        return database.connection(self.db)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def make(self, name="Sunset", brand=BRAND):
        with self.conn() as conn:
            return P.create(conn, name, brand)["id"]

    def run_(self, fn, *a, **k):
        with self.conn() as conn:
            return fn(conn, *a, **k)

    def numbers(self, n=5, brand=BRAND):
        return [r[0] for r in self.sql("SELECT number FROM colors WHERE in_brand_library = 1 AND brand = ? ORDER BY number LIMIT ?", brand, n)]


class CreateRenameTests(Base):
    def test_create_trims_logs_and_returns_the_record(self):
        res = self.run_(P.create, "  Sunset  ", BRAND)
        self.assertEqual((res["name"], res["brand"], res["color_count"]), ("Sunset", BRAND, 0))
        self.assertEqual(self.sql("SELECT name, brand, created_at FROM projects WHERE id = ?", res["id"]),
                         [("Sunset", BRAND, res["created_at"])])
        self.assertIn(("project_created", f"Sunset ({BRAND})"), self.sql("SELECT event_type, label FROM activity_log"))

    def test_a_name_is_required(self):
        for bad in ("", "   ", None):
            with self.assertRaisesRegex(P.ProjectError, "A project needs a name."):
                self.run_(P.create, bad, BRAND)

    def test_names_are_unique_per_brand_ignoring_case_but_may_repeat_under_another_brand(self):
        self.make("Sunset")
        with self.assertRaisesRegex(P.ProjectError, f'"SUNSET" already exists for {BRAND}.'):
            self.run_(P.create, "SUNSET", BRAND)
        self.assertTrue(self.run_(P.create, "Sunset", "Liquitex")["id"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM projects")[0][0], 2)

    def test_rename(self):
        a, b = self.make("Sunset"), self.make("Harbor")
        self.assertEqual(self.run_(P.rename, b, " Harbor Two "), {"id": b, "name": "Harbor Two"})
        with self.assertRaisesRegex(P.ProjectError, '"sunset" already exists'):
            self.run_(P.rename, b, "sunset")
        self.assertEqual(self.run_(P.rename, a, "SUNSET")["name"], "SUNSET", "a project may change only its own capitalisation")
        with self.assertRaisesRegex(P.ProjectError, "needs a name"):
            self.run_(P.rename, a, " ")
        with self.assertRaisesRegex(P.ProjectError, P.GONE):
            self.run_(P.rename, 999, "X")
        other = self.run_(P.create, "Sunset", "Liquitex")["id"]
        self.assertEqual(self.run_(P.rename, other, "Harbor Two")["name"], "Harbor Two", "another brand's names do not clash")


class OpenCloseDeleteTests(Base):
    def test_open_and_close(self):
        a = self.make()
        res = self.run_(P.open_project, a)
        self.assertEqual(res, {"id": a, "name": "Sunset", "brand": BRAND})
        self.assertEqual(self.sql("SELECT active_project_id FROM settings")[0][0], a)
        self.assertTrue(self.run_(P.get, a)["is_open"])
        self.run_(P.close_project)
        self.assertIsNone(self.sql("SELECT active_project_id FROM settings")[0][0])
        self.assertFalse(self.run_(P.get, a)["is_open"])
        with self.assertRaisesRegex(P.ProjectError, P.GONE):
            self.run_(P.open_project, 999)

    def test_delete_removes_memberships_and_swatches_but_never_colors(self):
        a, b = self.make("Sunset"), self.make("Harbor")
        nums = self.numbers(3)
        for n in nums:
            self.run_(P.add_color, a, n)
        self.run_(P.add_color, b, nums[0])
        self.sql("INSERT INTO extraction_swatches (project_id, swatch_number, lab_l, lab_a, lab_b, hex_value, family, coverage_pct, nearest_json, created_at) "
                 "VALUES (?, 1, 50, 1, 1, '#808080', 'greys', 5, '[]', '2026-01-01T00:00:00')", a)
        colors_before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        res = self.run_(P.delete, a)
        self.assertFalse(res["was_active"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM projects WHERE id = ?", a)[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors WHERE project_id = ?", a)[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches")[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], colors_before)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors WHERE project_id = ?", b)[0][0], 1, "another project keeps its link")
        self.assertIn(("project_deleted", "Sunset"), self.sql("SELECT event_type, label FROM activity_log"))

    def test_deleting_the_open_project_closes_it(self):
        a = self.make()
        self.run_(P.open_project, a)
        self.assertTrue(self.run_(P.delete, a)["was_active"])
        self.assertIsNone(self.sql("SELECT active_project_id FROM settings")[0][0])

    def test_deleting_another_project_leaves_the_open_one_open(self):
        a, b = self.make("A"), self.make("B")
        self.run_(P.open_project, a)
        self.assertFalse(self.run_(P.delete, b)["was_active"])
        self.assertEqual(self.sql("SELECT active_project_id FROM settings")[0][0], a)

    def test_deleting_a_missing_project_is_quiet(self):
        res = self.run_(P.delete, 999)
        self.assertEqual(res, {"was_active": False, "source_image": None})
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log WHERE event_type = 'project_deleted'")[0][0], 0)

    def test_only_the_projects_own_source_image_is_removed(self):
        for name, removed in ((".extraction_source_{id}.png", True), ("holiday.png", False)):
            a = self.make(f"P {name}")
            name = name.format(id=a)
            (self.photos / name).write_bytes(b"x")
            self.sql("UPDATE projects SET extraction_source_image = ? WHERE id = ?", name, a)
            res = self.run_(P.delete, a)
            self.assertEqual(res["source_image"], name if removed else None)
            P.remove_source_image(res["source_image"], self.photos)
            self.assertEqual((self.photos / name).exists(), not removed, name)
        P.remove_source_image(None, self.photos)      # nothing to remove is fine
        P.remove_source_image(".extraction_source_9.png", self.photos)      # already gone is fine


class NotesTests(Base):
    def test_save_and_delete(self):
        a = self.make()
        self.assertEqual(self.run_(P.save_notes, a, "mix with  a little   white"), 5)
        self.assertEqual(self.run_(P.get, a)["notes"], "mix with  a little   white")
        self.run_(P.delete_notes, a)
        self.assertEqual(self.run_(P.get, a)["notes"], "")
        self.assertIsNone(self.sql("SELECT notes FROM projects WHERE id = ?", a)[0][0])

    def test_the_word_cap(self):
        a = self.make()
        self.assertEqual(self.run_(P.save_notes, a, "w " * 3000), 3000)
        with self.assertRaisesRegex(P.ProjectError, "That's 3001 words -- notes are capped at 3000."):
            self.run_(P.save_notes, a, "w " * 3001)
        self.assertEqual(self.sql("SELECT length(notes) FROM projects WHERE id = ?", a)[0][0], 6000, "the old notes stay")
        self.assertEqual(self.run_(P.save_notes, a, ""), 0)
        self.assertEqual((P.word_count(None), P.word_count("  a\tb\nc "), P.NOTES_MAX_WORDS), (0, 3, 3000))

    def test_notes_for_a_missing_project(self):
        with self.assertRaisesRegex(P.ProjectError, P.GONE):
            self.run_(P.save_notes, 999, "x")


class MembershipTests(Base):
    def test_add_remove_and_the_logs(self):
        a = self.make()
        n1, n2 = self.numbers(2)
        res = self.run_(P.add_color, a, n1)
        self.assertEqual(res, {"added": True, "already_in": False, "color_count": 1})
        res = self.run_(P.add_color, a, f" {n1} ")
        self.assertEqual(res, {"added": False, "already_in": True, "color_count": 1})
        self.run_(P.add_color, a, n2)
        events = [e for e in self.sql("SELECT event_type FROM activity_log") if e[0] == "color_added_to_project"]
        self.assertEqual(len(events), 2, "the repeat is not logged again")
        self.run_(P.remove_color, a, n1)
        self.assertEqual(self.sql("SELECT color_number FROM project_colors WHERE project_id = ?", a), [(n2,)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE number = ?", n1)[0][0], 1, "the color itself stays")
        self.run_(P.remove_color, a, n1)
        self.assertEqual(len([e for e in self.sql("SELECT event_type FROM activity_log") if e[0] == "color_removed_from_project"]), 1)

    def test_refusals(self):
        a = self.make()
        liquitex = self.sql("SELECT number FROM colors WHERE brand != ? LIMIT 1", BRAND)[0][0]
        for args, text in [((a, ""), "not a valid color number"), ((a, "99-99"), "No color numbered 99-99"),
                           ((999, self.numbers(1)[0]), P.GONE),
                           ((a, liquitex), f"belongs to .*, not {BRAND} -- a project can only hold colors from its own brand")]:
            with self.assertRaisesRegex(P.ProjectError, text):
                self.run_(P.add_color, *args)
        with self.assertRaisesRegex(P.ProjectError, "not a valid color number"):
            self.run_(P.remove_color, a, " ")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 0)

    def test_the_cards_carry_lab_munsell_flags_and_the_latest_recipe_tier(self):
        a = self.make()
        n1, n2, n3 = self.numbers(3)
        for n in (n1, n2, n3):
            self.run_(P.add_color, a, n)
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number = ?", n2)
        for n, de in ((n1, 9.0), (n1, 1.5), (n2, 3.0), (n3, 6.0)):
            self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, target_hex, achieved_hex, delta_e) VALUES (?, 't', '[]', '#000', '#000', ?)", n, de)
        cards = {c["number"]: c for c in self.run_(P.member_cards, a)}
        self.assertEqual(set(cards), {n1, n2, n3})
        self.assertEqual(cards[n1]["match_tier"], {"cls": "good", "label": "Close match"}, "the latest recipe counts")
        self.assertEqual(cards[n2]["match_tier"], {"cls": "fair", "label": "Fair match"})
        self.assertEqual(cards[n3]["match_tier"], {"cls": "rough", "label": "Rough match"})
        self.assertEqual((cards[n1]["delta_e"], cards[n2]["custom"], cards[n1]["custom"]), (1.5, True, False))
        self.assertEqual(set(cards[n1]["lab"]), {"L", "a", "b"})
        self.assertIsNone(cards[n1]["wide"])
        self.assertTrue(self.run_(P.member_cards, a, lambda hx, *labs: "w")[0]["wide"] == "w")
        self.sql("DELETE FROM recipes")
        self.assertTrue(all(c["match_tier"] is None and c["delta_e"] is None for c in self.run_(P.member_cards, a)))
        self.assertEqual(self.run_(P.member_cards, 999), [])

    def test_cards_are_ordered_by_when_they_were_added(self):
        a = self.make()
        n1, n2, n3 = self.numbers(3)
        for n, name in ((n1, "Aa"), (n2, "Bb"), (n3, "Cc")):        # alphabetical order differs from the added order
            self.sql("UPDATE colors SET name = ? WHERE number = ?", name, n)
        for n, when in ((n2, "2026-01-02"), (n3, "2026-01-01"), (n1, "2026-01-03")):
            self.run_(P.add_color, a, n)
            self.sql("UPDATE project_colors SET added_at = ? WHERE color_number = ?", when, n)
        self.assertEqual([c["number"] for c in self.run_(P.member_cards, a)], [n3, n2, n1])


class StatsTests(Base):
    def test_counts(self):
        a, b = self.make("A"), self.make("B")
        for n in self.numbers(3):
            self.run_(P.add_color, a, n)
        for i, added in enumerate((1, 0, 0), start=1):
            self.sql("INSERT INTO extraction_swatches (project_id, swatch_number, lab_l, lab_a, lab_b, hex_value, family, coverage_pct, nearest_json, added_to_library, created_at) "
                     "VALUES (?, ?, 50, 1, 1, '#808080', 'greys', 5, '[]', ?, 't')", a, i, added)
        self.sql("INSERT INTO shades_exports (start_number, end_number, start_name, end_name, created_at, project_id, steps_count) VALUES ('1-1','1-2','a','b','t',?,20)", a)
        self.assertEqual(self.run_(P.stats, a), {"colors": 3, "extracted": 3, "pending": 2, "shades": 1})
        self.assertEqual(self.run_(P.stats, b), {"colors": 0, "extracted": 0, "pending": 0, "shades": 0})
        self.assertEqual(len(self.run_(P.extraction_rows, a)), 3)


class AddableColorsTests(Base):
    def test_only_library_colors_of_the_projects_brand_not_already_in_it(self):
        a = self.make()
        member = self.numbers(1)[0]
        self.run_(P.add_color, a, member)
        out = self.run_(P.addable_colors, a)
        numbers = {c["number"] for c in out}
        self.assertNotIn(member, numbers)
        self.assertTrue(numbers)
        self.assertEqual({c["brand"] for c in out}, {BRAND})
        hidden = self.numbers(2)[1]
        self.sql("UPDATE colors SET in_brand_library = 0 WHERE number = ?", hidden)
        self.assertNotIn(hidden, {c["number"] for c in self.run_(P.addable_colors, a)})
        self.assertEqual(self.run_(P.addable_colors, 999), [])
        fams = [c["family"] for c in out]
        self.assertEqual(fams, sorted(fams), "grouped by family")

    def test_palette_ignore_custom_family_and_text(self):
        a = self.make()
        n1, n2, n3 = self.numbers(3)
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN (?, ?)", n1, n2)
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number = ?", n1)
        self.sql("UPDATE colors SET is_extracted = 1 WHERE number = ?", n2)
        self.assertEqual({c["number"] for c in self.run_(P.addable_colors, a, basic_only=True)}, {n1, n2})
        usable = {c["number"] for c in self.run_(P.addable_colors, a, basic_only=True, ignore_custom=True)}
        self.assertTrue(n3 in usable and n1 not in usable and n2 not in usable,
                        "the Palette holds nothing usable, so the whole library is offered")
        got = {c["number"]: c for c in self.run_(P.addable_colors, a)}
        self.assertTrue(got[n1]["custom"] and got[n2]["extracted"] and not got[n3]["custom"])
        self.assertNotIn(n1, {c["number"] for c in self.run_(P.addable_colors, a, ignore_custom=True)})
        fam = got[n3]["family"]
        self.assertTrue(all(c["family"] == fam for c in self.run_(P.addable_colors, a, family=fam.upper())))
        name = got[n3]["name"]
        self.assertIn(n3, {c["number"] for c in self.run_(P.addable_colors, a, text=name.upper())})
        self.assertIn(n3, {c["number"] for c in self.run_(P.addable_colors, a, text=n3)})
        self.assertEqual(self.run_(P.addable_colors, a, text="zzzzzz"), [])


if __name__ == "__main__":
    unittest.main()
