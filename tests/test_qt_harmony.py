# rev 1.0
"""The Harmony page (Qt migration step 4j)."""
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

from colorbench.core import harmony
from colorbench.qt import main as qt_main
from colorbench.qt.harmony_page import HarmonyPage, RelationshipWheel, TheoreticalDialog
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
            c.execute("UPDATE settings SET prediction_pool='library'")
            c.commit()
        self.nav = []
        self.ctx = AppContext(self.db, AppState(), lambda key, **kw: self.nav.append((key, kw)))

    def page(self):
        p = HarmonyPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1250, 900)
        p.refresh()
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def calc(self, p, number="1-9", scheme="triadic", mode="pure"):
        p.set_origin(number)
        p.scheme.setCurrentIndex(p.scheme.findData(scheme))
        p.set_hue_mode(mode)
        p.calculate()


class CalculateTests(Base):
    def test_calculate_is_disabled_until_an_origin_is_chosen(self):
        p = self.page()
        self.assertFalse(p.calculate_button.isEnabled())
        self.assertFalse(p.empty_note.isHidden())
        p.set_origin("1-9")
        self.assertTrue(p.calculate_button.isEnabled())
        self.assertEqual(p.origin_name.text(), "Ultramarine Blue")
        self.assertIn("#1-9", p.origin_meta.text())

    def test_the_picker_offers_the_working_brands_colors(self):
        p = self.page()
        seen = {}

        def fake(dialog):
            seen["numbers"] = set(dialog.choices())
            dialog.chosen = "1-3"
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            p.choose()
        self.assertIn("1-3", seen["numbers"])
        self.assertEqual(p.origin["number"], "1-3")
        brands = {self.sql("SELECT brand FROM colors WHERE number = ?", n)[0][0] for n in seen["numbers"]}
        self.assertEqual(brands, {"Golden Heavy Body"})

    def test_the_result_shows_a_group_per_target_with_a_theoretical_card_and_matches(self):
        p = self.page()
        self.calc(p, scheme="triadic")
        self.assertFalse(p.readout.isHidden())
        self.assertEqual(p.groups.count(), 2)
        theo = [c for c in p.cards if c.theoretical]
        real = [c for c in p.cards if not c.theoretical]
        self.assertEqual(len(theo), 2)
        self.assertTrue(0 < len(real) <= 6)
        self.assertIn("Theoretical target", theo[0].title.text())
        self.assertRegex(p.pool_note.text(), r"Matching pool: \d+ other Golden Heavy Body colors")
        self.assertIn("pure hue", p.pool_note.text())
        self.assertIn("120° · 240°", p.relationship.text())

    def test_complementary_lists_both_sides(self):
        p = self.page()
        self.calc(p, scheme="complementary")
        t = p.result["targets"][0]
        real = [c.card["number"] for c in p.cards if not c.theoretical]
        self.assertEqual(real, [c["number"] for c in t["sides"]["ccw"] + t["sides"]["cw"]])
        self.assertEqual(len(real), 6)

    def test_every_scheme_renders(self):
        p = self.page()
        counts = {"complementary": 1, "split_complementary": 2, "analogous": 2, "triadic": 2, "tetradic": 3,
                  "rectangle": 3, "monochromatic": 2}
        for scheme, groups in counts.items():
            self.calc(p, scheme=scheme)
            self.assertEqual(p.error.text(), "", scheme)
            self.assertEqual(p.groups.count(), groups, scheme)

    def test_monochromatic_shows_the_percentage_and_only_then_the_spinbox(self):
        p = self.page()
        self.assertTrue(p.mono_box.isHidden())
        p.scheme.setCurrentIndex(p.scheme.findData("monochromatic"))
        self.assertFalse(p.mono_box.isHidden())
        p.mono_percent.setValue(20)
        p.set_origin("1-9")
        p.calculate()
        self.assertEqual(p.result["targets"][0]["mono_percent"], 20.0)
        titles = [p.groups.itemAt(i).widget().title() for i in range(p.groups.count())]
        self.assertTrue(titles[0].startswith("Shade") and "20% toward black" in titles[0])
        self.assertTrue(titles[1].startswith("Tint") and "20% toward white" in titles[1])
        p.scheme.setCurrentIndex(p.scheme.findData("triadic"))
        self.assertTrue(p.mono_box.isHidden())

    def test_munsell_mode_is_used_and_named(self):
        p = self.page()
        self.calc(p, "1-3", "triadic", "munsell")
        self.assertEqual(p.result["hue_mode"], "munsell")
        self.assertIn("Munsell mode", p.pool_note.text())
        self.assertTrue(p.munsell_button.isChecked() and not p.pure_button.isChecked())

    def test_a_neutral_origin_is_explained(self):
        p = self.page()
        self.calc(p, "1-1")
        self.assertIn("no usable hue", p.error.text())
        self.assertTrue(p.readout.isHidden())

    def test_choosing_a_new_origin_clears_the_old_result(self):
        p = self.page()
        self.calc(p)
        p.set_origin("1-3")
        self.assertTrue(p.readout.isHidden())
        self.assertEqual(p.cards, [])
        self.assertFalse(p.empty_note.isHidden())

    def test_a_thin_pool_says_so_instead_of_leaving_a_blank(self):
        self.sql("UPDATE settings SET prediction_pool='basic'")
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-9', '1-3')")
        p = self.page()
        self.calc(p, "1-9", "triadic")
        self.assertEqual(p.error.text(), "")
        self.assertIn("1 other", p.pool_note.text())
        self.assertIn("Basic set only", p.context_label.text())

    def test_the_wheel_marks_the_origin_and_each_distinct_target(self):
        p = self.page()
        self.calc(p, scheme="triadic")
        self.assertEqual(len(p.wheel.points), 3)
        self.assertTrue(p.wheel.points[0]["origin"])
        self.assertEqual(p.wheel.points[0]["angle"], p.result["origin"]["hue"])
        self.assertEqual([pt["hex"] for pt in p.wheel.points[1:]], [t["theoretical"]["hex"] for t in p.result["targets"]],
                         "each target is drawn in its theoretical color")
        self.calc(p, scheme="monochromatic")
        self.assertEqual(len(p.wheel.points), 1, "a target at the origin's own angle is not drawn twice")

    def test_wheel_positions_put_zero_at_the_top_and_go_clockwise(self):
        from PySide6.QtCore import QRectF
        w = RelationshipWheel()
        rect = QRectF(0, 0, 200, 200)
        top, right, bottom = w.marker_position(0, rect), w.marker_position(90, rect), w.marker_position(180, rect)
        self.assertLess(top.y(), 100)
        self.assertAlmostEqual(top.x(), 100, delta=0.5)
        self.assertGreater(right.x(), 100)
        self.assertGreater(bottom.y(), 100)

    def test_show_in_library_and_hand_off(self):
        p = self.page()
        self.calc(p)
        real = [c for c in p.cards if not c.theoretical][0]
        real.buttons["show"].click()
        self.assertEqual(self.nav[-1], ("library", {"number": real.card["number"]}))
        p.show_color("1-3")
        self.assertEqual(p.origin["number"], "1-3")


