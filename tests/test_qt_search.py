# rev 1.1
"""The Search page (Qt migration step 4d)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings, Qt

from colorbench.qt import main as qt_main
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.search_page import SearchPage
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
            c.execute("UPDATE colors SET is_custom_mix = 1, name = 'Sunset Mix' WHERE number = '1-6'")
            c.execute("INSERT INTO projects (id, name, brand, notes) VALUES (1, 'Harbour Sunset', 'Golden Heavy Body', '')")
            c.execute("INSERT INTO shades_exports (start_number, start_name, end_number, end_name, steps_count, project_id) "
                      "VALUES (1, 'Zinc White', 2, 'Yellow Oxide', 7, NULL)")
            c.commit()
        self.ctx = AppContext(self.db, AppState())
        self.calls = []
        self.ctx.navigator = lambda key, **kw: self.calls.append((key, kw))

    def page(self):
        p = SearchPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(900, 700)
        return p

    def search(self, p, text, area="all"):
        p.area.setCurrentIndex(p.area.findData(area))
        p.box.setText(text)
        p.run()


class PageTests(Base):
    def test_all_areas_show_section_headings_only_for_nonempty_categories(self):
        p = self.page()
        self.search(p, "sunset")
        heads = [p.results.item(i).text() for i in range(p.results.count())
                 if p.results.item(i).data(Qt.ItemDataRole.UserRole) is None]
        self.assertEqual(heads, ["Custom", "Projects"])
        self.assertEqual(p.message.text(), "2 results.")
        self.assertEqual(p.result_labels(), ["#1-6 — Sunset Mix", "Harbour Sunset"])

    def test_a_single_area_has_no_headings(self):
        p = self.page()
        self.search(p, "zinc", "shades")
        self.assertEqual(p.results.count(), 1)
        self.assertEqual(p.result_labels(), ["Zinc White → Yellow Oxide"])
        self.assertIn("7 steps", p.results.item(0).text())

    def test_first_result_is_preselected_and_swatch_icon_shown(self):
        p = self.page()
        self.search(p, "sunset")
        self.assertEqual(p.results.currentItem().text().split("\n")[0], "#1-6 — Sunset Mix")
        self.assertFalse(p.results.item(1).icon().isNull())

    def test_empty_term_and_no_results_messages(self):
        p = self.page()
        self.search(p, "   ")
        self.assertEqual(p.message.text(), "Type something to search.")
        self.assertEqual(p.results.count(), 0)
        self.search(p, "qqqqzzz")
        self.assertEqual(p.message.text(), "No results.")
        self.assertEqual(p.results.count(), 0)

    def test_enter_and_button_both_search(self):
        p = self.page()
        p.box.setText("zinc")
        p.box.returnPressed.emit()
        self.assertGreater(p.results.count(), 0)
        p.results.clear()
        p.button.click()
        self.assertGreater(p.results.count(), 0)

    def test_hex_search(self):
        p = self.page()
        self.search(p, "#F2F4", "library")
        self.assertEqual(p.result_labels()[0].split(" — ")[0], "#1-1")

    def test_opening_results_navigates(self):
        p = self.page()
        self.search(p, "sunset")
        p.results.itemActivated.emit(p.results.item(1))
        self.assertEqual(self.calls[-1], ("library", {"number": "1-6"}))
        p.results.itemActivated.emit(p.results.item(3))
        self.assertEqual(self.calls[-1], ("project", {"id": 1}))
        self.search(p, "zinc white", "shades")
        p.results.itemDoubleClicked.emit(p.results.item(0))
        self.assertEqual(self.calls[-1], ("shades", {"id": 1}))

    def test_activating_a_heading_does_nothing(self):
        p = self.page()
        self.search(p, "sunset")
        p.results.itemActivated.emit(p.results.item(0))
        self.assertEqual(self.calls, [])

    def test_unreadable_database_shows_a_message(self):
        self.db.write_bytes(b"not a database" * 40)
        p = self.page()
        self.search(p, "zinc")
        self.assertIn("Could not search", p.message.text())


class MainWindowTests(Base):
    def test_another_brand_is_searched_only_once_it_is_chosen(self):
        with closing(sqlite3.connect(self.db)) as c:
            other = c.execute("SELECT number, name, brand, medium FROM colors WHERE brand != 'Golden Heavy Body' LIMIT 1").fetchone()
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.deleteLater)
        w.show_page("search")
        page = w.pages["search"]
        self.assertIsInstance(page, SearchPage)
        self.search(page, other[1], "library")
        self.assertFalse(any(page.results.item(i).text().startswith(f"#{other[0]} ") for i in range(page.results.count())))
        w.show_page("library")
        w.pages["library"].brand_combo.setCurrentText(other[2])
        w.show_page("search")
        row = next(i for i in range(page.results.count()) if page.results.item(i).text().startswith(f"#{other[0]} "))
        page.results.itemActivated.emit(page.results.item(row))
        self.assertEqual(w.current_key(), "library")
        self.assertEqual(w.pages["library"].table.selected_number(), other[0])
        self.assertEqual(w.pages["library"].brand_combo.currentText(), other[2])


if __name__ == "__main__":
    unittest.main()
