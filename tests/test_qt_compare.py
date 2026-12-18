# rev 1.0
"""The Compare page (Qt migration step 4i)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings

from colorbench.core import compare as core_compare
from colorbench.qt import main as qt_main
from colorbench.qt.compare_page import ComparePage
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.state import AppContext, AppState
from fixture_db import fixture_db_path

_settings_dir = None


def setUpModule():
    global _settings_dir
    _settings_dir = tempfile.TemporaryDirectory()
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, _settings_dir.name)
    qt_main.make_application(["colorbench-tests"])


def tearDownModule():
    _settings_dir.cleanup()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET prediction_pool = 'library'")
            c.commit()
        self.ctx = AppContext(self.db, AppState(), lambda *a, **k: None)

    def page(self):
        p = ComparePage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1100, 800)
        p.refresh()
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def choose(self, p, index, number, seen=None):
        def fake(dialog):
            if seen is not None:
                seen["dialog"] = dialog
                seen["numbers"] = list(dialog.choices())
            dialog.chosen = number
            return number is not None
        with mock.patch.object(p, "_run_dialog", fake):
            p.choose(index)


class CompareTests(Base):
    def test_nothing_is_shown_until_two_colors_are_chosen(self):
        p = self.page()
        self.assertFalse(p.empty_note.isHidden())
        self.assertTrue(p.stage.isHidden())
        self.choose(p, 0, "1-1")
        self.assertTrue(p.stage.isHidden())
        self.assertEqual(p.sides[0].name.text(), "Zinc White")
        self.choose(p, 1, "1-9")
        self.assertFalse(p.stage.isHidden())
        self.assertTrue(p.empty_note.isHidden())

    def test_the_report_matches_the_core_and_fills_the_table(self):
        p = self.page()
        self.choose(p, 0, "1-3")
        self.choose(p, 1, "1-9")
        with closing(sqlite3.connect(self.db)) as c:
            h3, h9 = (c.execute("SELECT hex_value FROM colors WHERE number=?", (n,)).fetchone()[0] for n in ("1-3", "1-9"))
        report = core_compare.compare_colors(h3, h9)
        self.assertEqual(p.de_value.text(), f"{report['delta_e']:.2f}")
        self.assertEqual(p.cells[("L", "c1")].text(), str(report["color1"]["L"]))
        self.assertEqual(p.cells[("b", "c2")].text(), str(report["color2"]["b"]))
        self.assertEqual(p.cells[("a", "d")].text(), f"{abs(report['color1']['a'] - report['color2']['a']):.2f}")
        self.assertEqual(p.split_munsell[0].text(), report["color1"]["munsell"])
        self.assertIn("#1-3", p.sides[0].meta.text())

    def test_the_bar_is_pinned_at_the_end_beyond_twenty(self):
        p = self.page()
        for i, h in enumerate(("#000000", "#FFFFFF")):
            p.sides[i].hex_input.setText(h)
            p.use_hex(i)
        self.assertEqual(p.de_bar.value(), 1000)
        for i, h in enumerate(("#336699", "#336699")):
            p.sides[i].hex_input.setText(h)
            p.use_hex(i)
        self.assertEqual((p.de_value.text(), p.de_bar.value()), ("0.00", 0))
        p.sides[1].hex_input.setText("#346699")
        p.use_hex(1)
        self.assertTrue(0 < p.de_bar.value() < 100)

    def test_typed_hex_works_and_a_bad_one_changes_nothing(self):
        p = self.page()
        p.sides[0].hex_input.setText("112233")
        p.sides[0].use_button.click()
        self.assertEqual(p.sides[0].name.text(), "Custom hex")
        self.assertEqual(p.sides[0].meta.text(), "#112233")
        p.sides[1].hex_input.setText("12345")
        p.sides[1].use_button.click()
        self.assertIn("valid 6-digit hex", p.sides[1].error.text())
        self.assertIsNone(p.sides[1].color)
        self.assertTrue(p.stage.isHidden())

    def test_munsell_prefers_the_catalog_and_falls_back_to_the_computed_one(self):
        self.sql("UPDATE colors SET munsell = '5R 4/12' WHERE number = '1-1'")
        self.sql("UPDATE colors SET munsell = NULL WHERE number = '1-9'")
        p = self.page()
        self.choose(p, 0, "1-1")
        self.choose(p, 1, "1-9")
        self.assertEqual(p.sides[0].munsell.text(), "5R 4/12")
        self.assertRegex(p.sides[1].munsell.text(), r"\d")

    def test_a_cancelled_picker_changes_nothing(self):
        p = self.page()
        self.choose(p, 0, None)
        self.assertIsNone(p.sides[0].color)

    def test_the_picker_offers_every_color_not_only_the_library_or_the_working_brand(self):
        self.sql("UPDATE colors SET in_brand_library = 0 WHERE number = '1-1'")
        self.sql("UPDATE colors SET brand = 'Another Maker' WHERE number = '1-2'")
        p = self.page()
        seen = {}
        self.choose(p, 0, "1-1", seen)
        dialog = seen["dialog"]
        dialog.brand_filter.setCurrentIndex(0)
        everything = set(dialog.choices())
        self.assertEqual(len(everything), self.sql("SELECT COUNT(*) FROM colors")[0][0])
        self.assertIn("1-1", everything, "a color outside the library is still comparable")
        dialog.brand_filter.setCurrentIndex(dialog.brand_filter.findData("Another Maker"))
        self.assertEqual(set(dialog.choices()), {"1-2"})

    def test_the_picker_follows_the_palette_setting(self):
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-1', '1-9')")
        self.sql("UPDATE settings SET prediction_pool = 'basic'")
        p = self.page()
        seen = {}
        self.choose(p, 0, None, seen)
        self.assertEqual(set(seen["numbers"]), {"1-1", "1-9"})
        self.assertIn("Basic set only", p.subtitle.text())

    def test_the_brand_filter_starts_at_the_working_brand_and_then_sticks(self):
        p = self.page()
        seen = {}
        self.choose(p, 0, None, seen)
        self.assertEqual(seen["dialog"].brand_filter.currentData(), "Golden Heavy Body")
        self.assertEqual(self.ctx.state.compare_brand, "Golden Heavy Body")
        seen["dialog"].brand_filter.setCurrentIndex(0)
        self.assertEqual(self.ctx.state.compare_brand, "")
        p.refresh()
        self.assertEqual(self.ctx.state.compare_brand, "", "changing the working brand elsewhere later does not move it")
        seen2 = {}
        self.choose(p, 1, None, seen2)
        self.assertEqual(seen2["dialog"].brand_filter.currentData(), "")
        self.assertEqual(len(seen2["numbers"]), self.sql("SELECT COUNT(*) FROM colors")[0][0])

    def test_the_family_filter_narrows_the_list(self):
        p = self.page()
        seen = {}
        self.choose(p, 0, None, seen)
        dialog = seen["dialog"]
        dialog.brand_filter.setCurrentIndex(0)
        everything = len(dialog.choices())
        dialog.family_filter.setCurrentIndex(1)
        self.assertLess(len(dialog.choices()), everything)
        self.assertGreater(len(dialog.choices()), 0)


class QuickCompareTests(Base):
    def test_the_two_remembered_colors_are_picked_up_and_then_used_up(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET compare_slot_1 = '1-3', compare_slot_2 = '1-9'")
            c.commit()
        p = self.page()
        self.assertEqual((p.sides[0].color["number"], p.sides[1].color["number"]), ("1-3", "1-9"))
        self.assertFalse(p.stage.isHidden())
        self.assertEqual(self.sql("SELECT compare_slot_1, compare_slot_2 FROM settings"), [(None, None)])

    def test_one_remembered_color_fills_only_its_side_and_stays_remembered(self):
        self.sql("UPDATE settings SET compare_slot_2 = '1-9'")
        p = self.page()
        self.assertIsNone(p.sides[0].color)
        self.assertEqual(p.sides[1].color["number"], "1-9")
        self.assertTrue(p.stage.isHidden())
        self.assertEqual(self.sql("SELECT compare_slot_2 FROM settings"), [("1-9",)])

    def test_show_color_hand_off_fills_the_first_empty_side(self):
        p = self.page()
        p.show_color("1-1")
        p.show_color("1-9")
        self.assertEqual((p.sides[0].color["number"], p.sides[1].color["number"]), ("1-1", "1-9"))
        p.show_color("1-3")
        self.assertEqual(p.sides[1].color["number"], "1-3", "with both full, the second is replaced")

    def test_the_main_window_builds_the_real_page(self):
        window = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(window.deleteLater)
        window.show_page("compare")
        self.assertIsInstance(window.pages["compare"], ComparePage)


if __name__ == "__main__":
    unittest.main()