class AddTheoreticalTests(Base):
    def theo(self, p):
        self.calc(p)
        return [c for c in p.cards if c.theoretical][0]

    def test_add_to_library_saves_a_custom_color_of_the_working_brand_and_medium(self):
        p = self.page()
        card = self.theo(p)

        def fake(dialog):
            dialog.name.setText("Harmony Rust")
            dialog.family.setCurrentIndex(dialog.family.findData("reds"))
            dialog.accept()
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            card.buttons["library"].click()
        row = self.sql("SELECT name, brand, hex_value, is_custom_mix FROM colors WHERE name = 'Harmony Rust'")
        self.assertEqual(row, [("Harmony Rust", "Golden Heavy Body", card.card["hex"], 1)])
        self.assertEqual(self.sql("SELECT family FROM colors WHERE name = 'Harmony Rust'"), [("reds",)])
        self.assertIn("Saved as #", p.message.text())

    def test_a_duplicate_name_keeps_the_dialog_open_with_the_reason(self):
        p = self.page()
        card = self.theo(p)
        existing = self.sql("SELECT name FROM colors WHERE number = '1-3'")[0][0]
        dialog = TheoreticalDialog(card.card["hex"], p.brand, p.families, None,
                                   lambda values: p._save_theoretical(card.card["hex"], values, False), p)
        self.addCleanup(dialog.deleteLater)
        dialog.name.setText(existing)
        dialog.accept()
        self.assertIn("already exists for this brand", dialog.error.text())
        self.assertNotEqual(dialog.result(), 1)
        dialog.name.setText("A Fresh Name")
        dialog.accept()
        self.assertEqual(dialog.result(), 1)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE name = 'A Fresh Name'")[0][0], 1)

    def test_the_dialog_offers_the_project_checkbox_only_when_one_is_open(self):
        self.sql("INSERT INTO projects (name, brand) VALUES ('Sunset', 'Golden Heavy Body')")
        p = self.page()
        card = self.theo(p)
        self.assertIsNone(TheoreticalDialog("#112233", "B", [], None, lambda v: None).to_project)
        self.sql("UPDATE settings SET active_project_id = (SELECT id FROM projects)")
        p.refresh()
        seen = {}

        def fake(dialog):
            seen["has_check"] = dialog.to_project is not None
            dialog.name.setText("Into Sunset")
            dialog.to_project.setChecked(True)
            dialog.accept()
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            card.buttons["library"].click()
        self.assertTrue(seen["has_check"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 1)
        self.assertIn("Added to Sunset", p.message.text())

    def test_saving_uses_the_working_brand_and_medium(self):
        p = self.page()
        card = self.theo(p)
        p.medium = "Oil"
        calls = []
        real = harmony.add_theoretical

        def spy(conn, hex_value, **kw):
            calls.append(kw)
            return real(conn, hex_value, **kw)
        with mock.patch.object(harmony, "add_theoretical", spy):
            card.buttons["project"].click()
            p.project = {"id": 1, "name": "x", "brand": "y"}
            card.buttons["project"].click()
        self.assertEqual({(c["brand"], c["medium"]) for c in calls}, {("Golden Heavy Body", "Oil")})

    def test_add_to_project_needs_an_open_project(self):
        p = self.page()
        card = self.theo(p)
        before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        card.buttons["project"].click()
        self.assertIn("No active project", p.message.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], before)

    def test_add_to_project_saves_and_links_in_one_step(self):
        self.sql("INSERT INTO projects (name, brand) VALUES ('Sunset', 'Golden Heavy Body')")
        self.sql("UPDATE settings SET active_project_id = (SELECT id FROM projects)")
        p = self.page()
        card = self.theo(p)
        card.buttons["project"].click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 1)
        self.assertIn("Added to Sunset", p.message.text())
        card.buttons["project"].click()
        self.assertIn("Already in the library", p.message.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 1)


class RegistrationTests(Base):
    def test_the_main_window_builds_the_real_page(self):
        window = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(window.deleteLater)
        window.show_page("harmony")
        self.assertIsInstance(window.pages["harmony"], HarmonyPage)


if __name__ == "__main__":
    unittest.main()
