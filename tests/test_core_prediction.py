# rev 1.3
"""colorbench.core.prediction and the solver's progress/cancel hooks (Qt migration step 4g)."""
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import solver
from colorbench.core import database, prediction, mixing
from fixture_db import fixture_db_path

BASIC = ["1-1", "1-2", "1-3", "1-9", "1-12", "1-20", "1-41", "1-60"]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        with closing(sqlite3.connect(self.db)) as c:
            c.executemany("UPDATE colors SET is_basic = 1 WHERE number = ?", [(n,) for n in BASIC])
            c.execute("UPDATE colors SET is_custom_mix = 1 WHERE number IN ('1-12', '1-20')")
            c.commit()
            self.oil = c.execute("SELECT number FROM colors WHERE medium='Oil' LIMIT 1").fetchone()[0]

    def conn(self):
        return database.connection(self.db)

    def suggest(self, target="#A3512F", **kw):
        kw.setdefault("medium", "Acrylic")
        kw.setdefault("brand", "Golden Heavy Body")
        kw.setdefault("basic_only", True)
        with self.conn() as conn:
            return prediction.suggest(conn, target, **kw)


class RuleTests(Base):
    def test_a_result_has_ingredients_summing_to_100_and_a_normalised_target(self):
        r = self.suggest("a3512f")
        self.assertEqual(r["target_hex"], "#A3512F")
        self.assertEqual(sum(i["percentage"] for i in r["ingredients"]), 100)
        self.assertLessEqual(len(r["ingredients"]), solver.MAX_INGREDIENTS)
        self.assertTrue(set(i["number"] for i in r["ingredients"]) <= set(BASIC))
        shares = [i["percentage"] for i in r["ingredients"]]
        self.assertEqual(shares, sorted(shares, reverse=True))
        self.assertRegex(r["achieved_hex"], r"^#[0-9A-F]{6}$")

    def test_bad_targets_are_refused_with_the_web_message(self):
        for bad in ("", "#12", "ZZZZZZ", None, "#1234567"):
            with self.assertRaisesRegex(prediction.PredictionError, "doesn't look like a 6-digit hex color"):
                self.suggest(bad)

    def test_ignore_custom_removes_custom_colors_from_the_pool(self):
        with self.conn() as conn:
            target = conn.execute("SELECT hex_value FROM colors WHERE number='1-12'").fetchone()[0]
        with_custom = self.suggest(target, ignore_custom=False)
        without = self.suggest(target, ignore_custom=True)
        self.assertIn("1-12", {i["number"] for i in with_custom["ingredients"]}, "the custom color is the obvious match")
        self.assertFalse(without["ingredients"] and {i["number"] for i in without["ingredients"]} & {"1-12", "1-20"})
        self.assertTrue(all(i["custom"] == (i["number"] in ("1-12", "1-20")) for i in with_custom["ingredients"]))

    def test_the_whole_library_is_searched_when_palette_only_is_off(self):
        r = self.suggest("#7A8F3C", basic_only=False)
        self.assertTrue(any(i["number"] not in BASIC for i in r["ingredients"]))

    def test_excluded_colors_are_never_used_and_excluding_everything_says_so(self):
        first = self.suggest()
        gone = [i["number"] for i in first["ingredients"]]
        again = self.suggest(excluded=gone)
        self.assertFalse(set(gone) & {i["number"] for i in again["ingredients"]})
        with self.assertRaisesRegex(prediction.PredictionError, "excluded every color left in your basic set"):
            self.suggest(excluded=BASIC)

    def test_locked_colors_are_always_in_the_recipe_even_outside_the_pool(self):
        outside = "1-100"
        self.assertNotIn(outside, BASIC)
        r = self.suggest(locked=[outside, "1-1"])
        nums = {i["number"] for i in r["ingredients"]}
        self.assertTrue({outside, "1-1"} <= nums)

    def test_lock_and_exclude_rules(self):
        with self.assertRaisesRegex(prediction.PredictionError, "both kept and excluded"):
            self.suggest(locked=["1-1"], excluded=["1-1"])
        with self.assertRaisesRegex(prediction.PredictionError, "lock at most 5 colors"):
            self.suggest(locked=BASIC[:6])
        with self.assertRaisesRegex(prediction.PredictionError, "locked colors couldn't be found"):
            self.suggest(locked=["99-999"])
        with self.assertRaisesRegex(prediction.PredictionError, "is Oil, but this search is for Acrylic"):
            self.suggest(locked=[self.oil])
        r = self.suggest(locked=[" 1-1 ", "1-1", ""])
        self.assertIn("1-1", {i["number"] for i in r["ingredients"]}, "blank and duplicate locks are ignored")

    def test_an_empty_pool_explains_itself(self):
        with self.assertRaisesRegex(prediction.PredictionError, "nothing in the library to search yet"):
            self.suggest(brand="Nobody", basic_only=False)
        with self.assertRaisesRegex(prediction.PredictionError, "nothing in the library to search yet"):
            self.suggest(brand="Nobody", basic_only=True)       # no Palette for it either, so the library was searched

    def test_medium_all_means_acrylic_and_oil_searches_oil(self):
        r = self.suggest(medium="all", basic_only=False)
        self.assertTrue(r["ingredients"])
        with self.conn() as conn:
            oil_brand = conn.execute("SELECT brand FROM colors WHERE medium='Oil' LIMIT 1").fetchone()[0]
        r = self.suggest(medium="Oil", brand=oil_brand, basic_only=False)
        with self.conn() as conn:
            media = {conn.execute("SELECT medium FROM colors WHERE number=?", (i["number"],)).fetchone()[0] for i in r["ingredients"]}
        self.assertEqual(media, {"Oil"})

    def test_a_verified_color_is_judged_by_its_measured_value(self):
        with closing(sqlite3.connect(self.db)) as c:
            h = c.execute("SELECT hex_value FROM colors WHERE number='1-9'").fetchone()[0]
            c.execute("UPDATE colors SET electronic_hex=?, measured_hex='#3A3868', verified_at='2026-01-01' WHERE number='1-9'", (h,))
            c.commit()
        r, sources = None, None
        with self.conn() as conn:
            r, sources = prediction.suggest(conn, "#353463", medium="Acrylic", brand="Golden Heavy Body",
                                            basic_only=True, return_sources=True)
        self.assertEqual(sources["1-9"]["hex_value"], "#3A3868")
        stored = [i for i in r["ingredients"] if i["number"] == "1-9"]
        if stored:
            self.assertEqual(stored[0]["hex"], "#3A3868", "the displayed value is the one that was searched")

    def test_match_tiers(self):
        self.assertEqual(prediction.match_tier(0)[0], "good")
        self.assertEqual(prediction.match_tier(2.0), ("good", "Close match"))
        self.assertEqual(prediction.match_tier(2.1), ("fair", "Fair match"))
        self.assertEqual(prediction.match_tier(5.0)[0], "fair")
        self.assertEqual(prediction.match_tier(5.1), ("rough", "Rough match"))


