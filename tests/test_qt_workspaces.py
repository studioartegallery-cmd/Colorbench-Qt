# rev 1.0
"""A brand is a workspace: nothing is mixed across brands, each brand keeps its own screens, the saved lists and Search
show only the working brand, and Ignore Custom Colors is remembered."""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings

from colorbench.core import mixing, prediction, search, shades
from colorbench.qt import main as qt_main
from colorbench.qt.mainwindow import PER_BRAND_PAGES, MainWindow
from fixture_db import copy_fixture_db

GOLDEN, LIQUITEX = "Golden Heavy Body", "Liquitex Soft Body"


class Base(unittest.TestCase):
    def setUp(self):
        qt_main.make_application(["colorbench-tests"])
        QSettings("ColorBench", "ColorBench").clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "c.db"
        copy_fixture_db(self.db)
        self.gold = [r[0] for r in self.sql("SELECT number FROM colors WHERE brand = ? ORDER BY number", GOLDEN)]
        self.liqu = [r[0] for r in self.sql("SELECT number FROM colors WHERE brand = ? ORDER BY number", LIQUITEX)]
        self.use(LIQUITEX)

    def sql(self, query, *params):
        with closing(sqlite3.connect(self.db)) as conn:
            with conn:
                return conn.execute(query, params).fetchall()

    def conn(self):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        return conn

    def use(self, brand):
        self.sql("UPDATE settings SET active_medium = 'Acrylic', active_brand = ?, prediction_pool = 'all'", brand)

    def window(self):
        window = MainWindow(self.db, version="t", admin_enabled=False)
        self.addCleanup(window.deleteLater)
        return window

    def go(self, window, key, brand=None):
        """As a person does it: choose the brand on the Library, then open the page."""
        window.navigate("library")
        if brand:
            window.pages["library"].brand_combo.setCurrentText(brand)
        window.navigate(key)
        return window.pages[key]


class NoMixingTests(Base):
    def test_a_recipe_cannot_hold_two_brands(self):
        slots = [(self.liqu[0], "50"), (self.gold[0], "50")]
        with self.assertRaisesRegex(mixing.MixError, "brands are not mixed"):
            mixing.preview_mix(self.conn(), slots, "Acrylic", brand=LIQUITEX)
        with self.assertRaisesRegex(mixing.MixError, "brands are not mixed"):
            mixing.save_mix(self.conn(), slots, "Acrylic", LIQUITEX)
        self.assertIsNone(mixing.mud_check(self.conn(), slots, "Acrylic", brand=LIQUITEX))

    def test_prediction_refuses_a_kept_paint_of_another_brand(self):
        with self.assertRaisesRegex(prediction.PredictionError, "brands are not mixed"):
            prediction.suggest(self.conn(), "#A3512F", brand=LIQUITEX, locked=[self.gold[0]])

    def test_the_mixer_marks_a_paint_of_another_brand_and_will_not_mix_it(self):
        mixer = self.go(self.window(), "mixer")
        slot = mixer.slot_rows[0]
        slot.set_values(self.gold[0], 50)
        self.assertEqual(slot.state, "wrongbrand")
        self.assertIn(f"not {LIQUITEX}", slot.preview.text())
        mixer.mix()
        self.assertIn("brands are not mixed", mixer.mix_error.text())


