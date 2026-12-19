# rev 1.4
"""Qt migration step 3: single-instance lock, startup order, main window.
Runs headless (QT_QPA_PLATFORM=offscreen)."""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import sqlite3

from PySide6.QtGui import QPalette, QGuiApplication
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from colorbench.qt import main as qt_main
from colorbench.qt import pages as pages_module
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.single_instance import SingleInstance, LOCK_NAME
from fixture_db import fixture_db_path

PROJECT = Path(__file__).resolve().parents[1]
_settings_dir = None


def setUpModule():
    global _settings_dir
    _settings_dir = tempfile.TemporaryDirectory()
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, _settings_dir.name)
    qt_main.make_application(["colorbench-tests"])


def tearDownModule():
    _settings_dir.cleanup()


def pump(seconds=0.05):
    end = time.time() + seconds
    while time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.005)


HOLDER = textwrap.dedent("""
    import os, sys, time
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QCoreApplication
    from colorbench.qt.single_instance import SingleInstance
    app = QCoreApplication([])
    si = SingleInstance(sys.argv[1])
    assert si.acquire()
    print("locked", flush=True)
    time.sleep(60)
""")

CLIENT = textwrap.dedent("""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QCoreApplication
    from colorbench.qt.single_instance import SingleInstance
    app = QCoreApplication([])
    si = SingleInstance(sys.argv[1])
    print("acquired" if si.acquire() else "busy", "raised" if si.notify_existing() else "no-answer", flush=True)
""")


def _close(proc):
    proc.kill()
    proc.wait()
    for stream in (proc.stdout, proc.stderr):
        if stream:
            stream.close()


def spawn(code, folder):
    return subprocess.Popen([sys.executable, "-W", "ignore", "-c", code, str(folder)], cwd=PROJECT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            env={**os.environ, "PYTHONPATH": str(PROJECT)})


class SingleInstanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.made = []

    def make(self):
        si = SingleInstance(self.folder)
        self.made.append(si)
        self.addCleanup(si.release)
        return si

    def test_second_instance_is_refused_until_the_first_releases(self):
        first, second = self.make(), self.make()
        self.assertTrue(first.acquire())
        self.assertFalse(second.acquire())
        self.assertEqual(second.holder()[0], os.getpid())
        first.release()
        self.assertTrue(second.acquire())

    def test_different_data_folders_do_not_block_each_other(self):
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        a, b = self.make(), SingleInstance(other.name)
        self.addCleanup(b.release)
        self.assertTrue(a.acquire())
        self.assertTrue(b.acquire())
        self.assertNotEqual(a.server_name, b.server_name)

    def test_an_old_lock_of_a_live_process_is_not_taken_over(self):
        """A healthy instance that has been open for hours keeps its lock."""
        holder = spawn(HOLDER, self.folder)
        self.addCleanup(_close, holder)
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        old = time.time() - 3600
        os.utime(self.folder / LOCK_NAME, (old, old))
        self.assertFalse(self.make().acquire())

    def test_a_lock_left_by_a_crashed_process_is_taken_over(self):
        holder = spawn(HOLDER, self.folder)
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        _close(holder)
        self.assertTrue((self.folder / LOCK_NAME).exists(), "the crash left its lock file behind")
        self.assertTrue(self.make().acquire())

    def test_a_second_launch_raises_the_first_window(self):
        first = self.make()
        self.assertTrue(first.acquire())
        raised = []
        self.assertTrue(first.listen(lambda: raised.append(1)))
        client = spawn(CLIENT, self.folder)
        deadline = time.time() + 20
        while client.poll() is None and time.time() < deadline:
            pump(0.02)
        self.addCleanup(_close, client)
        out, err = client.communicate(timeout=5)
        self.assertEqual(out.strip(), "busy raised", err)
        pump(0.1)
        self.assertEqual(raised, [1])

    def test_nobody_to_notify_returns_false_quickly(self):
        started = time.time()
        self.assertFalse(self.make().notify_existing(timeout_ms=300))
        self.assertLess(time.time() - started, 3)

    def test_release_removes_the_lock_file(self):
        si = self.make()
        si.acquire()
        self.assertTrue((self.folder / LOCK_NAME).exists())
        si.release()
        self.assertFalse((self.folder / LOCK_NAME).exists())


