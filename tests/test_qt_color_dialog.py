# rev 1.0
"""New Color / Edit Color dialog and the Library's add, edit and delete (step 4b)."""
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
from PySide6.QtWidgets import QDialog

from colorbench.core import color_edit
from colorbench.core import colors as core_colors
from colorbench.qt import main as qt_main
from colorbench.qt.color_dialog import ColorDialog
from colorbench.qt.library_page import LibraryPage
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
        self.ctx = AppContext(self.db, AppState())

    def row(self, number):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.row_factory = sqlite3.Row
            r = conn.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone()
            return dict(r) if r else None

    def sql(self, query, *args):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(query, args).fetchall()

    def dialog(self, number=None, brand="Golden Heavy Body", medium="Acrylic"):
        d = ColorDialog(self.ctx, number, default_brand=brand, default_medium=medium)
        self.addCleanup(d.deleteLater)
        return d

    @staticmethod
    def type_into(d, key, text):
        d.fields[key].setText(text)
        d.fields[key].textEdited.emit(text)


class EditDialogTests(Base):
    def test_loads_every_field_of_the_color(self):
        r = self.row("1-4")
        d = self.dialog("1-4")
        self.assertEqual(d.fields["name"].text(), r["name"])
        self.assertEqual(d.fields["pigment_code"].text(), r["pigment_code"])
        self.assertEqual(d.fields["hex_value"].text(), r["hex_value"])
        self.assertEqual(d.fields["brand"].currentData(), r["brand"])
        self.assertEqual(d.fields["family"].currentData(), r["family"])
        self.assertEqual(d.fields["item_number"].text(), str(r["item_number"]))
        self.assertEqual(d.fields["series"].text(), "1")
        self.assertIn("Not verified", d.cal_status.text())

    def test_save_is_disabled_until_something_changes(self):
        d = self.dialog("1-4")
        self.assertFalse(d.save_button.isEnabled())
        self.type_into(d, "name", "Viridian Renamed")
        self.assertTrue(d.save_button.isEnabled())
        self.type_into(d, "name", "")
        self.assertFalse(d.save_button.isEnabled(), "a blank name cannot be saved")

    def test_saving_an_edit_writes_it_and_keeps_the_pigment(self):
        before = self.row("1-4")
        d = self.dialog("1-4")
        got = []
        d.saved.connect(got.append)
        self.type_into(d, "name", "Viridian Renamed")
        self.assertTrue(d.save())
        after = self.row("1-4")
        self.assertEqual(after["name"], "Viridian Renamed")
        self.assertEqual(after["pigment_code"], before["pigment_code"])
        self.assertEqual((after["lab_l"], after["hex_value"]), (before["lab_l"], before["hex_value"]))
        self.assertEqual(got, ["1-4"])
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log")[0][0], 0, "an edit is not logged as an added color")

    def test_changing_the_hex_updates_the_preview_family_and_clears_the_catalog_lab(self):
        d = self.dialog("1-4")
        self.type_into(d, "hex_value", "#ff0000")
        self.assertEqual(d.preview_hex.text(), "#FF0000")
        self.assertIn("#FF0000".lower(), d.swatch.styleSheet().lower())
        d.set_field("family", "", user=True)
        self.assertTrue(d.save())
        r = self.row("1-4")
        self.assertEqual(r["hex_value"], "#FF0000")
        self.assertEqual(r["family"], "reds")
        self.assertIsNone(r["lab_l"])

    def test_invalid_hex_is_reported_and_nothing_is_written(self):
        before = self.row("1-4")
        d = self.dialog("1-4")
        self.type_into(d, "hex_value", "teal")
        self.assertFalse(d.save())
        self.assertTrue(d.error_label.isVisibleTo(d) or d.error_label.text())
        self.assertIn("not a valid hex", d.error_label.text())
        self.assertEqual(self.row("1-4"), before)
        self.assertNotEqual(d.result(), QDialog.DialogCode.Accepted)

    def test_invalid_number_names_the_field(self):
        d = self.dialog("1-4")
        self.type_into(d, "gloss", "shiny")
        self.type_into(d, "series", "2.5")
        self.assertFalse(d.save())
        self.assertIn("Gloss must be a number", d.error_label.text())
        self.assertIn("Series must be a whole number", d.error_label.text())

    def test_clearing_a_paint_field_clears_it_in_the_database(self):
        d = self.dialog("1-4")
        self.type_into(d, "viscosity", "")
        self.assertTrue(d.save())
        self.assertIsNone(self.row("1-4")["viscosity"])

    def test_cancel_with_changes_asks_first(self):
        d = self.dialog("1-4")
        self.type_into(d, "name", "Changed")
        with mock.patch.object(QDialog, "reject") as closing_it:
            with mock.patch.object(ColorDialog, "_confirm_discard", return_value=False) as ask:
                d.reject()
            ask.assert_called_once()
            closing_it.assert_not_called()
            with mock.patch.object(ColorDialog, "_confirm_discard", return_value=True):
                d.reject()
            closing_it.assert_called_once()
        self.assertNotEqual(self.row("1-4")["name"], "Changed")

    def test_cancel_without_changes_does_not_ask(self):
        d = self.dialog("1-4")
        with mock.patch.object(QDialog, "reject") as closing_it:
            with mock.patch.object(ColorDialog, "_confirm_discard", side_effect=AssertionError("asked")):
                d.reject()
        closing_it.assert_called_once()

    def test_a_brand_missing_from_the_managed_list_is_kept(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE colors SET brand = 'Old Brand' WHERE number = '1-4'")
            conn.commit()
        d = self.dialog("1-4")
        self.assertEqual(d.fields["brand"].currentData(), "Old Brand")
        self.type_into(d, "name", "X")
        d.save()
        self.assertEqual(self.row("1-4")["brand"], "Old Brand")

    def test_colorimeter_reading_computes_the_hex(self):
        d = self.dialog("1-4")
        for edit, v in zip(d.lab, ("50", "0", "0")):
            edit.setText(v)
            edit.textEdited.emit(v)
        self.assertEqual(d.fields["hex_value"].text(), "#777777")
        self.assertTrue(d.save_button.isEnabled())

    def test_out_of_range_reading_is_reported(self):
        d = self.dialog("1-4")
        for edit, v in zip(d.lab, ("150", "0", "0")):
            edit.setText(v)
            edit.textEdited.emit(v)
        self.assertIn("L must be", d.error_label.text())
        self.assertNotEqual(d.fields["hex_value"].text(), "#777777")

    def test_munsell_from_hex_button(self):
        d = self.dialog("1-4")
        d.munsell_button.click()
        self.assertRegex(d.fields["munsell"].text(), r"^\d+(\.\d+)? [A-Z]+ \d")
        self.assertTrue(d.dirty)

    def test_a_vanished_color_cannot_be_opened_or_saved(self):
        with self.assertRaises(color_edit.NotFound):
            self.dialog("99-99999")
        d = self.dialog("1-4")
        self.type_into(d, "name", "X")
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("DELETE FROM colors WHERE number = '1-4'")
            conn.commit()
        self.assertFalse(d.save())
        self.assertIn("no longer exists", d.error_label.text())


class NewDialogTests(Base):
    def test_inherits_brand_and_medium_and_needs_a_name(self):
        d = self.dialog(None, brand="Liquitex Basics Acrylic", medium="Acrylic")
        self.assertEqual((d.fields["brand"].currentData(), d.fields["medium"].currentData()), ("Liquitex Basics Acrylic", "Acrylic"))
        self.assertFalse(d.fields["brand"].isEnabled())
        self.assertFalse(d.fields["medium"].isEnabled())
        self.assertFalse(d.save_button.isEnabled())
        self.type_into(d, "name", "Anything")
        self.assertTrue(d.save_button.isEnabled())

    def test_typing_a_golden_name_suggests_the_paint_data(self):
        d = self.dialog(None)
        self.type_into(d, "name", "Cadmium Red Light")
        d.apply_suggestions()
        g = color_edit.guess_defaults("Cadmium Red Light")
        self.assertEqual(d.fields["hex_value"].text(), g["hex_value"])
        self.assertEqual(d.fields["pigment_code"].text(), g["pigment_code"])
        self.assertTrue(d.fields["munsell"].text())
        self.assertIn("Golden", d.preview_hint.text())

    def test_suggestions_never_overwrite_what_you_typed(self):
        d = self.dialog(None)
        self.type_into(d, "hex_value", "#123456")
        self.type_into(d, "name", "Cadmium Red Light")
        d.apply_suggestions()
        self.assertEqual(d.fields["hex_value"].text(), "#123456")
        self.assertNotEqual(d.fields["pigment_code"].text(), "")
        self.type_into(d, "name", "Totally Unknown Thing")
        d.apply_suggestions()
        self.assertEqual(d.fields["hex_value"].text(), "#123456")
        self.assertEqual(d.fields["pigment_code"].text(), "", "an untouched suggestion goes away with the match")

    def test_save_creates_a_custom_mix_logs_it_and_returns_the_number(self):
        d = self.dialog(None)
        self.type_into(d, "name", "My Teal")
        d.apply_suggestions()
        self.type_into(d, "hex_value", "#1A8C7E")
        self.assertTrue(d.save())
        r = self.row(d.saved_number)
        self.assertEqual((r["name"], r["brand"], r["medium"], r["hex_value"], r["is_custom_mix"], r["in_brand_library"]),
                         ("My Teal", "Golden Heavy Body", "Acrylic", "#1A8C7E", 1, 1))
        self.assertEqual(self.sql("SELECT event_type, label FROM activity_log"), [("color_added", "My Teal (Golden Heavy Body)")])

    def test_a_golden_match_keeps_its_catalog_lab(self):
        d = self.dialog(None)
        self.type_into(d, "name", "Cadmium Red Light")
        d.apply_suggestions()
        self.assertTrue(d.save())
        self.assertIsNotNone(self.row(d.saved_number)["lab_l"])

    def test_cancel_leaves_no_trace(self):
        d = self.dialog(None)
        self.type_into(d, "name", "Never Kept")
        d.apply_suggestions()
        with mock.patch.object(ColorDialog, "_confirm_discard", return_value=True):
            d.reject()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE name = 'Never Kept'")[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log")[0][0], 0)

    def test_a_cleared_hex_is_refused(self):
        d = self.dialog(None)
        self.type_into(d, "name", "X")
        d.apply_suggestions()
        self.type_into(d, "hex_value", "")
        self.assertFalse(d.save())
        self.assertIn("hex", d.error_label.text().lower())


