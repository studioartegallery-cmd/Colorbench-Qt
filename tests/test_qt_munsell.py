# rev 1.0
"""The Munsell reference colors and the page that browses them."""
import os
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtTest import QTest

from color_guess import hex_to_lab, lab_to_munsell
from solver import delta_e_to_lab
from colorbench.core import munsell_chips
from colorbench.qt import gamut as qt_gamut
from colorbench.qt import main as qt_main
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.munsell_page import MIN_CHIP, PREVIEW, rgb_label
from fixture_db import copy_fixture_db


class ChipTests(unittest.TestCase):
    def test_forty_hues_with_values_one_to_nine_and_a_neutral_column(self):
        self.assertEqual(len(munsell_chips.HUES), 40)
        for hue in munsell_chips.HUES:
            chips = munsell_chips.page(hue)
            self.assertTrue(all(chips[(v, 0)].hex for v in range(1, 10)), hue)
            self.assertEqual(munsell_chips.chromas(hue)[:3], (0, 2, 4), hue)

    def test_a_chip_reads_back_as_its_own_notation(self):
        for hue, value, chroma in (("5R", 5, 12), ("5Y", 7, 10), ("7.5G", 6, 6), ("5PB", 3, 8)):
            chip = munsell_chips.page(hue)[(value, chroma)]
            read = lab_to_munsell(*hex_to_lab(chip.hex))
            step, amounts = read.split(" ")
            got_value, got_chroma = (float(x) for x in amounts.split("/"))
            wanted, got = re.match(r"([\d.]+)([A-Z]+)", hue), re.match(r"([\d.]+)([A-Z]+)", step)
            self.assertEqual(got.group(2), wanted.group(2), read)
            self.assertAlmostEqual(float(got.group(1)), float(wanted.group(1)), delta=0.2, msg=read)
            self.assertAlmostEqual(got_value, value, delta=0.15)
            self.assertAlmostEqual(got_chroma, chroma, delta=0.3)

    def test_the_greys_are_the_munsell_values(self):
        for value in (1, 3, 5, 7, 9):
            self.assertEqual(lab_to_munsell(*hex_to_lab(munsell_chips.page("5R")[(value, 0)].hex)), f"N{value}.0")

    def test_a_chip_beyond_the_screen_has_no_color(self):
        self.assertIsNone(munsell_chips.page("5R")[(9, 4)].hex)

    def test_a_chip_carries_its_own_lab(self):
        chip = munsell_chips.page("5R")[(5, 12)]
        for got, wanted in zip(chip.lab, hex_to_lab(chip.hex)):
            self.assertAlmostEqual(got, wanted, delta=0.6)
        self.assertEqual(chip.target_hex, chip.hex)

    def test_a_wide_screen_shows_more_chips(self):
        chips = [c for hue in munsell_chips.HUES for c in munsell_chips.page(hue).values()]
        standard = {c.notation for c in chips if munsell_chips.shown(c)}
        self.assertEqual(standard, {c.notation for c in chips if c.hex})
        for mode in ("display-p3", "a98-rgb"):
            wide = {c.notation for c in chips if munsell_chips.shown(c, mode)}
            self.assertLess(standard, wide, mode)
        neutral = munsell_chips.page("5R")[(5, 0)]
        self.assertEqual(munsell_chips.shown(neutral, "display-p3"), neutral.hex, "a grey is the same on any screen")

    def test_written_notations(self):
        cases = {"5R 4/12": "5R 4/12", " 5 r 4 / 12 ": "5R 4/12", "0.6 Y 6.2/7.2": "10YR 6/8", "N5": "N5",
                 "n 9.5/": "N9", "10RP 5/4": "10RP 5/4", "9.1 GY 9.5/0.1": "N9", "5R 4/99": "5R 4/18"}
        self.assertEqual({k: munsell_chips.nearest(k).notation for k in cases}, cases)
        for text in ("", "junk", "3XX 4/4", "12R 4/4", "5R"):
            self.assertIsNone(munsell_chips.nearest(text), text)