class StartupOrderTests(unittest.TestCase):
    """A second launch must never reach the database."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.owner = SingleInstance(self.folder)
        self.assertTrue(self.owner.acquire())
        self.addCleanup(self.owner.release)

    def test_second_launch_that_can_raise_the_first_exits_without_opening_the_database(self):
        with mock.patch.object(qt_main, "DATA_DIR", self.folder), \
             mock.patch.object(SingleInstance, "notify_existing", return_value=True), \
             mock.patch("colorbench.qt.startup.prepare", side_effect=AssertionError("database touched")) as prepare:
            self.assertEqual(qt_main.main(["colorbench"]), 0)
        prepare.assert_not_called()

    def test_unresponsive_first_instance_gives_a_message_and_no_database_access(self):
        with mock.patch.object(qt_main, "DATA_DIR", self.folder), \
             mock.patch.object(SingleInstance, "notify_existing", return_value=False), \
             mock.patch.object(QMessageBox, "warning") as warning, \
             mock.patch("colorbench.qt.startup.prepare", side_effect=AssertionError("database touched")) as prepare:
            self.assertEqual(qt_main.main(["colorbench"]), 1)
        warning.assert_called_once()
        self.assertIn("already running", warning.call_args[0][1])
        prepare.assert_not_called()


class FirstRunTests(unittest.TestCase):
    def test_the_data_folder_is_made_before_the_lock_is_taken(self):
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / "not" / "there" / "yet"
            with mock.patch.object(qt_main, "DATA_DIR", fresh), \
                 mock.patch.object(QMessageBox, "critical") as critical, \
                 mock.patch("colorbench.qt.first_run.ask", return_value=(True, None)), \
                 mock.patch("colorbench.qt.startup.prepare", side_effect=RuntimeError("stop here")):
                self.assertEqual(qt_main.main(["colorbench"]), 1)
            self.assertTrue(fresh.is_dir())
            critical.assert_called_once()
            self.assertIn("stop here", critical.call_args[0][2])


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "colorbench.db"
        shutil.copy2(fixture_db_path(), self.db)
        with closing(sqlite3.connect(self.db)) as conn:       # Admin's modal notice would block a test that visits every page
            conn.execute("UPDATE settings SET admin_warning_dismissed = 1")
            conn.commit()
        QSettings("ColorBench", "ColorBench").clear()

    def window(self, admin=False):
        w = MainWindow(self.db, version="test", admin_enabled=admin)
        self.addCleanup(w.deleteLater)
        return w

    def _setting(self, column):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(f"SELECT {column} FROM settings WHERE id = 1").fetchone()[0]

    def test_sidebar_lists_the_pages_in_the_web_order(self):
        w = self.window()
        self.assertEqual([w.sidebar.item(i).text() for i in range(w.sidebar.count())],
                         ["Search", "New Color", "Library", "Palette", "Project", "Mixer", "Prediction",
                          "Munsell", "Web Colors", "Ridgway", "Shades", "Compare", "Harmony", "Inspect", "Color Wheel", "Settings", "About"])

    def test_admin_page_only_when_admin_is_enabled(self):
        self.assertNotIn("admin", self.window(admin=False).keys())
        w = self.window(admin=True)
        self.assertEqual(w.keys()[-1], "admin")

    def test_navigation_builds_each_page_once_and_shows_it(self):
        w = self.window(admin=True)
        for key in w.keys():
            if key == "new_color":
                continue          # an action, covered in test_qt_library
            self.assertTrue(w.show_page(key))
            self.assertEqual(w.current_key(), key)
            self.assertIs(w.stack.currentWidget(), w.pages[key])
        built = dict(w.pages)
        w.show_page("search")
        w.show_page("mixer")
        self.assertEqual(w.pages, built, "pages are reused, not rebuilt")
        self.assertFalse(w.show_page("no-such-page"))

    def test_the_library_is_shown_at_start_and_title_follows(self):
        w = self.window()
        self.assertEqual(w.current_key(), "library")
        self.assertEqual(w.windowTitle(), "Library - ColorBench")
        w.show_page("search")
        self.assertEqual(w.windowTitle(), "Search - ColorBench")

    def test_the_page_area_paints_its_own_background(self):
        self.assertTrue(self.window().stack.autoFillBackground())

    def test_opening_the_color_card_from_a_list_does_not_bring_up_search(self):
        """The Card has no sidebar line. Focus falling on the sidebar while the page changed made it pick its first
        line, so Search stayed visible behind the Card and its title showed through."""
        with closing(sqlite3.connect(self.db)) as conn:
            number = conn.execute("SELECT number FROM colors LIMIT 1").fetchone()[0]
        w = self.window()
        w.show()
        w.activateWindow()
        pump()
        w.pages["library"].table.setFocus()
        pump()
        w.navigate("card", number=number)
        pump()
        shown = [w.stack.widget(i) for i in range(w.stack.count()) if w.stack.widget(i).isVisible()]
        self.assertEqual(shown, [w.pages["card"]])
        self.assertEqual(w.current_key(), "card")
        self.assertEqual(w.sidebar.currentRow(), -1)
        w.show_page("search")          # the sidebar still works from the Card
        self.assertEqual(w.current_key(), "search")

    def test_status_bar_counts_colors_and_names_the_database(self):
        w = self.window()
        self.assertIn("864 colors", w.status_label.text())
        self.assertIn(str(self.db), w.status_label.text())

    def test_status_bar_reports_a_broken_database_instead_of_crashing(self):
        w = self.window()
        w.db_path = Path(self.tmp.name) / "missing" / "nope.db"
        w.refresh_status()
        self.assertIn("database error", w.status_label.text())

    def test_theme_choice_is_saved_and_restored(self):
        w = self.window()
        w.set_theme("dark")
        self.assertEqual(self._setting("theme"), "dark")
        w2 = self.window()
        self.assertEqual(w2.theme, "dark")
        self.assertTrue(w2.theme_actions["dark"].isChecked())
        w2.set_theme("default")
        self.assertEqual(self._setting("theme"), "default")

    def test_the_dark_background_is_the_soft_grey_and_hint_text_is_not_the_disabled_grey(self):
        w = self.window()
        self.addCleanup(w.set_theme, "default")
        for theme in ("dark", "light"):
            w.set_theme(theme)
            palette = QGuiApplication.palette()
            self.assertNotEqual(
                palette.color(QPalette.ColorRole.PlaceholderText),
                palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text), theme)
        w.set_theme("dark")
        self.assertEqual(QGuiApplication.palette().color(QPalette.ColorRole.Window).name(), "#303030")

    def test_unknown_stored_theme_falls_back_to_default(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE settings SET theme = 'neon' WHERE id = 1")
            conn.commit()
        self.assertEqual(self.window().theme, "default")

    def test_sidebar_can_be_hidden_but_every_start_shows_it(self):
        w = self.window()
        w.show()
        self.assertTrue(w.sidebar.isVisible())
        w.toggle_sidebar_action.setChecked(False)
        self.assertFalse(w.sidebar.isVisible())
        w.toggle_sidebar_action.setChecked(True)
        self.assertTrue(w.sidebar.isVisible())
        w.toggle_sidebar_action.setChecked(False)
        with closing(sqlite3.connect(self.db)) as conn:        # collapsed in the old web version
            conn.execute("UPDATE settings SET sidebar_collapsed = 1 WHERE id = 1")
            conn.commit()
        w2 = self.window()
        w2.show()
        self.assertTrue(w2.sidebar.isVisible())
        self.assertTrue(w2.toggle_sidebar_action.isChecked())

    def test_window_renders_to_a_real_image_in_light_and_dark(self):
        w = self.window()
        w.show()
        for theme in ("light", "dark"):
            w.set_theme(theme)
            pump(0.05)
            image = w.grab().toImage()
            self.assertGreater(image.width(), 800)
            self.assertGreater(image.height(), 500)
            corner = image.pixelColor(image.width() - 5, 60)   # page area, not the sidebar
            self.assertEqual(corner.lightness() > 128, theme == "light", (theme, corner.name()))

    def test_sidebar_follows_the_theme(self):
        w = self.window()
        w.show()
        for theme in ("light", "dark", "light"):
            w.set_theme(theme)
            pump(0.05)
            pixel = w.grab().toImage().pixelColor(60, w.height() - 80)   # empty sidebar area
            self.assertEqual(pixel.lightness() > 128, theme == "light", (theme, pixel.name()))

    def test_bring_to_front_restores_a_minimized_window(self):
        w = self.window()
        w.show()
        w.showMinimized()
        pump(0.05)
        w.bring_to_front()
        self.assertFalse(w.isMinimized())

    def test_every_page_spec_is_unique_and_titled(self):
        keys = [p.key for p in pages_module.PAGES]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(p.title and p.blurb for p in pages_module.PAGES))


if __name__ == "__main__":
    unittest.main()
