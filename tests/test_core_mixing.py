# rev 1.1
"""colorbench.core.mixing and core.projects (Qt migration step 4f), with parity against the web routes."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import database, mixing, projects, settings as core_settings
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        with closing(sqlite3.connect(self.db)) as c:
            self.nums = [r[0] for r in c.execute(
                "SELECT number FROM colors WHERE brand='Golden Heavy Body' ORDER BY rowid LIMIT 12")]
            self.white = c.execute("SELECT number FROM colors WHERE name='Zinc White'").fetchone()[0]
            self.blue = c.execute("SELECT number FROM colors WHERE name='Ultramarine Blue'").fetchone()[0]
            self.yellow = c.execute("SELECT number FROM colors WHERE brand='Golden Heavy Body' AND name LIKE 'Cadmium Yellow%' LIMIT 1").fetchone()[0]
            self.red = c.execute("SELECT number FROM colors WHERE brand='Golden Heavy Body' AND name LIKE 'Cadmium Red%' LIMIT 1").fetchone()[0]
            self.oil = c.execute("SELECT number FROM colors WHERE medium='Oil' LIMIT 1").fetchone()[0]

    def conn(self):
        return database.connection(self.db)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            return c.execute(q, a).fetchall()

    def form(self, slots, medium="Acrylic", **extra):
        data = {"page_medium": medium, "page_brand": "Golden Heavy Body"}
        for i, (n, p) in enumerate(slots, start=1):
            data[f"slot{i}_num"], data[f"slot{i}_pct"] = n, p
        data.update(extra)
        return data


class MixingRuleTests(Base):
    def test_mixing_white_into_blue_lightens_it_and_total_percentage_is_irrelevant(self):
        a = mixing.compute_mix([{"hex": "#0000FF", "percentage": 50}, {"hex": "#FFFFFF", "percentage": 50}])
        b = mixing.compute_mix([{"hex": "#0000FF", "percentage": 5}, {"hex": "#FFFFFF", "percentage": 5}])
        c = mixing.compute_mix([{"hex": "#0000FF", "percentage": 170}, {"hex": "#FFFFFF", "percentage": 170}])
        self.assertEqual(a, b)
        self.assertEqual(a, c)
        self.assertNotEqual(a, "#0000FF")
        with self.assertRaises(ValueError):
            mixing.compute_mix([{"hex": "#0000FF", "percentage": 0}])

    def test_mix_hex_is_what_gets_mixed_when_present(self):
        plain = mixing.compute_mix([{"hex": "#FF0000", "percentage": 1}])
        shifted = mixing.compute_mix([{"hex": "#FF0000", "mix_hex": "#00FF00", "percentage": 1}])
        self.assertNotEqual(plain, shifted)

    def test_slots_skip_blank_zero_and_unreadable_and_return_the_medium(self):
        with self.conn() as conn:
            ing, medium = mixing.slots_to_ingredients(conn, [
                (self.white, "10"), ("", "50"), (self.blue, "0"), (self.blue, ""), (self.blue, "abc"),
                (self.blue, "nan")], "")
        self.assertEqual([i["number"] for i in ing], [self.white])
        self.assertEqual(medium, "Acrylic")
        self.assertEqual(ing[0]["percentage"], 10.0)
        self.assertEqual(ing[0]["hex"], ing[0]["mix_hex"], "no calibration without measured colors")

    def test_unknown_number_and_wrong_medium_are_refused_with_the_web_messages(self):
        with self.conn() as conn:
            with self.assertRaisesRegex(mixing.MixError, r"^no color numbered 99-999 in the library$"):
                mixing.slots_to_ingredients(conn, [("99-999", "10")], "Acrylic")
            with self.assertRaisesRegex(mixing.MixError, r"is Oil, not Acrylic -- can't mix different media together"):
                mixing.slots_to_ingredients(conn, [(self.oil, "10")], "Acrylic")
            ing, medium = mixing.slots_to_ingredients(conn, [(self.oil, "10")], "Oil")
            self.assertEqual(medium, "Oil")
            self.assertEqual(mixing.resolve_medium("ALL"), "Acrylic")
            self.assertEqual(mixing.resolve_medium(None), "Acrylic")

    def test_a_null_medium_counts_as_acrylic(self):
        with self.conn() as conn:
            conn.execute("UPDATE colors SET medium = NULL WHERE number = ?", (self.white,))
            ing, _ = mixing.slots_to_ingredients(conn, [(self.white, "1")], "Acrylic")
        self.assertEqual(len(ing), 1)

    def test_only_five_slots_are_read(self):
        with self.conn() as conn:
            ing, _ = mixing.slots_to_ingredients(conn, [(self.white, "1")] * 7, "Acrylic")
        self.assertEqual(len(ing), 5)

    def test_verified_colors_mix_their_measured_value_and_unverified_ones_get_the_estimate(self):
        with self.conn() as conn:
            row = conn.execute("SELECT * FROM colors WHERE number = ?", (self.blue,)).fetchone()
            conn.execute("UPDATE colors SET electronic_hex = hex_value, measured_hex = '#3A3868', verified_at = '2026-01-01' "
                         "WHERE number = ?", (self.blue,))
            ing, _ = mixing.slots_to_ingredients(conn, [(self.blue, "1")], "Acrylic")
        self.assertEqual(ing[0]["hex"], row["hex_value"], "the displayed/stored value is untouched")
        self.assertEqual(ing[0]["mix_hex"], "#3A3868", "a pending reading within plausibility is mixed")

    def test_an_implausible_pending_reading_is_not_trusted(self):
        with self.conn() as conn:
            conn.execute("UPDATE colors SET electronic_hex = hex_value, measured_hex = '#FFFF00', verified_at = '2026-01-01' "
                         "WHERE number = ?", (self.blue,))
            ing, _ = mixing.slots_to_ingredients(conn, [(self.blue, "1")], "Acrylic")
            row = conn.execute("SELECT * FROM colors WHERE number = ?", (self.blue,)).fetchone()
        self.assertEqual(ing[0]["mix_hex"], row["hex_value"])
        self.assertEqual(mixing.effective_hex(row, check_plausible=False), "#FFFF00")

    def test_preview_returns_hex_name_family_and_ingredients(self):
        with self.conn() as conn:
            r = mixing.preview_mix(conn, [(self.white, "50"), (self.blue, "50")], "Acrylic")
        self.assertRegex(r["hex"], r"^#[0-9A-F]{6}$")
        self.assertTrue(r["name"])
        self.assertIn(r["family"], {"blues", "greys", "whites", "violets", "greens"})
        self.assertEqual([i["number"] for i in r["ingredients"]], [self.white, self.blue])
        with self.conn() as conn:
            with self.assertRaisesRegex(mixing.MixError, "No slots filled in -- nothing to mix."):
                mixing.preview_mix(conn, [("", "")], "Acrylic")

    def test_mud_check_flags_complements_and_stays_quiet_when_there_is_nothing_to_check(self):
        with self.conn() as conn:
            self.assertIsNone(mixing.mud_check(conn, [("", "")], "Acrylic"))
            self.assertIsNone(mixing.mud_check(conn, [("99-999", "5")], "Acrylic"))
            clean = mixing.mud_check(conn, [(self.blue, "100")], "Acrylic")
            muddy = mixing.mud_check(conn, [("1-3", "50"), (self.blue, "50")], "Acrylic")
        self.assertEqual(clean["level"], "none")
        self.assertIsNone(clean["message"])
        self.assertEqual(muddy["level"], "strong")
        self.assertIn("Yellow Ochre and Ultramarine Blue sit nearly opposite", muddy["message"])

    def test_assess_mud_thresholds_and_the_named_pair(self):
        ings = [{"name": "A", "hex": "#FF0000", "percentage": 50}, {"name": "B", "hex": "#00AEEF", "percentage": 50}]
        strong = mixing.assess_mud(ings, "#808080")
        self.assertEqual(strong["level"], "strong")
        self.assertIn("A and B sit nearly opposite", strong["message"])
        self.assertEqual(mixing.assess_mud(ings, "#FF0000")["level"], "none")
        self.assertEqual(mixing.assess_mud([], "#A08C70")["level"], "caution")
        self.assertIsNone(mixing.detect_complementary_pair([{"name": "A", "hex": "#FF0000", "percentage": 90},
                                                            {"name": "B", "hex": "#00AEEF", "percentage": 5}]),
                          "proportions too lopsided")


class SaveTests(Base):
    def save(self, slots, **kw):
        with self.conn() as conn:
            return mixing.save_mix(conn, slots, "Acrylic", "Golden Heavy Body", **kw)

    def test_save_creates_a_custom_color_a_frozen_recipe_log_entries_and_a_palette_place(self):
        res = self.save([(self.white, "50"), (self.blue, "50")])
        row = self.sql("SELECT name, brand, family, medium, is_custom_mix, in_brand_library, is_basic, hex_value FROM colors WHERE number = ?",
                       res["number"])[0]
        self.assertEqual(row[1:7], ("Golden Heavy Body", row[2], "Acrylic", 1, 1, 1))
        self.assertEqual(row[7], res["hex"])
        recipe = self.sql("SELECT ingredients_json, target_hex, delta_e FROM recipes WHERE color_number = ?", res["number"])[0]
        saved = json.loads(recipe[0])
        self.assertEqual([i["number"] for i in saved], [self.white, self.blue])
        self.assertTrue(all("mix_hex" in i and "wide" not in i for i in saved))
        self.assertIsNone(recipe[1])
        kinds = [r[0] for r in self.sql("SELECT event_type FROM activity_log ORDER BY id")]
        self.assertEqual(kinds, ["color_added", "mix_saved"])
        self.assertTrue(res["added_to_basic"])
        self.assertIsNone(res["added_to_project"])

    def test_names_never_collide_within_a_brand(self):
        first = self.save([(self.white, "50"), (self.blue, "50")], name_override="My Blue")
        second = self.save([(self.white, "50"), (self.blue, "50")], name_override="  my blue ")
        third = self.save([(self.white, "50"), (self.blue, "50")], name_override="My Blue")
        self.assertEqual((first["name"], second["name"], third["name"]), ("My Blue", "my blue 2", "My Blue 3"))

    def test_family_override_only_if_it_is_a_real_family(self):
        ok = self.save([(self.white, "50"), (self.blue, "50")], family_override="Reds ")
        bad = self.save([(self.white, "50"), (self.blue, "50")], family_override="bogus", name_override="Other")
        self.assertEqual(self.sql("SELECT family FROM colors WHERE number=?", ok["number"])[0][0], "reds")
        self.assertNotEqual(self.sql("SELECT family FROM colors WHERE number=?", bad["number"])[0][0], "bogus")

    def test_target_hex_records_achieved_and_delta_e(self):
        res = self.save([(self.white, "50"), (self.blue, "50")], target_hex="#336699")
        t, a, d = self.sql("SELECT target_hex, achieved_hex, delta_e FROM recipes WHERE color_number=?", res["number"])[0]
        self.assertEqual((t, a), ("#336699", res["hex"]))
        self.assertGreater(d, 0)

    def test_a_full_palette_still_saves_the_color(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET max_basic_colors = 1")
            c.execute("UPDATE colors SET is_basic = 1 WHERE number = ?", (self.white,))
            c.commit()
        res = self.save([(self.white, "50"), (self.blue, "50")])
        self.assertFalse(res["added_to_basic"])
        self.assertEqual(self.sql("SELECT is_basic FROM colors WHERE number=?", res["number"])[0][0] or 0, 0)

    def test_save_to_project_only_when_open_and_same_brand(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO projects (id, name, brand, notes) VALUES (1, 'Harbour', 'Golden Heavy Body', ''), (2, 'Other', 'Liquitex Heavy Body', '')")
            c.commit()
        slots = [(self.white, "50"), (self.blue, "50")]
        none_open = self.save(slots, save_to_project=True, name_override="A")
        self.assertIsNone(none_open["added_to_project"])
        with self.conn() as conn:
            projects.set_active_project(conn, 1)
        yes = self.save(slots, save_to_project=True, name_override="B")
        no = self.save(slots, save_to_project=False, name_override="C")
        self.assertEqual(yes["added_to_project"], "Harbour")
        self.assertIsNone(no["added_to_project"])
        self.assertEqual([r[0] for r in self.sql("SELECT color_number FROM project_colors")], [yes["number"]])
        self.assertIn("color_added_to_project", [r[0] for r in self.sql("SELECT event_type FROM activity_log")])
        with self.conn() as conn:
            projects.set_active_project(conn, 2)
        other = self.save(slots, save_to_project=True, name_override="D")
        self.assertIsNone(other["added_to_project"], "a project of another brand is never attached to")

    def test_nothing_to_save_and_bad_slots_raise(self):
        with self.conn() as conn:
            with self.assertRaisesRegex(mixing.MixError, "No slots filled in -- nothing to save."):
                mixing.save_mix(conn, [("", "")], "Acrylic", "Golden Heavy Body")
            with self.assertRaisesRegex(mixing.MixError, "no color numbered"):
                mixing.save_mix(conn, [("77-77", "5")], "Acrylic", "Golden Heavy Body")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes")[0][0], 0)

    def test_attaching_a_recipe_to_an_existing_color_creates_no_color(self):
        with self.conn() as conn:
            ing, medium = mixing.slots_to_ingredients(conn, [(self.white, "50"), (self.blue, "50")], "Acrylic")
            before = conn.execute("SELECT COUNT(*) FROM colors").fetchone()[0]
            res = mixing.save_recipe_card(conn, ing, medium, "Golden Heavy Body", target_color_number=self.yellow, target_hex="#336699")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM colors").fetchone()[0], before)
            missing = mixing.save_recipe_card(conn, ing, medium, "Golden Heavy Body", target_color_number="99-99")
        self.assertEqual((res["ok"], res["number"], res["added_to_basic"]), (True, self.yellow, None))
        self.assertFalse(missing["ok"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number=?", self.yellow)[0][0], 1)


class ChoiceTests(Base):

    def test_family_stepping_list_is_in_library_number_order(self):
        with self.conn() as conn:
            lst = mixing.colors_by_family(conn, "blues", "Acrylic", "Golden Heavy Body")
        from colorbench.core.library import number_key
        keys = [number_key(c["number"]) for c in lst]
        self.assertEqual(keys, sorted(keys))
        self.assertGreater(len(lst), 5)

    def test_slot_choices_respect_medium_brand_pool_and_ignore_custom(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE colors SET is_basic = 1 WHERE number IN (?, ?)", (self.white, self.blue))
            c.execute("UPDATE colors SET is_custom_mix = 1 WHERE number = ?", (self.blue,))
            c.commit()
        with self.conn() as conn:
            allc = mixing.slot_choices(conn, "Acrylic", "Golden Heavy Body")
            basic = mixing.slot_choices(conn, "Acrylic", "Golden Heavy Body", basic_only=True)
            nocustom = mixing.slot_choices(conn, "Acrylic", "Golden Heavy Body", basic_only=True, ignore_custom=True)
            oil_brand = conn.execute("SELECT brand FROM colors WHERE medium='Oil' LIMIT 1").fetchone()[0]
            oil = mixing.slot_choices(conn, "Oil", oil_brand)
            wrong = mixing.slot_choices(conn, "Oil", "Golden Heavy Body")
            found = mixing.slot_choices(conn, "Acrylic", "Golden Heavy Body", text="ZINC")
        self.assertEqual({c["number"] for c in basic}, {self.white, self.blue})
        self.assertEqual([c["number"] for c in nocustom], [self.white])
        self.assertGreater(len(allc), 100)
        self.assertTrue(oil)
        self.assertEqual(wrong, [])
        self.assertTrue(found and all("zinc" in c["name"].lower() for c in found))
        fams = [(c["family"] or "") for c in allc]
        self.assertEqual(fams, sorted(fams), "ordered by family")


class ProjectsTests(Base):
    def test_active_project_resolves_and_a_deleted_one_is_cleared(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO projects (id, name, brand, notes) VALUES (1, 'P', 'Golden Heavy Body', '')")
            c.commit()
        with self.conn() as conn:
            self.assertIsNone(projects.active_project(conn))
            projects.set_active_project(conn, 1)
            self.assertEqual(projects.active_project(conn), {"id": 1, "name": "P", "brand": "Golden Heavy Body"})
            conn.execute("DELETE FROM projects")
            self.assertIsNone(projects.active_project(conn))
            self.assertIsNone(conn.execute("SELECT active_project_id FROM settings").fetchone()[0], "the stale id is cleared")

if __name__ == "__main__":
    unittest.main()
