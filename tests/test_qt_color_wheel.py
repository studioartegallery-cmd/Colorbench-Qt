# rev 1.0
"""The Color Wheel page (Qt migration step 4k)."""
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QWheelEvent
from PySide6.QtTest import QTest

from colorbench.core import color_wheel
from colorbench.qt import main as qt_main
from colorbench.qt.color_wheel_page import ColorWheelPage, MAX_RADIUS, MIN_RADIUS
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.state import AppContext, AppState
from PySide6.QtCore import QSettings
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
        self.sql("UPDATE settings SET prediction_pool = 'library'")
        self.nav = []
        self.state = AppState()
        self.ctx = AppContext(self.db, self.state, lambda key, **kw: self.nav.append((key, kw)))

    def page(self):
        p = ColorWheelPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1100, 800)
        p.show()
        self.addCleanup(p.hide)
        p.refresh()
        p.canvas.fit()
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows


def close(a, b, tol=4):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class DiscTests(Base):
    def pixel(self, p, hue, sat):
        image = p.canvas.grab().toImage()
        x, y = color_wheel.position_of(hue, sat, p.canvas.radius)
        c = QColor(image.pixel(int(p.canvas.center.x() + x), int(p.canvas.center.y() + y)))
        return c.red(), c.green(), c.blue()

    def test_the_disc_paints_the_hsv_colors_in_the_right_places(self):
        p = self.page()
        for hue, sat in [(0, .95), (60, .95), (120, .95), (180, .95), (240, .95), (300, .95), (30, .8), (200, .6), (330, .9), (90, .5)]:
            want = color_wheel.hsv_to_rgb(hue, sat, 1.0)
            self.assertTrue(close(self.pixel(p, hue, sat), want, 6), (hue, sat, self.pixel(p, hue, sat), want))

    def test_the_centre_is_white_and_brightness_darkens_the_disc(self):
        p = self.page()
        self.assertTrue(close(self.pixel(p, 0, 0), (255, 255, 255), 2))
        p.canvas.set_value(0.5)
        self.assertTrue(close(self.pixel(p, 0, 0), (128, 128, 128), 3))
        self.assertTrue(close(self.pixel(p, 240, .9), color_wheel.hsv_to_rgb(240, .9, 0.5), 4))

    def test_clicking_the_disc_reads_the_color_under_the_cursor(self):
        p = self.page()
        x, y = color_wheel.position_of(120, .5, p.canvas.radius)
        QTest.mouseClick(p.canvas, Qt.MouseButton.LeftButton, pos=QPoint(round(p.canvas.center.x() + x), round(p.canvas.center.y() + y)))
        hue, sat = p.hs
        self.assertAlmostEqual(hue, 120, delta=1)
        self.assertAlmostEqual(sat, .5, delta=.01)
        hx = color_wheel.hsv_to_hex(hue, sat, 1.0)
        self.assertEqual(p.hex_input.text(), hx)
        self.assertTrue(hx.startswith("#80FF") or hx.startswith("#7F"), hx)
        self.assertIn(f"Clicked: {hx}  (hue 120°, saturation 50%)", p.readout.text())
        self.assertEqual(p.canvas.marker, p.hs)
        self.assertTrue(p.add_button.isEnabled())
        self.assertEqual(p.original_hex, hx)

    def test_a_click_outside_the_disc_reads_nothing(self):
        p = self.page()
        QTest.mouseClick(p.canvas, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
        self.assertEqual(p.hex_input.text(), "")
        self.assertFalse(p.add_button.isEnabled())

    def test_a_click_uses_the_current_brightness(self):
        p = self.page()
        p.brightness.setCurrentIndex(p.brightness.findData(50))
        p.pick(0, 1)
        self.assertEqual(p.hex_input.text(), "#800000")


class HexBoxTests(Base):
    def test_a_typed_hex_is_normalised_and_placed_on_the_disc(self):
        p = self.page()
        p.hex_input.setText("a3512f")
        p._hex_edited("a3512f")
        self.assertEqual(p.hex_input.text(), "#A3512F")
        h, s, v = color_wheel.hex_to_hsv("#A3512F")
        self.assertEqual(p.hs, (h, s))
        self.assertEqual(p.canvas.marker, (h, s))
        self.assertIn("#A3512F", p.swatch.styleSheet())
        self.assertTrue(p.add_button.isEnabled())
        self.assertEqual(p.hex_error.text(), "")

    def test_an_invalid_hex_is_explained_and_cannot_be_added(self):
        p = self.page()
        p.use_hex("#A3512F")
        p.use_hex("#A3512")
        self.assertEqual(p.hex_error.text(), "Enter a hex color like #3A7CB4.")
        self.assertFalse(p.add_button.isEnabled())

    def test_clearing_the_box_clears_the_marker_and_swatch(self):
        p = self.page()
        p.use_hex("#A3512F")
        p.use_hex("")
        self.assertIsNone(p.canvas.marker)
        self.assertIsNone(p.hs)
        self.assertNotIn("#A3512F", p.swatch.styleSheet())
        self.assertFalse(p.add_button.isEnabled())
        self.assertEqual(p.hex_error.text(), "")
        self.assertTrue(p.reset_hex_button.isHidden())

    def test_a_typed_hex_sets_the_brightness_control_to_its_own_value(self):
        p = self.page()
        p.use_hex("#FF0000")
        self.assertEqual(p.brightness.currentData(), 100)
        self.assertTrue(p.custom.isHidden())
        p.use_hex("#804000")        # value 50%
        self.assertEqual(p.brightness.currentData(), 50)
        p.use_hex("#A3512F")        # value 64%
        self.assertEqual(p.brightness.currentData(), "custom")
        self.assertFalse(p.custom.isHidden())
        self.assertEqual(p.custom.value(), 64)
        self.assertEqual(p.hex_input.text(), "#A3512F", "typing does not change the color")
        self.assertTrue(p.reset_hex_button.isHidden())
        self.assertAlmostEqual(p.value, 0xA3 / 255, places=6)

    def test_changing_brightness_rewrites_the_hex_and_offers_the_original(self):
        p = self.page()
        p.use_hex("#FF8000")
        p.brightness.setCurrentIndex(p.brightness.findData(50))
        self.assertEqual(p.hex_input.text(), color_wheel.hsv_to_hex(*p.hs, 0.5))
        self.assertFalse(p.reset_hex_button.isHidden())
        self.assertIn(p.hex_input.text(), p.swatch.styleSheet())
        self.assertEqual(p.canvas.value, 0.5)
        p.reset_hex_button.click()
        self.assertEqual(p.hex_input.text(), "#FF8000")
        self.assertTrue(p.reset_hex_button.isHidden())
        self.assertEqual(p.brightness.currentData(), 100)

    def test_custom_brightness(self):
        p = self.page()
        p.use_hex("#FF0000")
        p.brightness.setCurrentIndex(p.brightness.findData("custom"))
        self.assertFalse(p.custom.isHidden())
        self.assertFalse(p.pct_sign.isHidden())
        p.custom.setValue(40)
        self.assertEqual(p.hex_input.text(), "#660000")
        self.assertAlmostEqual(p.canvas.value, 0.4)
        p.brightness.setCurrentIndex(p.brightness.findData(75))
        self.assertTrue(p.custom.isHidden() and p.pct_sign.isHidden())

    def test_brightness_with_no_color_only_darkens_the_disc(self):
        p = self.page()
        p.brightness.setCurrentIndex(p.brightness.findData(25))
        self.assertEqual(p.canvas.value, 0.25)
        self.assertEqual(p.hex_input.text(), "")
        self.assertFalse(p.add_button.isEnabled())

    def test_a_near_black_hex_is_held_at_one_percent_brightness(self):
        p = self.page()
        p.use_hex("#000000")
        self.assertEqual(p.value, 0.01)
        self.assertFalse(p.reset_hex_button.isHidden(), "the clamped hex differs from the typed one")
        self.assertEqual(p.hex_input.text(), "#030303")

    def test_show_color_places_a_library_colors_hex(self):
        p = self.page()
        hx = self.sql("SELECT hex_value FROM colors WHERE number = '1-9'")[0][0]
        p.show_color("1-9")
        self.assertEqual(p.hex_input.text(), hx)
        p.show_color("nope")
        self.assertEqual(p.hex_input.text(), hx)


class ViewTests(Base):
    def test_wheel_zoom_keeps_the_point_under_the_cursor_fixed(self):
        p = self.page()
        c = p.canvas
        anchor = QPointF(c.center.x() + 90, c.center.y() - 40)
        before = c.hs_at(anchor)
        event = QWheelEvent(anchor, c.mapToGlobal(anchor), QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        r0 = c.radius
        c.wheelEvent(event)
        self.assertAlmostEqual(c.radius, r0 * 1.12, places=6)
        after = c.hs_at(anchor)
        self.assertAlmostEqual(before[0], after[0], places=6)
        self.assertAlmostEqual(before[1], after[1], places=6)
        down = QWheelEvent(anchor, c.mapToGlobal(anchor), QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton,
                           Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        c.wheelEvent(down)
        self.assertAlmostEqual(c.radius, r0, places=6)

    def test_zoom_is_limited(self):
        c = self.page().canvas
        for _ in range(80):
            c.zoom(1.5)
        self.assertEqual(c.radius, MAX_RADIUS)
        for _ in range(200):
            c.zoom(1 / 1.5)
        self.assertEqual(c.radius, MIN_RADIUS)

    def test_dragging_pans_without_picking_and_ctrl_drag_does_too(self):
        p = self.page()
        c = p.canvas
        start = QPoint(int(c.center.x()), int(c.center.y()))
        c0 = QPointF(c.center)
        QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(c, start + QPoint(40, 25))
        QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=start + QPoint(40, 25))
        self.assertEqual((c.center.x() - c0.x(), c.center.y() - c0.y()), (40, 25))
        self.assertEqual(p.hex_input.text(), "", "a drag is not a click")
        here = QPoint(int(c.center.x()), int(c.center.y()))
        QTest.mouseClick(c, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, here)
        self.assertEqual(p.hex_input.text(), "", "a Ctrl+click is not a pick")

    def test_the_marker_follows_pan_and_zoom(self):
        p = self.page()
        p.use_hex("#FF0000")
        c = p.canvas
        a = c.marker_point()
        c.center += QPointF(30, 10)
        b = c.marker_point()
        self.assertEqual((b.x() - a.x(), b.y() - a.y()), (30, 10))
        gap = abs(b.y() - c.center.y())
        c.zoom(2)
        self.assertAlmostEqual(abs(c.marker_point().y() - c.center.y()), gap * 2, delta=0.01)

    def test_reset_size_and_position_restores_the_default_view(self):
        p = self.page()
        c = p.canvas
        fit = (c.radius, c.center.x(), c.center.y())
        c.zoom(3)
        c.center += QPointF(100, 50)
        p.reset_view_button.click()
        self.assertEqual((c.radius, c.center.x(), c.center.y()), fit)

    def test_resizing_the_window_keeps_the_disc_centred_on_the_same_spot(self):
        p = self.page()
        c = p.canvas
        gap = (c.width() / 2 - c.center.x(), c.height() / 2 - c.center.y())
        p.resize(1300, 900)
        self.assertAlmostEqual(c.width() / 2 - c.center.x(), gap[0], delta=1)
        self.assertAlmostEqual(c.height() / 2 - c.center.y(), gap[1], delta=1)


class AddToLibraryTests(Base):
    def test_adds_the_color_with_a_recipe_and_offers_to_show_it(self):
        p = self.page()
        p.use_hex("#336699")
        p.add_button.click()
        self.assertEqual(p.hex_error.text(), "")
        row = self.sql("SELECT number, name, brand, is_custom_mix, hex_value FROM colors WHERE number = ?", p.added_number)
        self.assertEqual(len(row), 1)
        self.assertIn(f"mixes to {row[0][4]}", p.add_status.text())
        self.assertEqual((row[0][2], row[0][3]), ("Golden Heavy Body", 1))
        self.assertIn(f"Added #{row[0][0]} — {row[0][1]} to the library.", p.add_status.text())
        self.assertFalse(p.view_button.isHidden())
        self.assertEqual(len(json.loads(self.sql("SELECT ingredients_json FROM recipes WHERE color_number = ?", row[0][0])[0][0])) > 0, True)
        p.view_button.click()
        self.assertEqual(self.nav[-1], ("library", {"number": row[0][0]}))
        self.assertFalse(p.card_button.isHidden())
        p.card_button.click()
        self.assertEqual(self.nav[-1], ("card", {"number": row[0][0]}))

    def test_a_hex_already_in_the_library_is_refused_in_the_error_spot(self):
        p = self.page()
        number, hx = self.sql("SELECT number, hex_value FROM colors WHERE in_brand_library = 1 LIMIT 1")[0]
        before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        p.use_hex(hx)
        p.add_button.click()
        self.assertEqual(p.hex_error.text(), f"{hx} is already in the library (#{number}).")
        self.assertEqual(p.add_status.text(), "")
        self.assertTrue(p.view_button.isHidden())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], before)

    def test_a_brand_with_nothing_to_predict_from_creates_nothing(self):
        p = self.page()
        p.brand = "Nobody Brand"
        before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        p.use_hex("#123456")
        p.add_button.click()
        self.assertIn("no colors available", p.hex_error.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], before)

    def test_the_standing_pool_settings_are_respected(self):
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number IN ('1-9', '1-3')")
        self.state.ignore_custom_colors = True
        p = self.page()
        p.use_hex("#353464")
        p.add_button.click()
        self.assertIsNotNone(p.added_number, p.hex_error.text())
        n = p.added_number
        used = {i["number"] for i in json.loads(self.sql("SELECT ingredients_json FROM recipes WHERE color_number = ?", n)[0][0])}
        self.assertFalse(used & {"1-9", "1-3"})
        self.sql("UPDATE settings SET prediction_pool = 'basic'")
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-12', '1-20')")
        p.use_hex("#553322")
        p.add_button.click()
        self.assertIsNotNone(p.added_number, p.hex_error.text())
        n = p.added_number
        used = {i["number"] for i in json.loads(self.sql("SELECT ingredients_json FROM recipes WHERE color_number = ?", n)[0][0])}
        self.assertLessEqual(used, {"1-12", "1-20"})

    def test_editing_the_hex_afterwards_hides_the_previous_success(self):
        p = self.page()
        p.use_hex("#336699")
        p.add_button.click()
        p.use_hex("#336698")
        self.assertEqual(p.add_status.text(), "")
        self.assertTrue(p.view_button.isHidden())

    def test_uses_the_working_medium(self):
        self.sql("UPDATE colors SET medium = 'Oil' WHERE number IN ('1-9', '1-3', '1-12')")
        self.sql("UPDATE settings SET active_medium = 'Oil', active_brand = 'Golden Heavy Body'")
        p = self.page()
        self.assertEqual((p.medium, p.brand), ("Oil", "Golden Heavy Body"))
        p.use_hex("#336699")
        p.add_button.click()
        self.assertEqual(p.hex_error.text(), "")
        n = p.added_number
        medium = self.sql("SELECT medium FROM colors WHERE number = ?", n)[0][0]
        self.assertEqual(medium, "Oil")
        used = {i["number"] for i in json.loads(self.sql("SELECT ingredients_json FROM recipes WHERE color_number = ?", n)[0][0])}
        self.assertLessEqual(used, {"1-9", "1-3", "1-12"})


class RegistrationTests(Base):
    def test_the_main_window_builds_the_real_page(self):
        window = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(window.deleteLater)
        window.show_page("color_wheel")
        self.assertIsInstance(window.pages["color_wheel"], ColorWheelPage)


if __name__ == "__main__":
    unittest.main()
