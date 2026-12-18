# rev 1.0
"""Swatch view, Image Position, Save to Project and Quick Compare in the Library and the Palette (step 4s)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QGuiApplication, QImage

from colorbench.core import compare
from colorbench.qt import main as qt_main
from colorbench.qt.color_actions import (
    PositionDialog, QuickCompareDialog, SwatchViewDialog,
)
from colorbench.qt.library_page import LibraryPage
from colorbench.qt.palette_page import PalettePage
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
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-1','1-2','1-3')")
        self.sql("UPDATE settings SET max_basic_colors = 9")
        self.ctx = AppContext(self.db, AppState())
        self.opened = []
        self.answer = True

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall(); c.commit(); return rows

    def hook(self, page, before=None):
        def run(dialog):
            self.opened.append(dialog)
            if before:
                before(dialog)
            return self.answer
        page._run_dialog = run
        return page

    def library(self, before=None):
        p = LibraryPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1300, 800); p.refresh()
        return self.hook(p, before)

    def palette(self, before=None):
        p = PalettePage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1300, 800); p.refresh()
        return self.hook(p, before)


class SwatchViewTests(Base):
    def test_shows_electronic_values_without_a_measured_block(self):
        d = SwatchViewDialog({"number": "1-1", "name": "Zinc White", "brand": "B", "hex_value": "#FFFFFF",
                              "measured_hex": None, "verified_at": None, "created_at": "2026-02-03T04:05:06"})
        self.addCleanup(d.deleteLater)
        d.show()
        self.assertEqual((d.rgb_label.text(), d.hex_label.text()), ("255, 255, 255", "#FFFFFF"))
        self.assertTrue(d.lab_label.text().startswith("100.0, "))
        self.assertEqual(d.caption.text(), "Showing Electronic: #FFFFFF")
        self.assertFalse(d.measured_block.isVisible() or d.toggle_button.isVisible())
        d.toggle()                                # no measured value: the toggle can never show one
        self.assertEqual(d.hex_label.text(), "#FFFFFF")
        self.assertEqual(d.name_label.text(), "Zinc White")

    def test_a_missing_hex_shows_grey(self):
        d = SwatchViewDialog({"number": "1", "name": "x", "brand": None, "hex_value": None, "measured_hex": None,
                              "verified_at": None, "created_at": None})
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.hex_label.text(), "#808080")
        self.assertEqual(d.created_label.text(), "")
        self.assertEqual(d.brand_label.text(), "")

    def test_the_measured_value_can_be_toggled_to_and_from(self):
        d = SwatchViewDialog({"number": "1-1", "name": "Z", "brand": "B", "hex_value": "#FFFFFF", "measured_hex": "#102030",
                              "verified_at": "2026-02-03T04:05:06", "created_at": "2026-01-01T00:00:00"})
        self.addCleanup(d.deleteLater)
        d.show()
        self.assertTrue(d.measured_block.isVisible() and d.toggle_button.isVisible())
        self.assertEqual((d.measured_hex.text(), d.measured_date.text()), ("#102030", "Verified 2026-02-03"))
        self.assertEqual(d.toggle_button.text(), "Show Measured")
        d.toggle_button.click()
        self.assertEqual((d.hex_label.text(), d.rgb_label.text(), d.caption.text(), d.toggle_button.text()),
                         ("#102030", "16, 32, 48", "Showing Measured: #102030", "Show Electronic"))
        d.toggle_button.click()
        self.assertEqual((d.hex_label.text(), d.toggle_button.text()), ("#FFFFFF", "Show Measured"))

    def test_copy_hex_puts_the_shown_value_on_the_clipboard(self):
        d = SwatchViewDialog({"number": "1", "name": "x", "brand": "", "hex_value": "#A1B2C3", "measured_hex": "#000000",
                              "verified_at": None, "created_at": None})
        self.addCleanup(d.deleteLater)
        d.toggle(); d.copy_button.click()
        self.assertEqual(QGuiApplication.clipboard().text(), "#000000")
        self.assertEqual(d.feedback.text(), "Copied")

    def test_save_image_writes_a_png_named_for_the_color_and_replaces_the_old_one(self):
        d = SwatchViewDialog({"number": "1-1", "name": "Zinc/White", "brand": "B", "hex_value": "#336699", "measured_hex": None,
                              "verified_at": None, "created_at": None})
        self.addCleanup(d.deleteLater)
        d.swatches_dir = self.dir / "swatches"
        d.resize(500, 500); d.show()
        d.save_button.click()
        files = list((self.dir / "swatches").iterdir())
        self.assertEqual([f.name for f in files], [d.saved_path.name])
        self.assertTrue(d.saved_path.name.startswith("1-1 Zinc") and d.saved_path.suffix == ".png")
        img = QImage(str(d.saved_path))
        self.assertGreater(img.width(), 100)
        self.assertIn("Saved as", d.feedback.text())
        d.save_button.click()
        self.assertEqual(len(list((self.dir / "swatches").iterdir())), 1)

    def test_save_image_reports_a_folder_it_cannot_make(self):
        blocker = self.dir / "blocked"
        blocker.write_text("x")
        d = SwatchViewDialog({"number": "1", "name": "x", "brand": "", "hex_value": "#336699", "measured_hex": None,
                              "verified_at": None, "created_at": None})
        self.addCleanup(d.deleteLater)
        d.swatches_dir = blocker / "inside"
        d.save_button.click()
        self.assertIsNone(d.saved_path)
        self.assertTrue(d.feedback.text().startswith("Could not save the image"))


    def test_save_image_reports_a_file_it_cannot_write(self):
        d = SwatchViewDialog({"number": "1", "name": "x", "brand": "", "hex_value": "#336699", "measured_hex": None,
                              "verified_at": None, "created_at": None})
        self.addCleanup(d.deleteLater)
        d.swatches_dir = self.dir / "swatches"
        (d.swatches_dir / "1 x.png").mkdir(parents=True)       # a folder where the picture should go
        d.save_button.click()
        self.assertIsNone(d.saved_path)
        self.assertEqual(d.feedback.text(), "Could not save the image -- the image could not be written")


class PositionDialogTests(Base):
    def test_rows_are_listed_with_the_selected_one_current_and_bold(self):
        data = {"family": "oranges", "medium": "Acrylic", "selected_number": "1-3", "brand": "B", "colors": [
            {"number": "1-2", "name": "Yellow Oxide", "brand": "B", "hex": "#CC9900", "lightness": 70.1},
            {"number": "1-3", "name": "Yellow Ochre", "brand": "", "hex": "#AA7700", "lightness": 55.0}]}
        d = PositionDialog(data); self.addCleanup(d.deleteLater)
        self.assertEqual((d.title_label.text(), d.subtitle.text()), ("oranges", "Acrylic — lightest to darkest"))
        self.assertEqual([d.list.item(i).text() for i in range(2)],
                         ["#1-2 Yellow Oxide (B)    L 70.1", "#1-3 Yellow Ochre    L 55.0"])
        self.assertEqual((d.selected_row, d.list.currentRow()), (1, 1))
        self.assertTrue(d.list.item(1).font().bold() and not d.list.item(0).font().bold())

    def test_an_error_and_an_empty_family_say_so(self):
        d = PositionDialog(None, "this color has no family assigned"); self.addCleanup(d.deleteLater)
        d.show()
        self.assertEqual((d.empty.text(), d.empty.isVisible(), d.list.isVisible()),
                         ("this color has no family assigned", True, False))
        e = PositionDialog({"family": "f", "medium": "m", "selected_number": "1", "colors": []}); self.addCleanup(e.deleteLater)
        e.show()
        self.assertEqual(e.empty.text(), "No colors found in this family.")


class QuickCompareDialogTests(Base):
    def test_shows_both_colors_with_the_delta_e_and_per_channel_differences(self):
        r = compare.compare_colors("#FFFFFF", "#000000")
        d = QuickCompareDialog({"hex": "#FFFFFF"}, {"hex": "#000000"}, r); self.addCleanup(d.deleteLater)
        self.assertEqual(d.de_label.text(), f"{r['delta_e']:.2f}")
        self.assertEqual(d.de_dot_percent, 100.0)          # clamped at the bar's end
        self.assertEqual(d.cells[("L", 1)].text(), str(r["color1"]["L"]))
        self.assertEqual(d.cells[("L", 3)].text(), f"{abs(r['color1']['L'] - r['color2']['L']):.2f}")

    def test_the_marker_sits_in_proportion(self):
        r = compare.compare_colors("#808080", "#828282")
        d = QuickCompareDialog({"hex": "#808080"}, {"hex": "#828282"}, r); self.addCleanup(d.deleteLater)
        self.assertAlmostEqual(d.de_dot_percent, r["delta_e"] / 20 * 100, places=6)
        self.assertLess(d.de_dot_percent, 20)


class LibraryActionTests(Base):
    def test_the_buttons_are_present_and_disabled_without_a_selection(self):
        p = self.library()
        a = p.actions
        for b in (a.view_button, a.project_button, a.position_button, a.compare1_button, a.compare2_button):
            self.assertTrue(b.isEnabled())
        p.inspector.clear()
        for b in (a.view_button, a.project_button, a.position_button, a.compare1_button, a.compare2_button):
            self.assertFalse(b.isEnabled())
        a.swatch_view(); a.image_position(); a.save_to_project(); a.compare_slot(1)
        self.assertEqual(self.opened, [])

    def test_swatch_view_opens_for_the_selected_color(self):
        p = self.library()
        number = p.selected_color()["number"]
        p.actions.view_button.click()
        d = self.opened[0]
        self.assertIsInstance(d, SwatchViewDialog)
        self.assertEqual(d.record["number"], number)
        self.assertEqual(d.swatches_dir, self.dir / "swatches")

    def test_image_position_opens_for_the_selected_color(self):
        p = self.library()
        p.actions.position_button.click()
        d = self.opened[0]
        self.assertIsInstance(d, PositionDialog)
        self.assertEqual(d.list.currentRow(), d.selected_row)

    def test_image_position_with_no_family_shows_the_reason(self):
        p = self.library()
        number = p.selected_color()["number"]
        self.sql("UPDATE colors SET family = NULL WHERE number = ?", number)
        p.actions.position_button.click()
        self.assertEqual(self.opened[0].empty.text(), "this color has no family assigned")

    def test_save_to_project_with_an_open_project_saves_straight_away(self):
        number = self.library().selected_color()["number"]
        self.sql("INSERT INTO projects (id, name, brand) VALUES (1, 'Wall', 'Golden Heavy Body')")
        self.sql("UPDATE settings SET active_project_id = 1")
        p = self.library()
        p.actions.project_button.click()
        self.assertEqual(self.opened, [])
        self.assertEqual(self.sql("SELECT color_number FROM project_colors WHERE project_id = 1"), [(number,)])
        self.assertEqual(p.inspector.message.text(), "Saved to Wall.")
        p.actions.project_button.click()
        self.assertEqual(p.inspector.message.text(), "Already in Wall.")
        self.assertEqual(len(self.sql("SELECT * FROM project_colors")), 1)

    def test_save_to_project_without_an_active_one_adds_to_none(self):
        self.sql("INSERT INTO projects (id, name, brand) VALUES (1, 'Wall', 'Golden Heavy Body')")
        p = self.library()
        p.actions.project_button.click()
        self.assertEqual(self.opened, [])
        self.assertEqual(self.sql("SELECT * FROM project_colors"), [])
        self.assertIn("No active project", p.inspector.message.text())

    def test_save_to_project_for_a_color_without_a_brand_says_so(self):
        p = self.library()
        number = p.selected_color()["number"]
        self.sql("UPDATE colors SET brand = '' WHERE number = ?", number)
        p.actions.project_button.click()
        self.assertEqual(p.inspector.message.text(), "this color has no brand on file")
        self.assertEqual(self.opened, [])

    def test_compare_fills_one_slot_then_opens_the_comparison_and_clears_both(self):
        p = self.library()
        first = p.selected_color()["number"]
        p.actions.compare1_button.click()
        self.assertEqual(p.inspector.message.text(), "Set as Color 1.")
        self.assertEqual(self.sql("SELECT compare_slot_1, compare_slot_2 FROM settings"), [(first, None)])
        self.assertEqual(self.opened, [])
        second = p.table.table_model.colors[1]["number"]
        p.table.selectRow(1)
        p.actions.compare2_button.click()
        d = self.opened[0]
        self.assertIsInstance(d, QuickCompareDialog)
        expected = compare.compare_colors(*[r[0] for r in (
            self.sql("SELECT hex_value FROM colors WHERE number = ?", first)[0],
            self.sql("SELECT hex_value FROM colors WHERE number = ?", second)[0])])
        self.assertEqual(d.de_label.text(), f"{expected['delta_e']:.2f}")
        self.assertEqual(self.sql("SELECT compare_slot_1, compare_slot_2 FROM settings"), [(None, None)])

    def test_a_color_that_has_vanished_is_reported_not_raised(self):
        p = self.library()
        number = p.selected_color()["number"]
        self.sql("DELETE FROM colors WHERE number = ?", number)
        p.actions.compare1_button.click()
        self.assertEqual(p.inspector.message.text(), f"no color numbered {number}")
        self.assertEqual(self.sql("SELECT compare_slot_1 FROM settings"), [(None,)])

    def test_reset_compare_clears_a_pending_slot(self):
        p = self.library()
        p.actions.compare2_button.click()
        self.assertIsNotNone(self.sql("SELECT compare_slot_2 FROM settings")[0][0])
        p.actions.reset_button.click()
        self.assertEqual(self.sql("SELECT compare_slot_1, compare_slot_2 FROM settings"), [(None, None)])
        self.assertEqual(p.inspector.message.text(), "Compare reset.")

    def test_the_message_clears_itself(self):
        p = self.library()
        p.actions.compare1_button.click()
        self.assertTrue(p.actions.timer.isActive())
        self.assertEqual(p.actions.timer.interval(), 2600)
        p.actions.timer.timeout.emit()
        self.assertEqual(p.inspector.message.text(), "")


class PaletteActionTests(Base):
    def test_the_same_actions_work_from_the_palette(self):
        p = self.palette()
        p.tables["Regular"].selectRow(1)
        sel = p.inspector.color["number"]
        self.assertIn(sel, ("1-1", "1-2", "1-3"))
        p.actions.view_button.click()
        self.assertEqual(self.opened[0].record["number"], sel)
        p.actions.position_button.click()
        self.assertIsInstance(self.opened[1], PositionDialog)
        p.actions.compare1_button.click()
        self.assertEqual(self.sql("SELECT compare_slot_1 FROM settings"), [(sel,)])
        self.sql("INSERT INTO projects (id, name, brand) VALUES (1, 'Wall', 'Golden Heavy Body')")
        self.sql("UPDATE settings SET active_project_id = 1")
        p.actions.project_button.click()
        self.assertEqual(self.sql("SELECT color_number FROM project_colors"), [(sel,)])


if __name__ == "__main__":
    unittest.main()