class LibraryActionTests(Base):
    def page(self):
        p = LibraryPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.refresh()
        return p

    def accept_with(self, page, fill):
        """Replace the modal exec() with a scripted person."""
        def run(dialog):
            fill(dialog)
            return dialog.save()
        return mock.patch.object(page, "_run_dialog", side_effect=run)

    def test_new_color_appears_selected_even_behind_a_family_filter(self):
        p = self.page()
        p.family_combo.setCurrentText("whites")

        def fill(d):
            TestBase.type_into(d, "name", "Zzz New Color")
            TestBase.type_into(d, "hex_value", "#223344")
        TestBase = Base
        with self.accept_with(p, fill):
            p.new_color()
        self.assertEqual(p.family_combo.currentText(), "All")
        self.assertEqual(p.inspector.color["name"], "Zzz New Color")
        self.assertEqual(p.count_label.text(), "Showing 129 of 865 colors")

    def test_new_color_while_the_dialog_is_cancelled_changes_nothing(self):
        p = self.page()
        with mock.patch.object(p, "_run_dialog", return_value=False):
            p.new_color()
        self.assertEqual(p.count_label.text(), "Showing 128 of 864 colors")

    def test_edit_selected_updates_the_table_and_inspector(self):
        p = self.page()
        p.table.select_number("1-4")

        def fill(d):
            Base.type_into(d, "name", "Edited In Place")
        with self.accept_with(p, fill):
            p.edit_selected()
        self.assertEqual(p.table.selected_number(), "1-4")
        self.assertEqual(p.inspector.name_label.text(), "Edited In Place")

    def test_edit_of_a_color_that_vanished_refreshes_instead_of_crashing(self):
        p = self.page()
        p.table.select_number("1-4")
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("DELETE FROM colors WHERE number = '1-4'")
            conn.commit()
        with mock.patch("colorbench.qt.library_page.QMessageBox.information") as info:
            p.edit_selected()
        info.assert_called_once()
        self.assertNotIn("1-4", [c["number"] for c in p.table.table_model.colors])

    def test_delete_asks_and_declining_keeps_the_color(self):
        p = self.page()
        p.table.select_number("1-3")
        with mock.patch.object(p, "_confirm", return_value=False) as ask:
            p.delete_selected()
        ask.assert_called_once()
        self.assertIsNotNone(self.row("1-3"))

    def test_delete_removes_the_color_logs_it_and_selects_a_neighbour(self):
        p = self.page()
        p.table.select_number("1-3")
        with mock.patch.object(p, "_confirm", return_value=True):
            p.delete_selected()
        self.assertIsNone(self.row("1-3"))
        self.assertEqual(p.table.selected_number(), "1-4")
        self.assertEqual(self.sql("SELECT event_type FROM activity_log")[-1][0], "color_deleted")
        self.assertEqual(p.count_label.text(), "Showing 127 of 863 colors")

    def test_the_delete_prompt_tells_what_goes_with_the_color(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES ('1-3', 'now', '[]')")
            conn.commit()
        p = self.page()
        p.table.select_number("1-3")
        seen = {}

        def confirm(title, text, detail=""):
            seen.update(text=text, detail=detail)
            return False
        with mock.patch.object(p, "_confirm", side_effect=confirm):
            p.delete_selected()
        self.assertIn("(1-3)", seen["text"])
        self.assertIn("1 saved recipe", seen["detail"])

    def test_a_color_in_use_is_refused_with_where_it_is_used(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES ('1-5', 'now', ?)",
                         ('[{"number": "1-3", "name": "x"}]',))
            conn.commit()
        p = self.page()
        p.table.select_number("1-3")
        with mock.patch.object(p, "_confirm") as ask, mock.patch.object(p, "_tell") as tell:
            p.delete_selected()
        ask.assert_not_called()
        self.assertIn("(#1-5)", tell.call_args.args[1])
        self.assertIsNotNone(self.row("1-3"))

    def test_deleting_the_last_visible_color_clears_the_inspector(self):
        p = self.page()
        p.search.setText("zinc white")
        self.assertEqual(len(p.table.table_model.colors), 1)
        with mock.patch.object(p, "_confirm", return_value=True):
            p.delete_selected()
        self.assertIsNone(p.inspector.color)

    def test_sidebar_new_color_opens_the_dialog_over_the_library(self):
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.deleteLater)
        w.show_page("library")
        opened = []
        with mock.patch.object(LibraryPage, "_run_dialog", side_effect=lambda d: opened.append(d) or False):
            w.show_page("new_color")
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].is_new)
        self.assertEqual(w.current_key(), "library")


class DescribeDependentsTests(unittest.TestCase):
    def test_lines(self):
        removed, kept = core_colors.describe_dependents(
            {"recipes": 2, "project_memberships": 1, "extraction_links": 3, "ingredient_references": 4, "card_exports": 0})
        self.assertEqual(removed, ["2 saved recipe(s) for this color", "its place in 1 project(s)"])
        self.assertEqual(len(kept), 2)
        self.assertEqual(core_colors.describe_dependents({}), ([], []))


if __name__ == "__main__":
    unittest.main()
