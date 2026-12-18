# rev 1.0
"""Tests for solver.py (Qt migration step 2e): vectorized search, percentages
that add up, honest delta E, duplicate tubes, and the locked-color rules."""
import math
import random
import shutil
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import solver
from colorbench.core import database, prediction
from color_guess import hex_to_lab
from fixture_db import fixture_db_path


def _rows(where="brand IN ('Liquitex Basics Acrylic','Golden Heavy Body','Liquitex Heavy Body')"):
    with closing(sqlite3.connect(fixture_db_path())) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(f"SELECT * FROM colors WHERE {where} ORDER BY number")]


ROWS = _rows()


def _random_hex(rnd):
    return "#%06X" % rnd.randrange(1 << 24)


class LineSearchEquivalenceTests(unittest.TestCase):
    """The numpy line search must agree with the scalar one it replaced."""

    def test_vector_minimum_equals_scalar_minimum(self):
        rnd = random.Random(11)
        for _ in range(150):
            a, b = rnd.sample(ROWS, 2)
            target = hex_to_lab(_random_hex(rnd))
            _, scalar_de, _ = solver._best_blend_ratio(a["hex_value"], b["hex_value"], target)
            vector = float(solver._best_blend_ratios(
                a["hex_value"], solver._latent_matrix([b["hex_value"]]), target)[0])
            at_zero = solver._ciede2000(target, hex_to_lab(a["hex_value"]))
            self.assertAlmostEqual(min(vector, at_zero), scalar_de, places=9)

    def test_array_lab_and_ciede_match_scalar(self):
        rnd = random.Random(5)
        import numpy as np
        rgb = np.array([[rnd.randrange(256) for _ in range(3)] for _ in range(300)])
        labs = solver._rgb_array_to_lab(rgb)
        target = hex_to_lab("#3A7BD5")
        des = solver._ciede2000_array(target, labs)
        for i in range(300):
            hx = "#%02X%02X%02X" % tuple(rgb[i])
            for got, want in zip(labs[i], hex_to_lab(hx)):
                self.assertAlmostEqual(float(got), want, places=9)
            self.assertAlmostEqual(float(des[i]), solver._ciede2000(target, hex_to_lab(hx)), places=9)

    def test_greys_and_extremes_are_handled(self):
        import numpy as np
        rgb = np.array([[0, 0, 0], [255, 255, 255], [128, 128, 128], [255, 0, 0], [0, 0, 255]])
        for target in ("#000000", "#FFFFFF", "#808080"):
            tl = hex_to_lab(target)
            des = solver._ciede2000_array(tl, solver._rgb_array_to_lab(rgb))
            for i in range(len(rgb)):
                hx = "#%02X%02X%02X" % tuple(rgb[i])
                self.assertAlmostEqual(float(des[i]), solver._ciede2000(tl, hex_to_lab(hx)), places=9, msg=(target, hx))


class PercentageTests(unittest.TestCase):
    def test_round_percentages_always_sum_to_100(self):
        rnd = random.Random(3)
        for _ in range(500):
            n = rnd.randint(1, 5)
            weights = [rnd.random() + 0.01 for _ in range(n)]
            pct = solver._round_percentages(weights)
            self.assertEqual(round(sum(pct), 1), 100.0, pct)
            self.assertTrue(all(abs(p * 10 - round(p * 10)) < 1e-9 for p in pct), "one decimal")

    def test_equal_thirds(self):
        self.assertEqual(sorted(solver._round_percentages([1, 1, 1]), reverse=True), [33.4, 33.3, 33.3])
        self.assertEqual(solver._round_percentages([1.0]), [100.0])
        self.assertEqual(solver._round_percentages([0.5, 0.5]), [50.0, 50.0])

    def test_the_reported_bug_a_search_summing_to_100_1(self):
        """Before: independent rounding gave 48.6 + 44.2 + 4.0 + 3.3 = 100.1."""
        rnd = random.Random(21)
        for _ in range(12):
            pool = rnd.sample(ROWS, 25)
            result = solver.find_best_recipe(_random_hex(rnd), pool)
            total = sum(i["percentage"] for i in result["ingredients"])
            self.assertEqual(round(total, 1), 100.0, result["ingredients"])


class HonestResultTests(unittest.TestCase):
    def test_reported_color_and_delta_e_describe_the_displayed_recipe(self):
        rnd = random.Random(33)
        for _ in range(10):
            pool = rnd.sample(ROWS, 20)
            target = _random_hex(rnd)
            result = solver.find_best_recipe(target, pool)
            hexes = [i["hex"] for i in result["ingredients"]]
            shown = [i["percentage"] / 100.0 for i in result["ingredients"]]
            self.assertEqual(result["achieved_hex"], solver._mix_hex(hexes, shown))
            self.assertAlmostEqual(result["delta_e"], round(solver.delta_e(target, result["achieved_hex"]), 1), places=1)

    def test_locked_recipe_is_honest_too(self):
        pool = ROWS[:30]
        result = solver.find_best_recipe_locked("#79B5D4", pool, [pool[0]])
        hexes = [i["hex"] for i in result["ingredients"]]
        shown = [i["percentage"] / 100.0 for i in result["ingredients"]]
        self.assertEqual(result["achieved_hex"], solver._mix_hex(hexes, shown))
        self.assertEqual(round(sum(i["percentage"] for i in result["ingredients"]), 1), 100.0)