class WorkspaceTests(Base):
    def test_each_brand_keeps_its_own_mixer(self):
        window = self.window()
        first = self.go(window, "mixer")
        first.slot_rows[0].set_values(self.liqu[0], 40)
        other = self.go(window, "mixer", GOLDEN)
        self.assertIsNot(other, first)
        self.assertEqual((other.brand, other.slot_rows[0].number.text()), (GOLDEN, ""))
        back = self.go(window, "mixer", LIQUITEX)
        self.assertIs(back, first)
        self.assertEqual(back.slot_rows[0].number.text(), self.liqu[0])

    def test_every_page_that_holds_paints_is_separate_per_brand(self):
        window = self.window()
        here = {key: self.go(window, key) for key in PER_BRAND_PAGES}
        for key in PER_BRAND_PAGES:
            self.assertIsNot(self.go(window, key, GOLDEN), here[key], key)
            self.assertIs(self.go(window, key, LIQUITEX), here[key], key)

    def test_a_recipe_does_not_follow_you_to_another_brand(self):
        window = self.window()
        page = self.go(window, "prediction")
        page.set_target("#A3512F")
        page.suggest()
        page.wait_for_search()
        self.assertTrue(page.ingredients)
        self.assertFalse(self.go(window, "prediction", GOLDEN).ingredients)
        self.assertTrue(self.go(window, "prediction", LIQUITEX).ingredients)

    def test_compare_is_one_page_for_all_brands(self):
        window = self.window()
        here = self.go(window, "compare")
        self.assertIs(self.go(window, "compare", GOLDEN), here)

    def test_nothing_but_the_library_lists_changes_the_brand(self):
        window = self.window()
        library_page = self.go(window, "library")
        window.navigate("library", number=self.gold[0])
        self.assertEqual(library_page.brand_combo.currentText(), LIQUITEX)
        self.assertFalse(library_page.show_color(self.gold[0]))
        self.assertEqual(self.sql("SELECT active_brand FROM settings")[0][0], LIQUITEX)

    def test_moving_a_color_to_another_brand_does_not_follow_it(self):
        window = self.window()
        page = self.go(window, "library")
        number = page.table.selected_number()
        told = []
        page._tell = lambda title, text: told.append(text)

        def move(_dialog):
            self.sql("UPDATE colors SET brand = ? WHERE number = ?", GOLDEN, number)
            _dialog.saved_number = number
            return True
        page._run_dialog = move
        page.edit_selected()
        self.assertEqual((page.brand_combo.currentText(), self.sql("SELECT active_brand FROM settings")[0][0]),
                         (LIQUITEX, LIQUITEX))
        self.assertIn(GOLDEN, told[0])

    def test_a_brand_with_no_colors_left_stays_the_working_one(self):
        self.sql("DELETE FROM colors WHERE brand = ?", LIQUITEX)
        window = self.window()
        page = self.go(window, "library")
        self.assertEqual(page.brand_combo.currentText(), LIQUITEX)
        self.assertEqual(page.table.table_model.rowCount(), 0)
        for key in ("palette", "prediction", "mixer", "project", "shades", "harmony", "color_wheel"):
            self.assertEqual(self.go(window, key).brand, LIQUITEX, key)
        self.go(window, "library").brand_combo.setCurrentText(GOLDEN)
        self.assertEqual(self.go(window, "mixer").brand, GOLDEN)

    def test_a_project_of_the_brand_just_left_is_closed(self):
        self.sql("INSERT INTO projects (name, brand, created_at) VALUES ('Harbor', ?, '2026-01-01')", LIQUITEX)
        window = self.window()
        projects = self.go(window, "project")
        self.assertTrue(projects.show_detail(self.sql("SELECT id FROM projects WHERE name = 'Harbor'")[0][0]))
        self.assertIsNone(self.go(window, "project", GOLDEN).detail)


class ListsTests(Base):
    def setUp(self):
        super().setUp()
        for start, brand_numbers in (("L", self.liqu), ("G", self.gold)):
            self.sql("INSERT INTO shades_exports (start_number, start_name, end_number, end_name, steps_count, created_at) "
                     "VALUES (?, ?, ?, 'Zed', 20, '2026-01-01')", brand_numbers[0], f"{start}-set", brand_numbers[1])

    def test_saved_shade_sets_are_the_working_brands(self):
        names = [r["start_name"] for r in shades.list_saved(self.conn(), brand=LIQUITEX)]
        self.assertEqual(names, ["L-set"])
        page = self.go(self.window(), "shades")
        self.assertEqual([r["start_name"] for r in page.saved_entries()], ["L-set"])

    def test_a_set_whose_start_color_is_gone_is_not_lost(self):
        self.sql("DELETE FROM colors WHERE number = ?", self.gold[0])
        self.assertIn("G-set", [r["start_name"] for r in shades.list_saved(self.conn(), brand=LIQUITEX)])

    def test_search_stays_in_the_working_brand_and_follows_a_change(self):
        window = self.window()
        page = self.go(window, "search")
        page.box.setText("White")
        page.run()
        numbers = [r["target"]["number"] for r in page.last["library"]]
        self.assertTrue(numbers)
        self.assertLessEqual(set(numbers), set(self.liqu))
        self.assertEqual([r["label"] for r in page.last["shades"]], [])
        self.assertIn(LIQUITEX, page.context_label.text())
        page = self.go(window, "search", GOLDEN)
        self.assertLessEqual({r["target"]["number"] for r in page.last["library"]}, set(self.gold))
        self.assertIn(GOLDEN, page.context_label.text())

    def test_core_search_without_a_brand_still_searches_everything(self):
        found = {r["target"]["number"] for r in search.run_search(self.conn(), "White")["library"]}
        self.assertTrue(found & set(self.gold) and found & set(self.liqu))


class IgnoreCustomTests(Base):
    def test_it_is_remembered_between_runs(self):
        window = self.window()
        self.assertTrue(window.context.state.ignore_custom_colors, "on until the person turns it off")
        self.go(window, "mixer").ignore_custom.setChecked(False)
        self.assertEqual(self.sql("SELECT ignore_custom_colors FROM settings")[0][0], 0)
        again = self.window()
        self.assertFalse(again.context.state.ignore_custom_colors)
        self.assertFalse(self.go(again, "prediction").ignore_custom.isChecked())
        again.context.state.ignore_custom_colors = True
        self.assertTrue(self.window().context.state.ignore_custom_colors)


if __name__ == "__main__":
    unittest.main()
