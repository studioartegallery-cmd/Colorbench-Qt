# rev 1.1
"""Tests for colorbench/core/calibration.py and its use through colorbench/core/mixing.py."""
import math
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from color_guess import hex_to_lab, hex_to_lch, lab_to_hex
from colorbench.core import calibration as cal, database, mixing
from fixture_db import fixture_db_path
from solver import delta_e


def de(lab1, lab2):
    return math.dist(lab1, lab2)


# Six yellows/oranges, all measured with the same fixed camera shift.
YELLOWS = [(80, 10, 70), (75, 20, 65), (85, 5, 75), (70, 25, 60), (78, 15, 68), (82, 8, 72)]
SHIFT = (-2.0, 1.5, 3.0)


def shifted(labs, shift=SHIFT):
    return [(lab, tuple(c + s for c, s in zip(lab, shift))) for lab in labs]


class ModelTests(unittest.TestCase):
    def test_inactive_below_the_minimum_and_a_no_op(self):
        model = cal.build_model(shifted(YELLOWS[:4]))
        self.assertFalse(model["active"])
        self.assertEqual(model["count"], 4)
        self.assertEqual(cal.correct_lab(model, (80, 10, 70)), (80, 10, 70))

    def test_inactive_with_no_samples(self):
        model = cal.build_model([])
        self.assertFalse(model["active"])
        self.assertEqual(model["offset"], (0.0, 0.0, 0.0))

    def test_samples_near_a_measured_color_are_corrected_strongly(self):
        model = cal.build_model(shifted(YELLOWS))
        self.assertTrue(model["active"])
        lab = (79, 12, 69)                       # inside the yellow cluster
        corrected = cal.correct_lab(model, lab)
        full = tuple(c + s for c, s in zip(lab, SHIFT))
        self.assertLess(de(corrected, full), 0.6, "within ~85% of the real shift")
        self.assertGreater(de(corrected, lab), 3.0)

    def test_colors_far_from_every_measurement_are_left_alone(self):
        """The reported bug: yellows used to turn white pink and greys warm."""
        model = cal.build_model(shifted(YELLOWS))
        for name, lab in (("white", (100, 0, 0)), ("mid grey", (53.6, 0, 0)), ("black", (0, 0, 0)),
                          ("blue", (32, 79, -108)), ("green", (88, -86, 83))):
            self.assertLess(de(cal.correct_lab(model, lab), lab), 0.5, name)

    def test_a_global_shift_measured_everywhere_corrects_everywhere(self):
        spread = [(95, 0, 2), (60, 0, 0), (30, 0, 0), (50, 50, 30), (70, -40, 30), (40, 20, -50), (80, 10, 70)]
        model = cal.build_model(shifted(spread))
        for lab in ((100, 0, 0), (55, 0, 0), (45, 25, -45)):
            corrected = cal.correct_lab(model, lab)
            real = tuple(c + s for c, s in zip(lab, SHIFT))
            self.assertLess(de(corrected, real), de(lab, real) * 0.5, lab)

    def test_one_bad_reading_is_rejected_not_averaged(self):
        """A Yellow Oxide that 'measured' like Primary Yellow must not pull everything."""
        bad = ((60, 20, 35), (90, 0, 90))        # catalog brown, 'measured' bright yellow
        model = cal.build_model(shifted(YELLOWS) + [bad])
        self.assertEqual((model["count"], model["rejected"]), (6, 1))
        clean = cal.build_model(shifted(YELLOWS))
        lab = (79, 12, 69)
        self.assertLess(de(cal.correct_lab(model, lab), cal.correct_lab(clean, lab)), 0.05)

    def test_noisy_but_honest_samples_are_kept(self):
        noise = [(0.4, -0.3, 0.5), (-0.5, 0.4, -0.3), (0.3, 0.3, 0.4), (-0.4, -0.5, 0.3), (0.2, -0.2, -0.4), (0.5, 0.1, 0.2)]
        samples = [(lab, tuple(c + s + n for c, s, n in zip(lab, SHIFT, nz))) for lab, nz in zip(YELLOWS, noise)]
        model = cal.build_model(samples)
        self.assertEqual((model["count"], model["rejected"]), (6, 0))

    def test_order_of_samples_does_not_matter(self):
        samples = shifted(YELLOWS)
        a = cal.correct_lab(cal.build_model(samples), (79, 12, 69))
        b = cal.correct_lab(cal.build_model(list(reversed(samples))), (79, 12, 69))
        self.assertEqual(a, b)

    def test_non_finite_samples_and_inputs_are_ignored(self):
        junk = [((float("nan"), 0, 0), (1, 1, 1)), ((50, 0, 0), (float("inf"), 0, 0))]
        model = cal.build_model(shifted(YELLOWS) + junk)
        self.assertEqual((model["count"], model["rejected"]), (6, 2))
        self.assertEqual(cal.local_correction(model, (float("nan"), 0, 0)), (0.0, 0.0, 0.0))

    def test_a_lone_sample_counts_for_less_than_several(self):
        one = cal.build_model(shifted(YELLOWS[:1]))
        one["active"] = True                     # force it, to look at the shrinkage alone
        several = cal.build_model(shifted(YELLOWS))
        lab = YELLOWS[0]
        self.assertLess(math.hypot(*cal.local_correction(one, lab)),
                        math.hypot(*cal.local_correction(several, lab)))

    def test_display_offset_keeps_the_old_sign_convention(self):
        model = cal.build_model(shifted(YELLOWS))
        self.assertEqual(tuple(round(v, 6) for v in model["offset"]), (2.0, -1.5, -3.0))


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "colorbench.db"
        shutil.copy2(fixture_db_path(), self.db)

    def connect(self):
        cm = database.connection(self.db)
        conn = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        return conn

    def model(self):
        return mixing.calibration_model(self.connect())

    def _verify(self, count=6, saved=True):
        """Mark `count` Golden Heavy Body colors verified with the fixed shift."""
        conn = self.connect()
        rows = conn.execute(
            "SELECT number, hex_value FROM colors WHERE brand='Golden Heavy Body' AND family IN ('yellows','oranges') "
            "ORDER BY CAST(substr(number, instr(number,'-')+1) AS INTEGER)").fetchall()
        # saturated yellows/oranges: the typical set someone measures first
        numbers = [r["number"] for r in rows if hex_to_lch(r["hex_value"])[1] > 40][:count]
        self.assertEqual(len(numbers), count)
        for number in numbers:
            original = conn.execute("SELECT hex_value FROM colors WHERE number=?", (number,)).fetchone()[0]
            lab = hex_to_lab(original)
            measured = lab_to_hex(*(c + s for c, s in zip(lab, SHIFT)))
            conn.execute(
                "UPDATE colors SET electronic_hex=?, electronic_lab_l=?, electronic_lab_a=?, electronic_lab_b=?, "
                "measured_hex=?, hex_value=?, verified_at='2026-01-01' WHERE number=?",
                (original, *lab, measured, measured if saved else original, number))
        conn.commit()
        return numbers

    def test_white_and_greys_are_not_warmed_by_yellow_measurements(self):
        self._verify()
        info = self.model()
        self.assertTrue(info["active"])
        for hex_value in ("#FFFFFF", "#808080", "#000000", "#0000FF"):
            self.assertLess(delta_e(hex_value, mixing.apply_calibration(hex_value, info)), 1.0, hex_value)

    def test_unsaved_measurement_still_counts_as_the_measured_value(self):
        numbers = self._verify(saved=False)
        info = self.model()
        self.assertEqual(info["count"], 6, "measured-but-not-yet-Saved colors are real samples")
        conn = self.connect()
        row = conn.execute("SELECT * FROM colors WHERE number=?", (numbers[0],)).fetchone()
        self.assertEqual(mixing.effective_hex(row), row["measured_hex"])
        self.assertNotEqual(mixing.effective_hex(row), row["hex_value"])

    def test_implausible_pending_reading_is_not_mixed_with_but_still_a_sample(self):
        """Yellow Oxide (brown) whose reading equals Primary Yellow, never Saved."""
        conn = self.connect()
        conn.execute("UPDATE colors SET electronic_hex=hex_value, measured_hex='#FFD300', "
                     "verified_at='2026-01-01' WHERE number='1-2'")
        conn.commit()
        row = conn.execute("SELECT * FROM colors WHERE number='1-2'").fetchone()
        self.assertEqual(mixing.effective_hex(row), row["hex_value"], "keeps the catalog value for mixing")
        self.assertEqual(mixing.effective_hex(row, check_plausible=False), "#FFD300",
                         "the calibration model still sees it, so outlier rejection can drop it")

    def test_saved_or_hand_trimmed_value_wins(self):
        numbers = self._verify(saved=True)
        conn = self.connect()
        conn.execute("UPDATE colors SET hex_value='#123456' WHERE number=?", (numbers[0],))
        row = conn.execute("SELECT * FROM colors WHERE number=?", (numbers[0],)).fetchone()
        self.assertEqual(mixing.effective_hex(row), "#123456")

    def _own_colors_read_as_green(self, expected, how_many=2):
        """Custom colors whose expected value was `expected` and which measured green."""
        conn = self.connect()
        numbers = [r["number"] for r in conn.execute(
            "SELECT number FROM colors WHERE brand='Golden Heavy Body' AND family='reds' LIMIT ?", (how_many,))]
        for number in numbers:
            conn.execute("UPDATE colors SET is_custom_mix=1, electronic_hex=?, electronic_lab_l=?, electronic_lab_a=?, "
                         "electronic_lab_b=?, measured_hex='#0F6E5A', hex_value='#0F6E5A', verified_at='2026-01-01' "
                         "WHERE number=?", (expected, *hex_to_lab(expected), number))
        conn.commit()

    def test_ignore_custom_colors_decides_whether_your_own_colors_count(self):
        self._verify()
        self._own_colors_read_as_green("#909090")
        conn = self.connect()
        self.assertEqual(mixing.calibration_model(conn, ignore_custom=True)["count"], 6)
        self.assertEqual(mixing.calibration_model(conn, ignore_custom=False)["count"]
                         + mixing.calibration_model(conn, ignore_custom=False)["rejected"], 8)

    def test_two_readings_against_the_placeholder_grey_never_turn_grey_into_green(self):
        self._verify()
        self._own_colors_read_as_green("#808080")
        conn = self.connect()
        for ignore_custom in (True, False):
            model = mixing.calibration_model(conn, ignore_custom)
            self.assertLess(delta_e("#7B7C7F", mixing.apply_calibration("#7B7C7F", model)), 1.0, ignore_custom)

    def test_the_setting_reaches_the_mixed_values(self):
        self._verify()
        self._own_colors_read_as_green("#909090", how_many=8)     # enough to outvote the yellows' outlier test
        conn = self.connect()
        grey = conn.execute("SELECT number FROM colors WHERE brand='Golden Heavy Body' AND family='greys' "
                            "AND verified_at IS NULL ORDER BY abs(lab_l - 59) LIMIT 1").fetchone()[0]
        mixed = {flag: mixing.slots_to_ingredients(conn, [(grey, "1")], "Acrylic", ignore_custom=flag)[0][0]["mix_hex"]
                 for flag in (True, False)}
        self.assertNotEqual(mixed[True], mixed[False])

    def test_unverified_color_uses_hex_value(self):
        conn = self.connect()
        row = conn.execute("SELECT * FROM colors WHERE number='6-1'").fetchone()
        self.assertEqual(mixing.effective_hex(row), row["hex_value"])

    def test_below_minimum_is_inactive_and_changes_nothing(self):
        self._verify(count=4)
        info = self.model()
        self.assertFalse(info["active"])
        self.assertEqual(mixing.apply_calibration("#FFD300", info), "#FFD300")

    def test_the_model_reports_how_many_it_rejected(self):
        self._verify()
        info = self.model()
        self.assertTrue(info["active"])
        self.assertEqual(info["rejected"], 0, "a consistent set rejects nothing")

    def test_nan_mixer_percentage_is_ignored(self):
        slots = [("6-1", "nan"), ("6-2", "50"), ("6-3", "inf")]
        ingredients, _medium = mixing.slots_to_ingredients(self.connect(), slots, "Acrylic")
        self.assertEqual([i["number"] for i in ingredients], ["6-2"])


if __name__ == "__main__":
    unittest.main()