class PageCase(unittest.TestCase):
    """A window on a copy of the fixture library, showing the Munsell page (no tests of its own)."""

    def setUp(self):
        self.app = qt_main.make_application(["colorbench-tests"])
        QSettings("ColorBench", "ColorBench").clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "c.db"
        copy_fixture_db(self.db)
        with closing(sqlite3.connect(self.db)) as conn:
            with conn:
                conn.execute("UPDATE settings SET active_medium = 'Acrylic', active_brand = 'Golden Heavy Body', "
                             "prediction_pool = 'all'")
        self.window = MainWindow(self.db, version="t", admin_enabled=False)
        self.addCleanup(self.window.deleteLater)
        self.window.resize(1280, 800)
        self.window.show()
        self.addCleanup(self.window.close)
        self.window.navigate("munsell")
        self.app.processEvents()
        self.page = self.window.pages["munsell"]

    def click(self, value, chroma, double=False):
        point = self.page.grid.rect_of(value, chroma).center().toPoint()
        (QTest.mouseDClick if double else QTest.mouseClick)(self.page.grid, Qt.MouseButton.LeftButton, pos=point)

    def prediction(self):
        page = self.window.pages["prediction"]
        page.wait_for_search()
        return page


class PageTests(PageCase):
    def test_the_sidebar_has_it_and_the_header_names_the_brand(self):
        self.assertIn("munsell", self.window.keys())
        self.assertIn("Golden Heavy Body", self.page.context_label.text())

    def test_the_chips_and_the_preview_are_large(self):
        self.assertGreaterEqual(self.page.grid.cell(), MIN_CHIP)
        self.assertGreaterEqual(PREVIEW, 240)
        self.window.resize(900, 600)
        self.app.processEvents()
        self.assertGreaterEqual(self.page.grid.cell(), MIN_CHIP, "a small window scrolls; the chips do not shrink")

    def test_one_click_shows_a_chip_and_stays_on_the_page(self):
        self.assertFalse(self.page.find_button.isEnabled())
        self.click(5, 12)
        self.assertEqual(self.page.name_label.text(), "5R 5/12")
        self.assertTrue(self.page.find_button.isEnabled())
        self.assertEqual(self.window.current_key(), "munsell")

    def test_a_square_the_screen_cannot_show_is_approximate_and_mixes_the_real_chip(self):
        self.click(9, 4)
        chip = self.page.chip
        self.assertEqual((chip.notation, chip.hex), ("5R 9/4", None))
        self.assertEqual(munsell_chips.drawn(chip), (chip.target_hex, True))
        self.assertEqual(self.page.name_label.text(), "5R 9/4 ≈")
        self.assertIn("Approximate", self.page.hex_label.text())
        self.assertIn(f"sRGB {rgb_label(chip.target_hex)}", self.page.hex_label.text(), "the values painted")
        self.assertEqual(rgb_label("#FFAFA8"), "(255,175,168)")
        self.page.find_button.click()
        self.assertEqual(self.prediction().target_lab, chip.lab)

    def test_every_chip_of_the_hue_has_a_square(self):
        self.assertEqual(self.page.grid.columns[-1], max(c for _v, c in munsell_chips.page("5R")))

    def test_hues_by_arrow_list_and_strip(self):
        self.page.next_button.click()
        self.assertEqual((self.page.hue, self.page.hue_box.currentText()), ("7.5R", "7.5R"))
        self.page.previous_button.click()
        self.page.previous_button.click()
        self.assertEqual(self.page.hue, "2.5R")
        self.page.previous_button.click()
        self.assertEqual(self.page.hue, "10RP", "the hues run in a circle")
        self.page.hue_box.setCurrentIndex(munsell_chips.HUES.index("5B"))
        self.assertEqual((self.page.hue, self.page.strip.current), ("5B", "5B"))
        self.assertEqual(self.page.strip.hue_at(0), "2.5R")

    def test_going_to_a_notation(self):
        self.page.go_input.setText("5PB 4/10")
        self.page.go_button.click()
        self.assertEqual((self.page.hue, self.page.chip.notation), ("5PB", "5PB 4/10"))
        self.page.go_input.setText("nonsense")
        self.page.go_button.click()
        self.assertIn("5R 4/12", self.page.go_message.text())
        self.assertEqual(self.page.chip.notation, "5PB 4/10")
        self.page.go_input.setText("5R 9/4")
        self.page.go_button.click()
        self.assertIn("approximate", self.page.go_message.text())
        self.assertEqual(self.page.chip.notation, "5R 9/4")

    def test_arrow_keys_move_over_the_chips(self):
        self.click(5, 4)
        QTest.keyClick(self.page.grid, Qt.Key.Key_Right)
        QTest.keyClick(self.page.grid, Qt.Key.Key_Up)
        self.assertEqual(self.page.chip.notation, "5R 6/6")

    def test_find_mix_opens_prediction_and_searches(self):
        self.click(5, 12)
        chip = self.page.chip
        self.page.find_button.click()
        self.assertEqual(self.window.current_key(), "prediction")
        prediction = self.prediction()
        self.assertEqual(prediction.hex_input.text(), chip.hex)
        self.assertEqual(prediction.source_label.text(), "Target: Munsell 5R 5/12")
        self.assertTrue(prediction.ingredients)
        prediction.hex_input.setText("#123456")
        self.assertTrue(prediction.source_label.isHidden(), "a typed target is no longer that chip")

    def test_a_double_click_does_the_same_and_the_place_is_kept(self):
        self.click(4, 10, double=True)
        self.assertEqual(self.window.current_key(), "prediction")
        self.prediction()
        self.window.navigate("munsell")
        self.assertIs(self.window.pages["munsell"], self.page)
        self.assertEqual(self.page.chip.notation, "5R 4/10")


