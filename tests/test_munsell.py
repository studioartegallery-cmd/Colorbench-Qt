# rev 1.0
"""Tests for color_guess.lab_to_munsell (Qt migration step 2c).

Before: about 5% of real colors (pure white, black, dark colors, bright
yellows, pure blue) returned None, and neutral greys got an invented hue.
"""
import re
import shutil
import sqlite3
import statistics
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from contextlib import closing, redirect_stdout
import io

from color_guess import hex_to_lab, hex_to_lch, lab_to_munsell, munsell_hue_angle, parse_munsell_value_chroma
from colorbench.core import database, harmony
from fixture_db import fixture_db_path


def munsell(hex_value):
    with redirect_stdout(io.StringIO()):
        return lab_to_munsell(*hex_to_lab(hex_value))


def _parse(notation):
    m = re.match(r"^\s*([\d.]+)\s*([A-Za-z]+)\s+([\d.]+)\s*/\s*([\d.]+)", notation or "")
    return (float(m.group(1)), m.group(2).upper(), float(m.group(3)), float(m.group(4))) if m else None


class MunsellEdgeCaseTests(unittest.TestCase):
    def test_neutrals_are_reported_as_neutral_not_as_a_hue(self):
        for hex_value, value in (("#808080", 5.3), ("#FAFAFA", 9.8), ("#1C1C1C", 1.0)):
            result = munsell(hex_value)
            self.assertTrue(result.startswith("N"), (hex_value, result))
            self.assertAlmostEqual(float(result[1:]), value, delta=0.15, msg=hex_value)
            self.assertIsNone(munsell_hue_angle(result), "a neutral has no hue angle")

    def test_pure_white_and_black(self):
        self.assertEqual(munsell("#FFFFFF"), "N10.0")
        self.assertEqual(munsell("#000000"), "N0.0")

    def test_very_dark_colors_get_a_notation(self):
        self.assertEqual(munsell("#0A0A0A"), "N0.3")
        # a dark chromatic color keeps its hue, with the real (sub-1) value
        with redirect_stdout(io.StringIO()):
            dark_blue = lab_to_munsell(5.0, 20.0, -30.0)
        value, chroma = parse_munsell_value_chroma(dark_blue)
        self.assertLess(value, 1.0)
        self.assertGreater(chroma, 0.0)
        self.assertEqual(_parse(dark_blue)[1], "PB")

    def test_colors_beyond_the_renotation_data_get_the_nearest_notation(self):
        blue = _parse(munsell("#0000FF"))
        self.assertEqual(blue[1], "PB")
        self.assertGreater(blue[3], 10)
        for hex_value in ("#FFFF00", "#FFF200", "#FFD300"):
            result = _parse(munsell(hex_value))
            self.assertIsNotNone(result, hex_value)
            self.assertEqual(result[1], "Y", hex_value)

    def test_never_none_across_the_lab_range(self):
        failures = []
        with redirect_stdout(io.StringIO()):
            for L in (0, 2, 10, 50, 99.5, 100):
                for a in (-80, 0, 80):
                    for b in (-80, 0, 80):
                        if lab_to_munsell(L, a, b) is None:
                            failures.append((L, a, b))
        self.assertEqual(failures, [])

    def test_invalid_input_returns_none_without_raising(self):
        for bad in ((float("nan"), 0, 0), (50, float("inf"), 0), ("x", 0, 0), (None, 0, 0)):
            self.assertIsNone(lab_to_munsell(*bad), bad)

    def test_out_of_range_lightness_is_clamped(self):
        self.assertEqual(lab_to_munsell(-5, 0, 0), "N0.0")
        self.assertEqual(lab_to_munsell(150, 0, 0), "N10.0")

    def test_result_is_cached_and_stable(self):
        first = lab_to_munsell(40.0, 30.0, 20.0)
        self.assertEqual(lab_to_munsell(40.0, 30.0, 20.0), first)
        self.assertEqual(lab_to_munsell(40.0004, 30.0, 20.0), first, "inputs are rounded to 3 decimals")


class MunsellAccuracyTests(unittest.TestCase):
    def test_agrees_with_golden_published_munsell(self):
        """Regression guard: the catalog stores Golden's own published Munsell
        values; ours must stay close to them (it was 0.60 / 6.5 deg before the
        Illuminant C fix, 0.40 / 4.7 deg after)."""
        with closing(sqlite3.connect(fixture_db_path())) as conn:
            rows = conn.execute(
                "SELECT hex_value, munsell FROM colors WHERE munsell IS NOT NULL AND munsell != '' "
                "ORDER BY number LIMIT 60").fetchall()
        d_value, d_chroma, d_hue = [], [], []
        for hex_value, published in rows:
            pub, mine = _parse(published), _parse(munsell(hex_value))
            if not pub or not mine:
                continue            # near-neutral: chroma below 0.5 reports as N
            d_value.append(abs(pub[2] - mine[2]))
            d_chroma.append(abs(pub[3] - mine[3]))
            a = munsell_hue_angle(f"{pub[0]}{pub[1]}")
            b = munsell_hue_angle(f"{mine[0]}{mine[1]}")
            d = abs(a - b)
            d_hue.append(min(d, 360 - d))
        self.assertGreater(len(d_value), 30)
        self.assertLess(statistics.median(d_value), 0.25)
        self.assertLess(statistics.median(d_chroma), 0.7)
        self.assertLess(statistics.median(d_hue), 8.0)

    def test_near_grey_published_colors_come_back_neutral(self):
        # catalog entries published with chroma <= 0.4 are greys, not hues
        self.assertTrue(munsell("#7D7D7D").startswith("N"))   # 'N5 Neutral Gray', published 4.8RP 5.1/0.0
        self.assertTrue(munsell("#F2F2F0").startswith("N"))   # Zinc White, published 3.5GY 9.5/0.1


class HarmonyWithNeutralOriginTests(unittest.TestCase):
    """A grey has no Munsell hue: Harmony must say so, not crash or invent one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db = Path(self.tmp.name) / "colorbench.db"
        shutil.copy2(fixture_db_path(), db)
        self.db = db
        with closing(sqlite3.connect(db)) as conn:
            self.grey = conn.execute(
                "SELECT number FROM colors WHERE name = 'Neutral Gray 5' AND brand LIKE 'Liquitex%' LIMIT 1").fetchone()
            rows = conn.execute(
                "SELECT number, hex_value FROM colors WHERE brand LIKE 'Liquitex%' ORDER BY number").fetchall()
        # a clearly chromatic color: first Liquitex entry with LCh chroma > 40
        self.blue = next(((n,) for n, h in rows if hex_to_lch(h)[1] > 40), None)

    def test_neutral_origin_gets_a_clear_message_in_munsell_mode(self):
        self.assertIsNotNone(self.grey, "fixture should contain Liquitex Neutral Gray 5")
        with database.connection(self.db) as conn, self.assertRaises(harmony.HarmonyError) as ctx:
            harmony.compute(conn, self.grey[0], "complementary", "munsell")
        self.assertIn("no usable hue", str(ctx.exception))

    def test_chromatic_origin_still_works_in_munsell_mode(self):
        self.assertIsNotNone(self.blue, "fixture should contain a clearly chromatic Liquitex color")
        with database.connection(self.db) as conn:
            result = harmony.compute(conn, self.blue[0], "complementary", "munsell")
        self.assertEqual(result["hue_mode"], "munsell")


if __name__ == "__main__":
    unittest.main()
