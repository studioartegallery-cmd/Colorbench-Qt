# rev 1.1
"""The Qt Library page (step 4a), driven headless."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QCoreApplication, QSettings, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLabel

from colorbench.core import library
from colorbench.qt import main as qt_main
from colorbench.qt.color_inspector import badges_for, fields_for, origin_for
from colorbench.qt.library_page import LibraryPage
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


class LibraryPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.state = AppState()
        self.page = self.open_page()

    def open_page(self):
        page = LibraryPage(AppContext(self.db, self.state))
        self.addCleanup(page.deleteLater)
        page.resize(1300, 800)
        page.refresh()
        return page

    def numbers(self, page=None):
        return [c["number"] for c in (page or self.page).table.table_model.colors]

    def stored_context(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute("SELECT active_medium, active_brand FROM settings WHERE id = 1").fetchone()

    # --- loading and filtering --------------------------------------
    def test_opens_on_the_remembered_context_with_the_first_color_selected(self):
        p = self.page
        self.assertEqual((p.medium, p.brand), ("Acrylic", "Golden Heavy Body"))
        self.assertEqual(p.count_label.text(), "Showing 128 of 864 colors")
        self.assertEqual(p.table.selected_number(), self.numbers()[0])
        self.assertEqual(p.inspector.color["number"], self.numbers()[0])

    def test_changing_medium_narrows_brands_and_is_remembered(self):
        p = self.page
        p.medium_combo.setCurrentText("Oil")
        oil_brands = [p.brand_combo.itemText(i) for i in range(p.brand_combo.count())]
        self.assertEqual(oil_brands, p.index.brands_for("Oil"))
        self.assertNotIn("Golden Heavy Body", oil_brands)
        self.assertEqual(tuple(self.stored_context()), ("Oil", oil_brands[0]))
        reopened = self.open_page()
        self.assertEqual((reopened.medium, reopened.brand), ("Oil", oil_brands[0]))
        self.assertTrue(all(c["medium_effective"] == "Oil" for c in reopened.table.table_model.colors))

    def test_go_to_bottom_and_top_select_the_ends_of_the_list_and_scroll_to_them(self):
        p = self.page
        p.show()
        bar = p.table.verticalScrollBar()
        p.bottom_button.click()
        QCoreApplication.processEvents()
        self.assertEqual(p.table.selected_number(), self.numbers()[-1])
        self.assertEqual(p.inspector.color["number"], self.numbers()[-1])
        self.assertEqual(bar.value(), bar.maximum())
        self.assertGreater(bar.maximum(), 0)
        p.top_button.click()
        QCoreApplication.processEvents()
        self.assertEqual(p.table.selected_number(), self.numbers()[0])
        self.assertEqual(bar.value(), bar.minimum())

    def test_go_to_buttons_are_off_when_nothing_is_listed(self):
        self.page.search.setText("no such color anywhere")
        self.assertFalse(self.page.top_button.isEnabled() or self.page.bottom_button.isEnabled())

    def test_changing_brand_is_remembered(self):
        p = self.page
        p.brand_combo.setCurrentText("Liquitex Basics Acrylic")
        self.assertEqual(tuple(self.stored_context()), ("Acrylic", "Liquitex Basics Acrylic"))
        self.assertTrue(all(c["brand"] == "Liquitex Basics Acrylic" for c in p.table.table_model.colors))

    def test_search_and_family_are_transient_and_reset_keeps_the_context(self):
        p = self.page
        p.brand_combo.setCurrentText("Liquitex Basics Acrylic")
        total = len(self.numbers())
        p.search.setText("blue")
        self.assertLess(len(self.numbers()), total)
        p.family_combo.setCurrentText("blues")
        self.assertTrue(all(c["family"] == "blues" for c in p.table.table_model.colors))
        p.reset_filters()
        self.assertEqual(p.search.text(), "")
        self.assertEqual(p.family_combo.currentText(), "All")
        self.assertEqual(len(self.numbers()), total)
        self.assertEqual((p.medium, p.brand), ("Acrylic", "Liquitex Basics Acrylic"))
        self.assertEqual(tuple(self.stored_context()), ("Acrylic", "Liquitex Basics Acrylic"))

    def test_no_match_shows_a_message_and_clears_the_inspector(self):
        p = self.page
        p.search.setText("zzzzqqqq")
        self.assertEqual(p.stack.currentIndex(), 1)
        self.assertEqual(p.message.text(), "No colors match the current filters.")
        self.assertEqual(p.count_label.text(), "Showing 0 of 864 colors")
        self.assertIsNone(p.inspector.color)
        p.search.clear()
        self.assertEqual(p.stack.currentIndex(), 0)
        self.assertIsNotNone(p.inspector.color)

    def test_selection_survives_a_filter_that_still_shows_it(self):
        p = self.page
        target = self.numbers()[5]
        p.table.select_number(target)
        p.search.setText(p.table.table_model.colors[5]["name"][:4])
        self.assertEqual(p.table.selected_number(), target)

    def test_selection_moves_to_the_first_row_when_hidden_by_a_filter(self):
        p = self.page
        p.table.select_number(self.numbers()[5])
        p.family_combo.setCurrentText("whites")
        self.assertEqual(p.table.selected_number(), self.numbers()[0])

    def test_empty_library_message(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("DELETE FROM colors")
            conn.commit()
        p = self.open_page()
        self.assertEqual(p.message.text(), "The library is empty. Add a color with New Color.")
        self.assertEqual(p.stack.currentIndex(), 1)
        self.assertIsNone(p.inspector.color)

    def test_unreadable_database_shows_a_message_instead_of_crashing(self):
        self.db.write_bytes(b"this is not a database" * 50)
        p = self.open_page()
        self.assertIn("could not be read", p.message.text())
        self.assertEqual(p.stack.currentIndex(), 1)

    def test_refresh_picks_up_changes_made_elsewhere(self):
        before = len(self.numbers())
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("INSERT INTO colors (number, name, brand, family, hex_value, medium) "
                         "VALUES ('1-9999', 'New one', 'Golden Heavy Body', 'blues', '#123456', 'Acrylic')")
            conn.commit()
        self.page.refresh()
        self.assertEqual(len(self.numbers()), before + 1)
        self.assertIn("1-9999", self.numbers())

    def test_refresh_keeps_selection_and_filters(self):
        p = self.page
        p.family_combo.setCurrentText("blues")
        keep = self.numbers()[2]
        p.table.select_number(keep)
        p.refresh()
        self.assertEqual(p.family_combo.currentText(), "blues")
        self.assertEqual(p.table.selected_number(), keep)

    # --- sorting ------------------------------------------------------
    def test_header_click_sorts_and_toggles_direction(self):
        p = self.page
        p._on_header_clicked(2)
        names = [c["name"].casefold() for c in p.table.table_model.colors]
        self.assertEqual(names, sorted(names))
        p._on_header_clicked(2)
        names = [c["name"].casefold() for c in p.table.table_model.colors]
        self.assertEqual(names, sorted(names, reverse=True))
        p._on_header_clicked(1)
        keys = [library.number_key(n) for n in self.numbers()]
        self.assertEqual(keys, sorted(keys))

    def test_swatch_and_status_headers_do_not_sort(self):
        p = self.page
        order = self.numbers()
        p._on_header_clicked(0)
        p._on_header_clicked(6)
        self.assertEqual(self.numbers(), order)

    # --- shared flag ----------------------------------------------------
    def test_ignore_custom_checkbox_and_shared_state_stay_in_sync(self):
        p = self.page
        self.assertTrue(p.ignore_custom.isChecked())
        p.ignore_custom.setChecked(False)
        self.assertFalse(self.state.ignore_custom_colors)
        self.state.ignore_custom_colors = True
        self.assertTrue(p.ignore_custom.isChecked())

    def test_a_second_library_page_sees_the_same_flag(self):
        self.state.ignore_custom_colors = False
        self.assertFalse(self.open_page().ignore_custom.isChecked())

    # --- inspector ----------------------------------------------------------
    def test_inspector_shows_the_selected_color(self):
        p = self.page
        c = p.table.table_model.colors[3]
        p.table.select_number(c["number"])
        self.assertEqual(p.inspector.number_label.text(), c["number"])
        self.assertEqual(p.inspector.name_label.text(), c["name"])
        self.assertIn(c["brand"], p.inspector.origin_label.text())

    def test_inspector_never_stacks_old_sections_under_new_ones(self):
        p = self.page
        for i in (1, 2, 3, 2, 1):
            p.table.selectRow(i)
        titles = [w.text() for w in p.inspector.findChildren(QLabel) if w.text().isupper() and w.isVisibleTo(p.inspector)]
        self.assertEqual(sorted(t for t in titles if t in ("COLOR VALUES", "PAINT PROPERTIES", "RECORD")),
                         ["COLOR VALUES", "PAINT PROPERTIES", "RECORD"])

    def test_copy_hex_puts_the_hex_on_the_clipboard(self):
        p = self.page
        got = []
        p.inspector.copied.connect(got.append)
        p.inspector.copy_button.click()
        self.assertEqual(QGuiApplication.clipboard().text(), p.inspector.color["hex_value"])
        self.assertEqual(got, [p.inspector.color["hex_value"]])

    def test_table_renders_with_badges(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE colors SET is_custom_mix = 1 WHERE number = (SELECT number FROM colors WHERE brand='Golden Heavy Body' LIMIT 1)")
            conn.execute("UPDATE colors SET verified_at = '2026-01-02T03:04:05' WHERE number = (SELECT number FROM colors WHERE brand='Golden Heavy Body' LIMIT 1 OFFSET 1)")
            conn.commit()
        self.page.refresh()
        self.page.show()
        image = self.page.table.viewport().grab().toImage()
        self.assertGreater(image.width(), 400)
        model = self.page.table.table_model
        self.assertEqual(model.data(model.index(0, 6)), "M")
        self.assertEqual(model.data(model.index(1, 6)), "✓")
        self.assertIn("Custom mix", model.data(model.index(0, 0), Qt.ItemDataRole.ToolTipRole))


class InspectorFieldTests(unittest.TestCase):
    def test_empty_values_are_left_out(self):
        c = {"number": "1-1", "name": "X", "hex_value": "#102030", "brand": "B", "medium": None,
             "pigment_code": None, "family": "", "lab_l": None}
        sections = dict(fields_for(c))
        labels = [row[0] for row in sections["Color values"]]
        self.assertEqual(labels, ["Hex", "RGB", "Lab (D65)"])
        self.assertEqual(sections["Paint properties"], [])
        record = dict((r[0], r[1]) for r in sections["Record"])
        self.assertEqual(record["Medium"], "Acrylic")
        self.assertEqual(record["Source"], "Manufacturer")

    def test_rgb_and_stored_lab(self):
        c = {"hex_value": "#102030", "lab_l": 10.04, "lab_a": -1.0, "lab_b": 2.55}
        rows = {r[0]: r[1] for _, section in fields_for(c) for r in section}
        self.assertEqual(rows["RGB"], "16, 32, 48")
        self.assertEqual(rows["Lab (D65)"], "10.0 · -1.0 · 2.5")

    def test_source_and_badges(self):
        self.assertEqual(badges_for({"verified_at": "x", "is_custom_mix": 1, "is_extracted": 1, "is_basic": 1}),
                         ["Verified", "Custom mix", "Extracted", "Basic set"])
        rec = {r[0]: r[1] for _, s in fields_for({"hex_value": "#000000", "is_extracted": 1}) for r in s}
        self.assertEqual(rec["Source"], "Image extraction")
        self.assertEqual(origin_for({"pigment_code": "PW4", "brand": "B", "medium": "Oil"}), "PW4 · B · Oil")

    def test_a_bad_date_is_shown_as_is(self):
        rec = {r[0]: r[1] for _, s in fields_for({"hex_value": "#000000", "created_at": "not a date"}) for r in s}
        self.assertEqual(rec["Created"], "not a date")


if __name__ == "__main__":
    unittest.main()