class WideScreenTests(PageCase):
    """The active screen in Settings is Display P3."""

    def setUp(self):
        self.addCleanup(qt_gamut.set_mode, None)
        super().setUp()
        self.screen("display-p3")
        self.value, self.chroma = next(key for key, c in sorted(munsell_chips.page("5R").items())
                                       if not c.hex and munsell_chips.shown(c, "display-p3") and key[0] == 4)
        self.extra = munsell_chips.page("5R")[(self.value, self.chroma)]

    def screen(self, mode):
        with closing(sqlite3.connect(self.db)) as conn:
            with conn:
                conn.execute("UPDATE screens SET is_active = 0")
                conn.execute("INSERT INTO screens (name, gamut_mode, is_active) VALUES ('s', ?, 1)", (mode,))
        self.window.navigate("library")
        self.window.navigate("munsell")
        self.app.processEvents()

    def mix(self):
        self.click(self.value, self.chroma)
        self.page.find_button.click()
        return self.prediction()

    def test_the_extra_chips_are_drawn_and_can_be_chosen(self):
        self.assertIn("Screen: Display P3", self.page.context_label.text())
        self.click(self.value, self.chroma)
        self.assertEqual(self.page.chip, self.extra)
        self.assertIn(munsell_chips.shown(self.extra, "display-p3"), self.page.preview.styleSheet())
        self.assertIn("Beyond", self.page.hex_label.text())

    def test_back_on_a_standard_screen_the_extra_chip_is_marked_approximate(self):
        self.click(self.value, self.chroma)
        self.assertNotIn("≈", self.page.name_label.text())
        self.screen("srgb")
        self.assertEqual(self.page.chip, self.extra)
        self.assertIn("≈", self.page.name_label.text())

    def test_the_mix_is_measured_to_the_real_chip(self):
        page = self.mix()
        self.assertEqual(page.target_lab, self.extra.lab)
        self.assertIn("beyond", page.source_label.text())
        result = page.result
        self.assertEqual(result["delta_e"], round(delta_e_to_lab(self.extra.lab, result["achieved_hex"]), 1))

        shown = []
        page._run_dialog = lambda dialog: shown.append(dialog) or True
        page.compare()
        self.assertAlmostEqual(shown[-1].report["delta_e"], result["delta_e"], delta=0.06)
        saved = page.accept_result()
        with closing(sqlite3.connect(self.db)) as conn:
            stored = conn.execute("SELECT delta_e FROM recipes WHERE color_number = ?", (saved["number"],)).fetchone()[0]
        self.assertAlmostEqual(stored, result["delta_e"], delta=0.11)

        page.hex_input.setText("#123456")
        self.assertIsNone(page.target_lab, "a typed target is only its hex")


if __name__ == "__main__":
    unittest.main()