class DuplicateTubeTests(unittest.TestCase):
    def test_two_tubes_with_the_same_hex_are_not_both_used(self):
        """Cerulean Blue Hue and Cerulean Blue are both #0F6DB6: one is enough."""
        blue = next(r for r in ROWS if r["hex_value"] == "#0F6DB6")
        twin = dict(blue, number="9-9", name="Twin Blue", brand="Other")
        white = next(r for r in ROWS if r["hex_value"] == "#FFFFFF")
        result = solver.find_best_recipe("#79B5D4", [blue, twin, white])
        hexes = [i["hex"] for i in result["ingredients"]]
        self.assertEqual(len(hexes), len(set(hexes)), result["ingredients"])
        self.assertIn(blue["number"], [i["number"] for i in result["ingredients"]],
                      "the first tube in pool order is the one kept")
        self.assertNotIn("9-9", [i["number"] for i in result["ingredients"]])

    def test_dedupe_keeps_first_in_order(self):
        a, b, c = ({"hex_value": h, "number": n} for h, n in (("#111111", 1), ("#111111", 2), ("#222222", 3)))
        self.assertEqual([x["number"] for x in solver._dedupe_by_hex([a, b, c])], [1, 3])


class SearchBehaviourTests(unittest.TestCase):
    def test_empty_and_single_color_pools(self):
        self.assertIsNone(solver.find_best_recipe("#79B5D4", []))
        single = solver.find_best_recipe("#79B5D4", ROWS[:1])
        self.assertEqual([i["percentage"] for i in single["ingredients"]], [100.0])

    def test_exact_target_in_pool_is_found(self):
        pool = ROWS[:40]
        result = solver.find_best_recipe(pool[7]["hex_value"], pool)
        self.assertEqual(result["delta_e"], 0.0)

    def test_locked_colors_are_always_present(self):
        pool = ROWS[:40]
        locked = [pool[3], pool[11]]
        result = solver.find_best_recipe_locked("#C0392B", pool, locked)
        numbers = {i["number"] for i in result["ingredients"]}
        self.assertTrue({pool[3]["number"], pool[11]["number"]} <= numbers)
        self.assertIsNone(solver.find_best_recipe_locked("#C0392B", pool, []))
        self.assertIsNone(solver.find_best_recipe_locked("#C0392B", pool, pool[:6]), "more than 5 locked")

    def test_search_is_deterministic(self):
        pool = ROWS[:30]
        self.assertEqual(solver.find_best_recipe("#2E8B57", pool), solver.find_best_recipe("#2E8B57", pool))

    def test_a_large_pool_finishes_in_reasonable_time(self):
        """Used to take minutes at library size (cost grows with the pool squared)."""
        pool = [r for r in _rows("brand LIKE 'Liquitex%' OR brand LIKE 'Golden%'")]
        pool = solver._dedupe_by_hex(pool)[:150]
        started = time.time()
        result = solver.find_best_recipe("#4A7BA7", pool)
        elapsed = time.time() - started
        self.assertIsNotNone(result)
        self.assertLess(elapsed, 60, f"150-color search took {elapsed:.1f}s")


class LockedMediumTests(unittest.TestCase):
    """Prediction: a locked color may come from another brand, never another medium."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db = Path(self.tmp.name) / "colorbench.db"
        shutil.copy2(fixture_db_path(), db)
        self.db = db
        with closing(sqlite3.connect(db)) as conn:
            self.oil = conn.execute("SELECT number, name FROM colors WHERE medium='Oil' LIMIT 1").fetchone()
            self.acrylic = conn.execute(
                "SELECT number FROM colors WHERE brand='Liquitex Basics Acrylic' LIMIT 2").fetchall()

    def _suggest(self, **extra):
        with database.connection(self.db) as conn:
            return prediction.suggest(conn, "#79B5D4", "Acrylic", "Liquitex Basics Acrylic", **extra)

    def test_locking_an_oil_color_in_an_acrylic_search_is_refused(self):
        with self.assertRaises(prediction.PredictionError) as ctx:
            self._suggest(locked=[self.oil[0]])
        self.assertIn("different media", str(ctx.exception))
        self.assertIn(self.oil[1], str(ctx.exception))

    def test_locking_an_acrylic_color_still_works(self):
        body = self._suggest(locked=[self.acrylic[0][0]])
        self.assertIn(self.acrylic[0][0], [i["number"] for i in body["ingredients"]])
        self.assertEqual(round(sum(i["percentage"] for i in body["ingredients"]), 1), 100.0)


if __name__ == "__main__":
    unittest.main()
