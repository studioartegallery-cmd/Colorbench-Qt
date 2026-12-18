# rev 1.0
"""The Palette page and the shared color picker (Qt migration step 4c)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QDialog

from colorbench.core import palette as core_palette
from colorbench.qt import main as qt_main
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.qt.mainwindow import MainWindow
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
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE colors SET is_basic = 0")
            conn.execute("UPDATE colors SET is_basic = 1 WHERE number IN ('1-1','1-2','1-3','1-4','1-5')")
            conn.execute("UPDATE colors SET is_basic = 1, is_custom_mix = 1 WHERE number = '1-6'")
            conn.execute("UPDATE colors SET is_basic = 1, is_extracted = 1 WHERE number = '1-7'")
            conn.execute("UPDATE settings SET max_basic_colors = 9")
            conn.commit()
        self.ctx = AppContext(self.db, AppState())

    def page(self):
        p = PalettePage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1300, 800)
        p.refresh()
        return p

    def numbers(self, p, origin):
        return [c["number"] for c in p.tables[origin].table_model.colors]

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(q, a).fetchall()

    @staticmethod
    def choose(number):
        def run(dialog):
            dialog.chosen = number
            return True
        return run


class PageTests(Base):
    def test_three_columns_counts_pill_stats_and_capacity(self):
        p = self.page()
        self.assertEqual(self.numbers(p, "Regular"), ["1-1", "1-2", "1-3", "1-4", "1-5"])
        self.assertEqual(self.numbers(p, "Custom"), ["1-6"])
        self.assertEqual(self.numbers(p, "Extracted"), ["1-7"])
        self.assertEqual(p.pill.text(), "7 / 9 COLORS")
        self.assertEqual(p.count_labels["Regular"].text(), "5 COLORS")
        self.assertEqual(p.count_labels["Custom"].text(), "1 COLOR")
        self.assertEqual([p.stat_labels[k].text() for k in ("visible", "max", "regular", "generated")], ["7", "9", "5", "2"])
        self.assertEqual(p.capacity_copy.text(), "7 of 9 colors of this brand and medium.")
        self.assertEqual(p.capacity_bar.value(), 78)
        self.assertEqual(p.capacity_remaining.text(), "2 places available")
        self.assertIn("Acrylic · Golden Heavy Body", p.context_label.text())
        self.assertTrue(p.add_button.isEnabled())

    def test_only_the_working_context_is_shown(self):
        with closing(sqlite3.connect(self.db)) as conn:
            oil = conn.execute("SELECT number, brand FROM colors WHERE medium='Oil' LIMIT 1").fetchone()
            conn.execute("UPDATE colors SET is_basic = 1 WHERE number = ?", (oil[0],))
            conn.commit()
        p = self.page()
        self.assertNotIn(oil[0], self.numbers(p, "Regular"))
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE settings SET active_medium='Oil', active_brand=?", (oil[1],))
            conn.commit()
        p.refresh()
        self.assertEqual(self.numbers(p, "Regular"), [oil[0]])
        self.assertTrue(p.empty_labels["Custom"].isVisibleTo(p) or not p.tables["Custom"].isVisibleTo(p))
        self.assertEqual(p.pill.text(), "1 / 9 COLORS")

    def test_empty_columns_show_their_note(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE colors SET is_custom_mix = 0, is_extracted = 0")
            conn.commit()
        p = self.page()
        p.show()
        self.assertFalse(p.tables["Custom"].isVisible())
        self.assertTrue(p.empty_labels["Custom"].isVisible())
        self.assertTrue(p.tables["Regular"].isVisible())

    def test_at_capacity_disables_add_new_and_says_so(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE settings SET max_basic_colors = 7")
            conn.commit()
        p = self.page()
        self.assertFalse(p.add_button.isEnabled())
        self.assertEqual(p.capacity_remaining.text(), "Palette is at capacity")
        self.assertIn("remove one to add another", p.note_label.text())
        self.assertEqual(p.capacity_bar.value(), 100)

    def test_selecting_in_one_column_clears_the_others_and_fills_the_inspector(self):
        p = self.page()
        p.tables["Regular"].select_number("1-2")
        self.assertEqual(p.inspector.color["number"], "1-2")
        p.tables["Custom"].select_number("1-6")
        self.assertEqual(p.selected_number(), "1-6")
        self.assertIsNone(p.tables["Regular"].selected_number())
        self.assertEqual(p.inspector.color["number"], "1-6")
        self.assertTrue(p.remove_button.isEnabled())

    def test_actions_are_disabled_with_nothing_selected(self):
        p = self.page()
        self.assertIsNone(p.selected_number())
        self.assertFalse(p.remove_button.isEnabled())
        self.assertFalse(p.edit_button.isEnabled())

    def test_remove_unflags_only_and_keeps_the_color(self):
        p = self.page()
        before = self.sql("SELECT * FROM colors WHERE number = '1-2'")[0]
        p.tables["Regular"].select_number("1-2")
        p.remove_selected()
        self.assertNotIn("1-2", self.numbers(p, "Regular"))
        after = self.sql("SELECT * FROM colors WHERE number = '1-2'")[0]
        self.assertEqual(after[:15], before[:15])
        self.assertEqual(self.sql("SELECT is_basic FROM colors WHERE number='1-2'")[0][0], 0)
        self.assertEqual(p.pill.text(), "6 / 9 COLORS")
        self.assertIsNone(p.inspector.color)

    def test_add_new_offers_only_manufacturer_colors_not_already_in(self):
        p = self.page()
        seen = {}

        def run(dialog):
            seen["choices"] = dialog.choices()
            return False
        with mock.patch.object(p, "_run_dialog", side_effect=run):
            p.add_new()
        nums = set(seen["choices"])
        self.assertTrue(nums)
        self.assertFalse(nums & {"1-1", "1-2", "1-3", "1-4", "1-5", "1-6", "1-7"})
        self.assertTrue(all(n.startswith("1-") for n in nums), "only the working Brand")

    def test_add_new_adds_the_chosen_color_and_selects_it(self):
        p = self.page()
        with mock.patch.object(p, "_run_dialog", side_effect=self.choose("1-20")):
            p.add_new()
        self.assertIn("1-20", self.numbers(p, "Regular"))
        self.assertEqual(p.selected_number(), "1-20")
        self.assertEqual(p.pill.text(), "8 / 9 COLORS")

    def test_cancelling_the_picker_changes_nothing(self):
        p = self.page()
        with mock.patch.object(p, "_run_dialog", return_value=False):
            p.add_new()
        self.assertEqual(p.pill.text(), "7 / 9 COLORS")

    def test_adding_to_a_full_medium_is_refused_with_a_message(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE settings SET max_basic_colors = 7")
            conn.commit()
        p = self.page()
        with mock.patch.object(p, "_message") as msg:
            self.assertEqual(p.add_number("1-20"), core_palette.FULL)
        msg.assert_called_once()
        self.assertIn("maximum of 7", msg.call_args[0][1])
        self.assertEqual(self.sql("SELECT is_basic FROM colors WHERE number='1-20'")[0][0], 0)

    def test_adding_a_vanished_color_says_so(self):
        p = self.page()
        with mock.patch.object(p, "_message") as msg:
            self.assertEqual(p.add_number("99-1"), core_palette.MISSING)
        self.assertIn("no longer exists", msg.call_args[0][1])

    def test_edit_selected_updates_the_row(self):
        p = self.page()
        p.tables["Regular"].select_number("1-3")

        def run(dialog):
            dialog.fields["name"].setText("Renamed In Palette")
            dialog.fields["name"].textEdited.emit("Renamed In Palette")
            return dialog.save()
        with mock.patch.object(p, "_run_dialog", side_effect=run):
            p.edit_selected()
        self.assertEqual(p.inspector.name_label.text(), "Renamed In Palette")
        self.assertEqual(p.selected_number(), "1-3")

    def test_show_in_library_asks_the_navigator(self):
        p = self.page()
        calls = []
        self.ctx.navigator = lambda key, **kw: calls.append((key, kw))
        p.tables["Regular"].select_number("1-4")
        p.show_in_library()
        self.assertEqual(calls, [("library", {"number": "1-4"})])

    def test_ignore_custom_is_shared_with_the_other_pages(self):
        p = self.page()
        p.ignore_custom.setChecked(False)
        self.assertFalse(self.ctx.state.ignore_custom_colors)
        self.ctx.state.ignore_custom_colors = True
        self.assertTrue(p.ignore_custom.isChecked())

    def test_unreadable_database_shows_a_message(self):
        self.db.write_bytes(b"not a database" * 40)
        p = PalettePage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.refresh()
        self.assertIn("could not be read", p.note_label.text())

    def test_page_renders(self):
        p = self.page()
        p.show()
        p.tables["Regular"].selectRow(1)
        self.assertGreater(p.grab().toImage().width(), 800)


class MainWindowIntegrationTests(Base):
    def test_palette_page_is_in_the_window_and_show_in_library_navigates(self):
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.deleteLater)
        w.show_page("palette")
        palette_page = w.pages["palette"]
        self.assertIsInstance(palette_page, PalettePage)
        palette_page.tables["Regular"].select_number("1-4")
        palette_page.show_in_library()
        self.assertEqual(w.current_key(), "library")
        self.assertEqual(w.pages["library"].table.selected_number(), "1-4")

    def test_palette_follows_the_library_context_when_shown_again(self):
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.deleteLater)
        w.show_page("palette")
        self.assertIn("Golden Heavy Body", w.pages["palette"].context_label.text())
        w.show_page("library")
        w.pages["library"].brand_combo.setCurrentText("Liquitex Basics Acrylic")
        w.show_page("palette")
        self.assertIn("Liquitex Basics Acrylic", w.pages["palette"].context_label.text())
        self.assertEqual(w.pages["palette"].tables["Regular"].table_model.colors, [])


class PickerTests(unittest.TestCase):
    COLORS = [
        {"number": "1-1", "name": "Alpha", "brand": "B", "family": "blues", "hex_value": "#0000FF"},
        {"number": "1-2", "name": "Beta", "brand": "B", "family": "blues", "hex_value": "#0000EE"},
        {"number": "1-3", "name": "Gamma", "brand": "B", "family": "reds", "hex_value": "#FF0000"},
    ]

    def search(self, text):
        t = text.lower()
        return [c for c in self.COLORS if t in c["name"].lower()]

    def dialog(self):
        d = ColorPickerDialog(self.search, confirm_text="Add")
        self.addCleanup(d.deleteLater)
        return d

    def test_groups_by_family_with_unselectable_headers(self):
        d = self.dialog()
        texts = [d.list.item(i).text() for i in range(d.list.count())]
        self.assertEqual(texts[0], "Blues")
        self.assertEqual(texts[3], "Reds")
        self.assertEqual(d.choices(), ["1-1", "1-2", "1-3"])
        self.assertFalse(d.list.item(0).flags() & Qt.ItemFlag.ItemIsSelectable)
        self.assertEqual(d.list.currentItem().data(Qt.ItemDataRole.UserRole), "1-1", "first color preselected")

    def test_search_filters_and_empty_result_disables_ok(self):
        d = self.dialog()
        d.box.setText("gam")
        self.assertEqual(d.choices(), ["1-3"])
        d.box.setText("zzz")
        self.assertEqual(d.choices(), [])
        self.assertFalse(d.ok_button.isEnabled())
        self.assertTrue(d.empty.isVisibleTo(d))

    def test_choose_with_the_button_and_with_double_click(self):
        d = self.dialog()
        d.list.setCurrentRow(2)
        d.accept_choice()
        self.assertEqual(d.chosen, "1-2")
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        d2 = self.dialog()
        d2.list.itemDoubleClicked.emit(d2.list.item(4))
        self.assertEqual(d2.chosen, "1-3")

    def test_a_header_cannot_be_chosen(self):
        d = self.dialog()
        d.list.setCurrentRow(0)
        d.accept_choice()
        self.assertIsNone(d.chosen)


if __name__ == "__main__":
    unittest.main()