class ProgressAndCancelTests(Base):
    def test_progress_reports_every_start_and_cancel_stops_the_search(self):
        calls = []
        r = self.suggest(progress=lambda done, total: calls.append((done, total)))
        self.assertTrue(r["ingredients"])
        self.assertEqual(calls[0][0], 0)
        self.assertEqual([c[0] for c in calls], list(range(len(calls))))
        self.assertTrue(all(t == calls[0][1] for _, t in calls))
        seen = []
        with self.assertRaises(solver.SearchCancelled):
            self.suggest(progress=lambda d, t: seen.append(d), cancelled=lambda: len(seen) >= 3)
        self.assertEqual(len(seen), 3, "stopped before the next starting color")

    def test_without_callbacks_the_result_is_unchanged(self):
        plain = self.suggest()
        hooked = self.suggest(progress=lambda d, t: None, cancelled=lambda: False)
        self.assertEqual(plain, hooked)

    def test_cancelling_a_locked_search_is_honoured_too(self):
        with self.assertRaises(solver.SearchCancelled):
            self.suggest(locked=["1-1"], cancelled=lambda: True)


class EditTests(Base):
    COLOR = {"number": "1-99", "name": "New One", "brand": "B", "hex_value": "#123456", "is_custom_mix": 1}

    def recipe(self):
        return [{"number": "1-1", "name": "A", "brand": "B", "hex": "#FFFFFF", "percentage": 60, "custom": False, "extracted": False},
                {"number": "1-2", "name": "B", "brand": "B", "hex": "#000000", "percentage": 40, "custom": False, "extracted": False}]

    def test_substitute_keeps_the_percentage_and_adds_flags(self):
        out = prediction.substitute(self.recipe(), "1-2", self.COLOR)
        self.assertEqual([i["number"] for i in out], ["1-1", "1-99"])
        self.assertEqual(out[1]["percentage"], 40)
        self.assertEqual((out[1]["hex"], out[1]["custom"]), ("#123456", True))
        self.assertEqual(self.recipe()[1]["number"], "1-2", "the input is not changed")

    def test_add_puts_the_color_at_zero_and_refuses_duplicates_and_a_full_recipe(self):
        out = prediction.with_added(self.recipe(), self.COLOR)
        self.assertEqual((out[2]["number"], out[2]["percentage"]), ("1-99", 0))
        self.assertEqual(len(prediction.with_added(out, self.COLOR)), 3)
        full = [dict(self.recipe()[0], number=f"1-{i}") for i in range(5)]
        self.assertEqual(len(prediction.with_added(full, self.COLOR)), 5)

    def test_replacement_choices_follow_the_pool_and_skip_what_is_in_the_recipe(self):
        with self.conn() as conn:
            lib = prediction.replacement_choices(conn, "Acrylic", "Golden Heavy Body", False)
            basic = prediction.replacement_choices(conn, "Acrylic", "Golden Heavy Body", True, exclude_numbers=["1-1"])
        self.assertGreater(len(lib), 100)
        self.assertEqual({c["number"] for c in basic}, set(BASIC) - {"1-1", "1-12", "1-20"})

    def test_ignore_custom_keeps_custom_and_extracted_colors_out_of_the_picker(self):
        with self.conn() as conn:
            conn.execute("UPDATE colors SET is_extracted = 1 WHERE number = '1-2'")
            offered = {flag: {c["number"] for c in prediction.replacement_choices(
                conn, "Acrylic", "Golden Heavy Body", True, ignore_custom=flag)} for flag in (True, False)}
        self.assertEqual(offered[False] - offered[True], {"1-2", "1-12", "1-20"})

    def test_ignore_custom_drops_a_custom_or_extracted_color_that_was_kept(self):
        with self.conn() as conn:
            conn.execute("UPDATE colors SET is_extracted = 1 WHERE number = '1-2'")
            args = dict(target_hex="#A3512F", brand="Golden Heavy Body", basic_only=True, locked=["1-2", "1-12"])
            kept = prediction.suggest(conn, ignore_custom=False, **args)
            ignored = prediction.suggest(conn, ignore_custom=True, **args)
        self.assertLessEqual({"1-2", "1-12"}, {i["number"] for i in kept["ingredients"]})
        self.assertFalse({"1-2", "1-12"} & {i["number"] for i in ignored["ingredients"]})
        self.assertTrue(ignored["ingredients"])

    def test_slots_for_saving(self):
        self.assertEqual(prediction.slots_for_saving(self.recipe()), [("1-1", "60"), ("1-2", "40")])


if __name__ == "__main__":
    unittest.main()
