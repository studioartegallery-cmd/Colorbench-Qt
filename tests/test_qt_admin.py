# rev 1.0
"""The Admin page (Qt migration step 4q)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings, Qt

from colorbench.core import admin, backups
from colorbench.qt import main as qt_main
from colorbench.qt.admin_page import AdminPage, DangerDialog, MaintenanceDialog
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
        QSettings("ColorBench", "ColorBench").clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET admin_warning_dismissed = 1")
            cols = [r[1] for r in c.execute("PRAGMA table_info(colors)")]
            base = dict(zip(cols, c.execute("SELECT * FROM colors WHERE number='1-9'").fetchone()))
            for num, name, hexv, flag in (("0-1", "Custom One", "#445566", "is_custom_mix"), ("0-2", "Custom Two", "#445567", "is_custom_mix"),
                                          ("0-3", "Extracted One", "#778899", "is_extracted")):
                row = dict(base); row.update(number=num, name=name, hex_value=hexv, is_custom_mix=0, is_extracted=0, is_basic=0); row[flag] = 1
                c.execute(f"INSERT INTO colors ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
            c.commit()
        self.navigated = []
        self.ctx = AppContext(self.db, AppState(), navigator=lambda key, **k: self.navigated.append(key))
        self.answers = []

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def page(self):
        p = AdminPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p._confirm = lambda title, text: self.answers.pop(0) if self.answers else True
        p.opened = []
        p.driver = None

        def run(dialog):
            p.opened.append(dialog)
            dialog._confirm = p._confirm
            dialog.wait_for_work()
            if p.driver:
                p.driver(dialog)
            dialog.wait_for_work()
            return True
        p._run_dialog = run
        return p

    def open(self, p, key, driver=None):
        p.driver = driver
        p.open_operation(key)
        return p.opened[-1]

    def numbers(self):
        return [r[0] for r in self.sql("SELECT number FROM colors")]


class DangerTests(Base):
    def test_the_notice_is_shown_until_dismissed_for_good(self):
        self.sql("UPDATE settings SET admin_warning_dismissed = 0")
        p = self.page()
        shown = []
        p._run_dialog = lambda d: shown.append(d) or True
        p.refresh()
        self.assertIsInstance(shown[0], DangerDialog)
        p.refresh()
        self.assertEqual(len(shown), 2, "shown again: it was not dismissed for good")
        self.assertEqual(self.sql("SELECT admin_warning_dismissed FROM settings")[0][0], 0)
        shown.clear()
        p._run_dialog = lambda d: d.dont_show.setChecked(True) or True
        p.refresh()
        self.assertEqual(self.sql("SELECT admin_warning_dismissed FROM settings")[0][0], 1)
        p._run_dialog = lambda d: shown.append(d) or True
        p.refresh()
        self.assertEqual(shown, [])

    def test_cancel_leaves_for_the_library_and_remembers_nothing(self):
        self.sql("UPDATE settings SET admin_warning_dismissed = 0")
        p = self.page()
        p._run_dialog = lambda d: d.dont_show.setChecked(True) or False
        p.refresh()
        self.assertEqual(self.navigated, ["library"])
        self.assertEqual(self.sql("SELECT admin_warning_dismissed FROM settings")[0][0], 0)

    def test_the_dialog_buttons(self):
        d = DangerDialog(); self.addCleanup(d.deleteLater)
        d.proceed_button.click()
        self.assertEqual(d.result(), 1)
        d = DangerDialog(); self.addCleanup(d.deleteLater)
        d.cancel_button.click()
        self.assertEqual(d.result(), 0)


class BackupTests(Base):
    def test_create_list_and_restore(self):
        p = self.page()
        self.assertFalse(p.no_backups.isHidden())
        self.assertTrue(p.restore_button.isHidden())
        p.create_button.click()
        files = list(p.backups_dir().glob("colorbench-*.db"))
        self.assertEqual(len(files), 1)
        self.assertEqual(p.backup_message.text(), f"Backup created: {files[0].name}")
        self.assertTrue(p.no_backups.isHidden())
        self.assertFalse(p.restore_button.isHidden())
        self.assertEqual(p.backup_combo.currentData(), files[0].name)
        self.assertIn(files[0].name, p.backup_details.text())
        self.sql("UPDATE colors SET name = 'Changed' WHERE number = '1-9'")
        p.restore_button.click()
        self.assertEqual(self.sql("SELECT name FROM colors WHERE number = '1-9'")[0][0], "Ultramarine Blue")
        self.assertTrue(p.backup_message.text().startswith(f"Restored {files[0].name}. Pre-restore safety backup: "))
        self.assertEqual(len(list(p.backups_dir().glob("colorbench-*.db"))), 2)

    def test_a_new_backup_becomes_the_selected_one(self):
        p = self.page()
        p.create_button.click()
        import time; time.sleep(1.1)
        p.create_button.click()
        p.backup_combo.setCurrentIndex(1)
        time.sleep(1.1)
        p.create_button.click()
        newest = max(p.backups_dir().glob("colorbench-*.db"), key=lambda f: f.name).name
        self.assertEqual((p.backup_combo.currentIndex(), p.backup_combo.currentData()), (0, newest))

    def test_declining_the_restore_changes_nothing(self):
        p = self.page(); p.create_button.click()
        self.sql("UPDATE colors SET name = 'Changed' WHERE number = '1-9'")
        self.answers = [False]
        p.restore_button.click()
        self.assertEqual(self.sql("SELECT name FROM colors WHERE number = '1-9'")[0][0], "Changed")
        self.assertEqual(len(list(p.backups_dir().glob("colorbench-*.db"))), 1)

    def test_failures_are_reported(self):
        from unittest import mock
        p = self.page()
        with mock.patch.object(backups, "create_backup", side_effect=OSError("no space")):
            p.create_button.click()
        self.assertEqual(p.backup_message.text(), "Could not create the database backup.")
        p.create_button.click()
        with mock.patch.object(backups, "restore_backup", side_effect=ValueError("That backup is damaged.")):
            p.restore_button.click()
        self.assertEqual(p.backup_message.text(), "That backup is damaged.")
        with mock.patch.object(backups, "restore_backup", side_effect=RuntimeError("x")):
            p.restore_button.click()
        self.assertEqual(p.backup_message.text(), "Could not restore that database backup.")
        with mock.patch.object(backups, "create_backup", return_value=None):
            p.create_button.click()
        self.assertEqual(p.backup_message.text(), "No database exists yet, so there was nothing to back up.")

    def test_a_missing_selection_does_nothing(self):
        p = self.page()
        p.restore_backup()
        self.assertEqual(p.backup_message.text(), "")


class PageTests(Base):
    def test_every_operation_has_a_button(self):
        p = self.page()
        self.assertEqual(list(p.operation_buttons), [o["key"] for o in admin.OPERATIONS])
        self.assertEqual(len(p.operation_buttons), 13)
        self.assertIn("DESTRUCTIVE", p.operation_buttons["delete_custom"].text())

    def test_the_page_is_in_the_window_only_with_admin_enabled(self):
        w = MainWindow(self.db, version="t", admin_enabled=True); self.addCleanup(w.deleteLater)
        self.assertIn("admin", w.keys())
        w.show_page("admin")
        self.assertIsInstance(w.pages["admin"], AdminPage)
        w2 = MainWindow(self.db, version="t", admin_enabled=False); self.addCleanup(w2.deleteLater)
        self.assertNotIn("admin", w2.keys())

    def test_cancelling_the_notice_in_the_window_lands_on_the_library_with_its_title(self):
        self.sql("UPDATE settings SET admin_warning_dismissed = 0")
        w = MainWindow(self.db, version="t", admin_enabled=True); self.addCleanup(w.deleteLater)
        from colorbench.qt import admin_page
        orig = admin_page.AdminPage._run_dialog
        admin_page.AdminPage._run_dialog = lambda self, d: False
        self.addCleanup(setattr, admin_page.AdminPage, "_run_dialog", orig)
        w.show_page("admin")
        self.assertEqual((w.current_key(), w.windowTitle(), w.stack.currentWidget()),
                         ("library", "Library - ColorBench", w.pages["library"]))

    def test_the_page_renders(self):
        p = self.page(); p.resize(1000, 700); p.show()
        self.assertGreater(p.grab().toImage().width(), 900)


class InspectionTests(Base):
    def test_read_only_operations_show_a_report_and_have_no_execute_button(self):
        p = self.page()
        for key in ("integrity", "audit", "orphans", "statistics"):
            d = self.open(p, key)
            self.assertIn("Current inspection complete", d.status.text(), key)
            self.assertTrue(d.execute_button.isHidden(), key)
            self.assertIsNotNone(d.report, key)

    def test_brand_scope_reloads_the_inspection(self):
        p = self.page()
        seen = {}

        def drive(d):
            seen["brands"] = [d.brand_combo.itemText(i) for i in range(d.brand_combo.count())]
            d.brand_combo.setCurrentText("Golden Heavy Body")
            d.wait_for_work()
            seen["status"] = d.status.text()
            seen["rows"] = d.table.rowCount()
        self.open(p, "delete_custom", drive)
        self.assertEqual(seen["brands"][0], "All")
        self.assertIn("Brand: Golden Heavy Body", seen["status"])
        self.assertEqual(seen["rows"], 2)

    def test_duplicates_pairs_and_changes_render_tables(self):
        p = self.page()
        d = self.open(p, "duplicates")
        self.assertIsNotNone(d.group_tables or d.output_layout.count())

        def drive(d):
            d.threshold.setValue(6.0)
            d.preview_button.click()
            d.wait_for_work()
            self.assertGreater(d.table.rowCount(), 0)
            self.assertEqual([d.table.horizontalHeaderItem(i).text() for i in range(5)], ["Color 1", "Color 2", "HEX", "ΔE", "Source"])
        self.open(p, "near_duplicates", drive)
        d = self.open(p, "metadata")
        self.assertEqual(d.table.horizontalHeaderItem(4).text(), "Brand")
        self.assertTrue(d.table.item(0, 4).text().startswith("→ Lab"))
        d = self.open(p, "names")
        self.assertIn("Current inspection complete", d.status.text())

    def test_a_refused_inspection_shows_its_message(self):
        p = self.page()

        def drive(d):
            d.threshold.setValue(0.1)
            d.page.context  # still reachable
            d.operation = "near_duplicates"
            d.brand_combo.addItem("Ghost")
            d.brand_combo.setCurrentText("Ghost")
            d.wait_for_work()
            self.assertEqual(d.status.text(), "Unknown Brand scope.")
            self.assertTrue(d.execute_button.isHidden() or not d.execute_button.isEnabled())
        self.open(p, "near_duplicates", drive)


class ExecutionTests(Base):
    def test_selective_delete_follows_the_checkboxes(self):
        p = self.page()
        seen = {}

        def drive(d):
            seen["label"] = d.selection_label.text()
            seen["text"] = d.execute_button.text()
            d.table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
            seen["after_uncheck"] = (d.selection_label.text(), d.execute_button.text())
            d.clear_all_button.click()
            seen["cleared"] = (d.selection_label.text(), d.execute_button.isEnabled(), d.execute_button.text())
            d.select_all_button.click()
            seen["all"] = (d.selection_label.text(), d.execute_button.isEnabled())
            d.table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
            self.assertEqual(len(d.selected_numbers()), 1)
            chosen = d.selected_numbers()[0]
            d.execute_button.click()
            d.wait_for_work()
            seen["chosen"] = chosen
            seen["status"] = d.status.text()
            seen["hidden"] = d.execute_button.isHidden()
            seen["report"] = d.report.toPlainText()
        self.open(p, "delete_custom", drive)
        self.assertEqual((seen["label"], seen["text"]), ("2 selected", "Delete 2 Colors"))
        self.assertEqual(seen["after_uncheck"], ("1 selected", "Delete 1 Color"))
        self.assertEqual(seen["cleared"], ("0 selected", False, "Delete 0 Colors"))
        self.assertEqual(seen["all"], ("2 selected", True))
        self.assertEqual((seen["status"], seen["hidden"]), ("Operation completed.", True))
        self.assertIn('"deleted": 1', seen["report"])
        self.assertNotIn(seen["chosen"], self.numbers())
        self.assertEqual(len([n for n in self.numbers() if n in ("0-1", "0-2")]), 1)
        self.assertEqual(p.operations_run[0][0], "delete_custom")
        self.assertEqual(len(list(p.backups_dir().glob("*admin-delete-custom.db"))), 1)

    def test_declining_the_confirmation_runs_nothing(self):
        p = self.page()
        self.answers = [False]

        def drive(d):
            d.execute_button.click()
            d.wait_for_work()
        self.open(p, "delete_custom", drive)
        self.assertIn("0-1", self.numbers())
        self.assertEqual(p.operations_run, [])
        self.assertFalse(p.backups_dir().exists() and list(p.backups_dir().glob("*admin*")))

    def test_renumber_is_disabled_while_custom_colors_exist(self):
        p = self.page()
        seen = {}

        def drive(d):
            seen["enabled"] = d.execute_button.isEnabled()
            seen["text"] = d.execute_button.text()
            self.assertIn('"allowed": false', d.report.toPlainText())
        self.open(p, "renumber", drive)
        self.assertEqual((seen["enabled"], seen["text"]), (False, "Renumber Library"))
        self.sql("DELETE FROM colors WHERE is_custom_mix = 1 OR is_extracted = 1")
        d = self.open(p, "renumber", lambda d: (d.execute_button.click(), d.wait_for_work()))
        self.assertEqual(d.status.text(), "Operation completed.")
        self.assertIn("colors_renumbered", d.report.toPlainText())

    def test_range_needs_numbers_then_deletes_them(self):
        p = self.page()
        seen = {}

        def drive(d):
            seen["start"] = d.execute_button.isEnabled()
            d.start_edit.setText("0-1"); d.end_edit.setText("0-2")
            d.preview_button.click(); d.wait_for_work()
            seen["ready"] = d.execute_button.isEnabled()
            d.start_edit.setText("99-1"); d.end_edit.setText("99-9")
            d.preview_button.click(); d.wait_for_work()
            seen["empty"] = d.execute_button.isEnabled()
            d.start_edit.setText("0-1"); d.end_edit.setText("0-2")
            d.preview_button.click(); d.wait_for_work()
            d.execute_button.click(); d.wait_for_work()
        self.open(p, "delete_range", drive)
        self.assertEqual((seen["start"], seen["ready"], seen["empty"]), (False, True, False))
        self.assertNotIn("0-1", self.numbers()); self.assertNotIn("0-2", self.numbers())

    def test_names_and_metadata_execute_only_when_something_differs(self):
        p = self.page()
        d = self.open(p, "metadata")
        self.assertTrue(d.execute_button.isEnabled())
        self.open(p, "metadata", lambda d: (d.execute_button.click(), d.wait_for_work()))
        d = self.open(p, "metadata")
        self.assertFalse(d.execute_button.isEnabled())
        self.assertEqual(p.operations_run[0][1]["changed"], 3)

    def test_search_validation_runs_without_a_confirmation_backup(self):
        p = self.page()
        d = self.open(p, "search", lambda d: (d.execute_button.click(), d.wait_for_work()))
        self.assertEqual(d.status.text(), "Operation completed.")
        self.assertIn('"indexed"', d.report.toPlainText())

    def test_a_failing_execution_reports_and_leaves_the_data(self):
        from unittest import mock
        p = self.page()

        def drive(d):
            with mock.patch.object(backups, "create_backup", side_effect=OSError("disk full")):
                d.execute_button.click(); d.wait_for_work()
            self.assertIn("Safety backup failed; operation aborted: disk full", d.status.text())
            self.assertTrue(d.execute_button.isEnabled())
            self.assertTrue(d.close_button.isEnabled())
        self.open(p, "delete_extracted", drive)
        self.assertIn("0-3", self.numbers())

    def test_closing_is_blocked_while_working_and_escape_is_ignored(self):
        p = self.page()

        def drive(d):
            d.show()
            d.busy = True
            d.reject()
            self.assertTrue(d.isVisible(), "Close does nothing while an operation runs")
            from PySide6.QtGui import QCloseEvent
            e = QCloseEvent(); d.closeEvent(e)
            self.assertFalse(e.isAccepted())
            d.busy = False
            d.reject()
            self.assertFalse(d.isVisible())
            e = QCloseEvent(); d.closeEvent(e)
            self.assertTrue(e.isAccepted())
        self.open(p, "integrity", drive)

    def test_dialog_renders(self):
        p = self.page()

        def drive(d):
            d.show()
            self.assertGreater(d.grab().toImage().width(), 500)
        self.open(p, "delete_custom", drive)


if __name__ == "__main__":
    unittest.main()
