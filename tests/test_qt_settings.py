# rev 1.1
"""The Settings page (Qt migration step 4e)."""
import csv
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

from colorbench.qt import main as qt_main
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.settings_page import SettingsPage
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
        self.ctx = AppContext(self.db, AppState())

    def page(self, confirm=True):
        p = SettingsPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1000, 1800)
        self.confirm = mock.Mock(return_value=confirm)
        p._confirm = self.confirm
        p.refresh()
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            return c.execute(q, a).fetchall()


class DefaultsTests(Base):
    def test_form_shows_the_stored_values_and_save_is_disabled_until_a_change(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET slot1_pct=10, slot5_pct=2.5, max_basic_colors=12, prediction_pool='library'")
            c.commit()
        p = self.page()
        self.assertEqual(p.slot_spins[0].value(), 10)
        self.assertEqual(p.slot_spins[4].value(), 2.5)
        self.assertEqual(p.max_spin.value(), 12)
        self.assertTrue(p.pool_library.isChecked())
        self.assertFalse(p.save_button.isEnabled())

    def test_save_writes_everything_and_leaves_the_username_alone(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET username='Keep'")
            c.commit()
        p = self.page()
        p.slot_spins[1].setValue(33.5)
        p.max_spin.setValue(7)
        p.pool_library.click()
        self.assertTrue(p.save_button.isEnabled())
        p.save_button.click()
        row = self.sql("SELECT slot2_pct, max_basic_colors, prediction_pool, username FROM settings")[0]
        self.assertEqual(row, (33.5, 7, "library", "Keep"))
        self.assertEqual(p.saved_label.text(), "Saved")
        self.assertFalse(p.save_button.isEnabled())
        p.slot_spins[0].setValue(1)
        self.assertEqual(p.saved_label.text(), "", "a new edit clears the Saved note")

    def test_loading_does_not_count_as_an_edit(self):
        p = self.page()
        p.refresh()
        self.assertFalse(p.save_button.isEnabled())

    def test_palette_cap_change_is_seen_by_the_palette_page(self):
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.deleteLater)
        w.show_page("settings")
        s = w.pages["settings"]
        s.max_spin.setValue(3)
        s.save_button.click()
        w.show_page("palette")
        self.assertEqual(w.pages["palette"].maximum, 3)

    def test_welcome_checkbox_saves_immediately(self):
        p = self.page()
        self.assertTrue(p.welcome.isChecked())
        p.welcome.setChecked(False)
        self.assertEqual(self.sql("SELECT welcome_at_launch FROM settings")[0][0], 0)
        p.welcome.setChecked(True)
        self.assertEqual(self.sql("SELECT welcome_at_launch FROM settings")[0][0], 1)

    def test_opening_the_page_does_not_write_the_welcome_flag(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET welcome_at_launch = 0")
            c.commit()
        p = self.page()
        self.assertFalse(p.welcome.isChecked())
        self.assertEqual(self.sql("SELECT welcome_at_launch FROM settings")[0][0], 0)
        with mock.patch.object(p, "write") as write:
            with closing(sqlite3.connect(self.db)) as c:
                c.execute("UPDATE settings SET welcome_at_launch = 1")
                c.commit()
            p.refresh()
        self.assertTrue(p.welcome.isChecked())
        write.assert_not_called()


class NameListTests(Base):
    def test_lists_show_counts_and_delete_is_only_enabled_when_unused(self):
        p = self.page()
        panel = p.family_panel
        self.assertIn("blues", panel.names())
        panel.select("blues")
        self.assertFalse(panel.delete_button.isEnabled())
        self.assertIn("142 colors", panel.list.currentItem().text())
        p.family_panel.name.setText("metallics")
        panel.add_button.click()
        panel.select("metallics")
        self.assertTrue(panel.delete_button.isEnabled())
        self.assertIn("0 colors", panel.list.currentItem().text())

    def test_add_trims_and_lowercases_families_and_rejects_duplicates_and_blanks(self):
        p = self.page()
        panel = p.family_panel
        panel.name.setText("  Metallics ")
        panel.add_button.click()
        self.assertIn("metallics", panel.names())
        self.assertEqual(panel.name.text(), "")
        self.assertFalse(panel.error.isVisibleTo(p))
        panel.name.setText("METALLICS")
        panel.add_button.click()
        self.assertEqual(panel.error.text(), '"metallics" is already in the list.')
        self.assertTrue(panel.error.isVisibleTo(p))
        panel.name.setText("   ")
        panel.add_button.click()
        self.assertEqual(panel.error.text(), "A family needs a name.")

    def test_an_accepted_add_clears_the_previous_error(self):
        p = self.page()
        panel = p.brand_panel
        panel.name.setText("")
        panel.add_button.click()
        self.assertTrue(panel.error.isVisibleTo(p))
        panel.name.setText("New Brand Co")
        panel.add_button.click()
        self.assertFalse(panel.error.isVisibleTo(p))
        self.assertIn("New Brand Co", panel.names())

    def test_delete_asks_first_and_cancel_keeps_it(self):
        p = self.page(confirm=False)
        panel = p.medium_panel
        panel.name.setText("Gouache")
        panel.add_button.click()
        panel.select("Gouache")
        panel.delete_button.click()
        self.confirm.assert_called_once()
        self.assertIn("Gouache", panel.names())
        p._confirm = mock.Mock(return_value=True)
        panel.delete_button.click()
        self.assertNotIn("Gouache", panel.names())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM mediums WHERE name='Gouache'")[0][0], 0)

    def test_deleting_an_in_use_entry_is_refused_even_if_the_button_is_forced(self):
        p = self.page()
        panel = p.brand_panel
        panel.select("Golden Heavy Body")
        panel.delete_button.setEnabled(True)
        panel.delete_current()
        self.assertIn("still on 128 colors", panel.error.text())
        self.assertIn("Golden Heavy Body", panel.names())

    def test_acrylic_counts_never_written_mediums(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE colors SET medium = NULL WHERE medium = 'Acrylic'")
            c.commit()
        p = self.page()
        p.medium_panel.select("Acrylic")
        self.assertIn("785 colors", p.medium_panel.list.currentItem().text())
        self.assertFalse(p.medium_panel.delete_button.isEnabled())

    def test_new_brand_medium_and_family_reach_the_new_color_dialog(self):
        from colorbench.qt.color_dialog import ColorDialog
        p = self.page()
        for panel, text in ((p.medium_panel, "Gouache"), (p.brand_panel, "Fresh Brand Co"), (p.family_panel, "metallics")):
            panel.name.setText(text)
            panel.add_button.click()
        d = ColorDialog(self.ctx, None)
        self.addCleanup(d.deleteLater)
        for key, text in (("medium", "Gouache"), ("brand", "Fresh Brand Co"), ("family", "metallics")):
            combo = d.fields[key]
            self.assertIn(text, [combo.itemText(i) for i in range(combo.count())])


class PresetPanelTests(Base):
    def test_lists_presets_and_loads_one_into_the_form(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE presets SET name='Jar', slot1_num='1-1', slot1_pct=50, slot2_num='1-2', slot2_pct=12.5 WHERE id=1")
            c.commit()
        p = self.page()
        pp = p.preset_panel
        self.assertEqual(pp.list.count(), 5)
        pp.list.setCurrentRow(0)
        self.assertEqual(pp.name.text(), "Jar")
        self.assertEqual((pp.nums[0].text(), pp.pcts[0].text(), pp.nums[1].text(), pp.pcts[1].text()), ("1-1", "50", "1-2", "12.5"))
        self.assertEqual(pp.nums[2].text(), "")
        self.assertEqual(pp.save_button.text(), "Save changes")
        self.assertTrue(pp.delete_button.isEnabled())

    def test_new_preset_adds_and_selects_it(self):
        p = self.page()
        pp = p.preset_panel
        pp.start_new()
        self.assertEqual(pp.save_button.text(), "Add preset")
        self.assertFalse(pp.delete_button.isEnabled())
        pp.name.setText("Fresh")
        pp.nums[0].setText("1-3"); pp.pcts[0].setText("40")
        pp.save()
        self.assertEqual(pp.list.currentItem().text(), "Fresh")
        row = self.sql("SELECT name, slot1_num, slot1_pct, slot2_num FROM presets WHERE name='Fresh'")[0]
        self.assertEqual(row, ("Fresh", "1-3", 40.0, None))
        self.assertEqual(pp.save_button.text(), "Save changes")

    def test_editing_saves_changes_to_the_selected_preset_only(self):
        p = self.page()
        pp = p.preset_panel
        pp.list.setCurrentRow(1)
        before = self.sql("SELECT * FROM presets ORDER BY id")
        pp.name.setText("Renamed")
        pp.pcts[2].setText("9")
        pp.save()
        after = self.sql("SELECT * FROM presets ORDER BY id")
        self.assertEqual(after[1][1], "Renamed")
        self.assertEqual(after[1][7], 9.0)
        self.assertEqual([r for i, r in enumerate(after) if i != 1], [r for i, r in enumerate(before) if i != 1])

    def test_bad_input_shows_the_error_and_changes_nothing(self):
        p = self.page()
        pp = p.preset_panel
        before = self.sql("SELECT * FROM presets")
        pp.start_new()
        pp.name.setText("Bad")
        pp.nums[0].setText("99-999"); pp.pcts[0].setText("5")
        pp.save()
        self.assertIn("no color numbered 99-999", pp.error.text())
        self.assertTrue(pp.error.isVisibleTo(p))
        pp.nums[0].setText("1-1"); pp.pcts[0].setText("nan")
        pp.save()
        self.assertIn("percentage must be a number", pp.error.text())
        self.assertEqual(self.sql("SELECT * FROM presets"), before)

    def test_delete_confirms(self):
        p = self.page(confirm=False)
        pp = p.preset_panel
        pp.list.setCurrentRow(0)
        pp.delete_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM presets")[0][0], 5)
        p._confirm = mock.Mock(return_value=True)
        pp.delete_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM presets")[0][0], 4)
        self.assertEqual(pp.save_button.text(), "Add preset")


class ScreenPanelTests(Base):
    def test_first_screen_becomes_active_and_the_marker_shows_it(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("DELETE FROM screens")
            c.commit()
        p = self.page()
        sp = p.screen_panel
        self.assertTrue(sp.empty.isVisibleTo(p))
        sp.name.setText("Dell"); sp.model.setText("U2720Q"); sp.gamut.setCurrentIndex(sp.gamut.findData("display-p3"))
        sp.save()
        self.assertFalse(sp.empty.isVisibleTo(p))
        self.assertTrue(sp.list.currentItem().text().startswith("●"))
        self.assertIn("Display P3", sp.list.currentItem().text())
        self.assertEqual(self.sql("SELECT name, model, gamut_mode, is_active FROM screens")[0], ("Dell", "U2720Q", "display-p3", 1))

    def test_second_screen_is_inactive_until_made_active(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("DELETE FROM screens")
            c.commit()
        p = self.page()
        sp = p.screen_panel
        for n in ("A", "B"):
            sp.start_new(); sp.name.setText(n); sp.save()
        sp.list.setCurrentRow(0)          # newest first: B
        self.assertTrue(sp.active_button.isEnabled())
        sp.active_button.click()
        self.assertEqual(dict(self.sql("SELECT name, is_active FROM screens")), {"A": 0, "B": 1})
        self.assertFalse(sp.active_button.isEnabled())

    def test_edit_keeps_active_and_blank_name_is_refused(self):
        p = self.page()
        sp = p.screen_panel
        sp.start_new(); sp.name.setText("Only"); sp.save()
        self.assertEqual(self.sql("SELECT name, is_active FROM screens WHERE name='Only'")[0][1], 1)
        sp.name.setText("  "); sp.save()
        self.assertEqual(sp.error.text(), "A screen needs a name.")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM screens WHERE name='Only'")[0][0], 1)
        sp.name.setText("Renamed"); sp.save()
        self.assertEqual(self.sql("SELECT name, is_active FROM screens WHERE name='Renamed'")[0][1], 1, "editing keeps it active")

    def test_delete_confirms_and_clears_the_form(self):
        p = self.page(confirm=False)
        sp = p.screen_panel
        sp.start_new(); sp.name.setText("Tmp"); sp.save()
        sp.delete_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM screens WHERE name='Tmp'")[0][0], 1)
        p._confirm = mock.Mock(return_value=True)
        sp.delete_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM screens WHERE name='Tmp'")[0][0], 0)
        self.assertEqual(sp.name.text(), "")


class ActivityLogTests(Base):
    def seed(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("DELETE FROM activity_log")
            c.executemany("INSERT INTO activity_log (event_type, label, created_at) VALUES (?,?,?)",
                          [("color_added", "Old", "2020-01-01T10:00:00"),
                           ("color_added", "Today", __import__("datetime").datetime.now().strftime("%Y-%m-%dT08:00:00"))])
            c.commit()

    def test_export_saves_a_csv_next_to_the_database_and_says_where(self):
        self.seed()
        p = self.page()
        p.export_button.click()
        files = list((self.dir / "exports").glob("activity_log_*.csv"))
        self.assertEqual(len(files), 1)
        with open(files[0], newline="") as f:
            self.assertEqual(len(list(csv.reader(f))), 3)
        self.assertIn("Saved 2 entries", p.log_message.text())
        self.assertIn(files[0].name, p.log_message.text())

    def test_delete_past_logs_asks_and_keeps_today(self):
        self.seed()
        p = self.page(confirm=False)
        p.delete_logs_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log")[0][0], 2)
        p._confirm = mock.Mock(return_value=True)
        p.delete_logs_button.click()
        self.assertEqual([r[0] for r in self.sql("SELECT label FROM activity_log")], ["Today"])
        self.assertIn("Deleted 1 entry", p.log_message.text())

    def test_export_failure_is_shown(self):
        p = self.page()
        (self.dir / "exports").write_text("a file, not a folder")
        p.export_button.click()
        self.assertIn("Could not save the CSV", p.log_message.text())


class WindowTests(Base):
    def test_settings_is_a_real_page_and_unreadable_db_shows_a_message(self):
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.deleteLater)
        w.show_page("settings")
        self.assertIsInstance(w.pages["settings"], SettingsPage)
        self.db.write_bytes(b"not a database" * 40)
        s = SettingsPage(self.ctx)
        self.addCleanup(s.deleteLater)
        s.refresh()
        self.assertIn("could not be read", s.log_message.text())

    def test_page_renders(self):
        p = self.page()
        p.show()
        self.assertGreater(p.grab().toImage().height(), 500)


if __name__ == "__main__":
    unittest.main()
