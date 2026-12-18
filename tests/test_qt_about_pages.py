# rev 1.1
"""About, Tutorial and the Welcome screen (Qt migration step 4r)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtCore import QEvent

from colorbench.core import about
from colorbench.core.version import APP_VERSION
from colorbench.qt import main as qt_main
from colorbench.qt.about_pages import AboutPage, TutorialPage, WelcomeDialog, TUTORIAL_DIR
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.state import AppContext, AppState
from fixture_db import fixture_db_path
from tutorial_data import SLIDES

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
        self.ctx = AppContext(self.db, AppState())

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def window(self):
        w = MainWindow(self.db, version="t", admin_enabled=False)
        self.addCleanup(w.deleteLater)
        w.opened = []
        w._run_dialog = lambda d: w.opened.append(d) or True
        w.files, w.warnings = [], []
        w._open_path = lambda path: w.files.append(path) or True
        w._warn = lambda title, text: w.warnings.append(text)
        return w


class AboutTests(Base):
    def page(self, root=None):
        p = AboutPage(self.ctx, root) if root else AboutPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.refresh()
        return p

    def test_identity_version_and_license(self):
        p = self.page()
        self.assertEqual((p.wordmark.text(), p.version_label.text()), ("ColorBench", APP_VERSION))
        self.assertEqual(p.metrics["version"].text(), APP_VERSION)
        self.assertEqual(p.author_label.text(), "StudioArte by Enrico Malatesta")
        self.assertEqual(p.license_name.text(), "MIT License")

    def test_every_source_file_is_listed_with_its_revision(self):
        p = self.page()
        self.assertEqual(p.table.rowCount(), len(about.file_revisions(Path(__file__).resolve().parents[1])))
        self.assertEqual(p.metrics["files"].text(), str(p.table.rowCount()))
        names = [p.table.item(r, 0).text() for r in range(p.table.rowCount())]
        self.assertIn("colorbench/qt/about_pages.py", names)
        r = names.index("colorbench/qt/about_pages.py")
        self.assertRegex(p.table.item(r, 1).text(), r"^rev \d+\.\d+$")
        self.assertEqual(p.source_count.text(), f"{len(names)} files")

    def test_the_filter_narrows_by_name_or_revision_and_says_so_when_nothing_matches(self):
        p = self.page(); p.show()
        total = p.table.rowCount()
        p.filter_edit.setText("ABOUT_PAGES")
        self.assertEqual(p.source_count.text(), "1 file")
        self.assertEqual(sum(not p.table.isRowHidden(r) for r in range(total)), 1)
        self.assertFalse(p.no_results.isVisible())
        names = [p.table.item(r, 0).text() for r in range(total)]
        rev = p.table.item(names.index("colorbench/qt/about_pages.py"), 1).text().replace("rev ", "")
        p.filter_edit.setText(f"about_pages.py {rev}")
        self.assertEqual(p.source_count.text(), "1 file", "the filter also matches on the revision")
        p.filter_edit.setText("zzzz-nothing")
        self.assertEqual(p.source_count.text(), "0 files")
        self.assertTrue(p.no_results.isVisible())
        p.filter_edit.setText("")
        self.assertEqual(p.source_count.text(), f"{total} files")
        self.assertFalse(p.no_results.isVisible())

    def test_dependencies_show_installed_versions(self):
        p = self.page()
        names = dict(p.dep_labels)
        self.assertIn("PySide6 (Qt)", names)
        self.assertEqual(p.metrics["deps"].text(), str(len(names)))
        self.assertNotIn("unknown", names.values())

    def test_a_second_refresh_does_not_duplicate_anything(self):
        p = self.page()
        n = (p.table.rowCount(), len(p.dep_labels))
        p.refresh()
        self.assertEqual((p.table.rowCount(), len(p.dep_labels)), n)
        self.assertEqual(p.deps_grid.count(), len(p.dep_labels) * 2)

    def test_renders(self):
        p = self.page(); p.resize(1000, 700); p.show()
        self.assertGreater(p.grab().toImage().width(), 900)


class TutorialTests(Base):
    def page(self):
        p = TutorialPage(self.ctx)
        self.addCleanup(p.deleteLater)
        return p

    def key(self, p, key):
        p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))

    def test_starts_on_the_first_slide(self):
        p = self.page()
        self.assertEqual((p.current, p.caption.text(), p.counter.text()), (0, SLIDES[0]["caption"], f"1 / {len(SLIDES)}"))
        self.assertEqual(len(p.dots), len(SLIDES))

    def test_arrows_wrap_around_in_both_directions(self):
        p = self.page()
        p.prev_button.click()
        self.assertEqual(p.current, len(SLIDES) - 1)
        self.assertEqual(p.counter.text(), f"{len(SLIDES)} / {len(SLIDES)}")
        p.next_button.click()
        self.assertEqual(p.current, 0)
        p.next_button.click()
        self.assertEqual((p.current, p.caption.text()), (1, SLIDES[1]["caption"]))

    def test_dots_and_arrow_keys(self):
        p = self.page()
        p.dots[4].click()
        self.assertEqual(p.current, 4)
        self.key(p, Qt.Key.Key_Right)
        self.assertEqual(p.current, 5)
        self.key(p, Qt.Key.Key_Left); self.key(p, Qt.Key.Key_Left)
        self.assertEqual(p.current, 3)
        self.key(p, Qt.Key.Key_A)
        self.assertEqual(p.current, 3)
        self.assertIn("8a3b23", p.dots[3].styleSheet())
        self.assertNotIn("8a3b23", p.dots[4].styleSheet())

    def test_a_missing_picture_shows_the_placeholder_and_an_existing_one_shows_the_picture(self):
        p = self.page()
        for i, slide in enumerate(SLIDES):
            p.show_slide(i)
            exists = (TUTORIAL_DIR / slide["image"]).exists()
            self.assertEqual(p.image.shown_picture, exists, slide["image"])
            if not exists:
                self.assertEqual(p.image.text(), "Image coming soon")
        self.assertTrue(any((TUTORIAL_DIR / s["image"]).exists() for s in SLIDES))

    def test_every_slide_has_a_caption_and_an_image_name(self):
        for s in SLIDES:
            self.assertTrue(s["caption"].strip() and s["image"].endswith(".png"))

    def test_show_first_and_an_empty_deck(self):
        p = self.page(); p.show_slide(3); p.show_first()
        self.assertEqual(p.current, 0)
        q = TutorialPage(self.ctx, slides=[]); self.addCleanup(q.deleteLater)
        q.show_slide(0)
        self.assertEqual(q.caption.text(), "")

    def test_renders(self):
        p = self.page(); p.resize(1000, 700); p.show()
        self.assertGreater(p.grab().toImage().width(), 900)


class WelcomeDialogTests(Base):
    ENTRIES = [{"event_type": "mix_saved", "label": "Slate", "at": "2026-01-03 09:00:00"},
               {"event_type": "color_added", "label": "Rust", "at": "2026-01-02 09:00:00"},
               {"event_type": "color_added", "label": "Teal", "at": "2026-01-01 09:00:00"}]

    def dialog(self, entries=ENTRIES, **k):
        d = WelcomeDialog(entries, **k)
        self.addCleanup(d.deleteLater)
        return d

    def test_chips_exist_only_for_kinds_present_and_rows_are_newest_first(self):
        d = self.dialog()
        self.assertEqual(list(d.chips), ["color_added", "mix_saved"])
        self.assertEqual([d.rows.item(r, 1).text() for r in range(3)], ["Slate", "Rust", "Teal"])
        self.assertEqual(d.rows.item(0, 0).text(), "Mixes saved")
        self.assertEqual(d.rows.item(1, 2).text(), "2026-01-02 09:00:00")
        self.assertTrue(all(c.isChecked() for c in d.chips.values()))

    def test_chips_filter_the_rows(self):
        d = self.dialog()
        d.chips["color_added"].setChecked(False)
        self.assertEqual(d.visible_rows(), [0])
        d.chips["mix_saved"].setChecked(False)
        self.assertEqual(d.visible_rows(), [])
        d.chips["color_added"].setChecked(True)
        self.assertEqual(d.visible_rows(), [1, 2])

    def test_no_log_hides_the_activity_section(self):
        d = self.dialog(None)
        d.show()
        self.assertFalse(d.summary_box.isVisible())
        self.assertEqual(d.rows.rowCount(), 0)

    def test_an_unknown_kind_shows_its_raw_name(self):
        d = self.dialog([{"event_type": "weird", "label": "x", "at": "t"}])
        self.assertEqual(d.rows.item(0, 0).text(), "weird")
        self.assertEqual(d.chips, {})

    def test_dont_show_is_reported_the_moment_it_changes(self):
        seen = []
        d = self.dialog(on_dont_show=seen.append)
        self.assertFalse(d.dont_show.isChecked())
        d.dont_show.setChecked(True); d.dont_show.setChecked(False)
        self.assertEqual(seen, [True, False])

    def test_manual_button_closes_and_calls_back(self):
        calls = []
        d = self.dialog(on_manual=lambda: calls.append("m"))
        self.assertEqual(d.manual_button.text(), "Manual")
        d.manual_button.click()
        self.assertEqual((calls, d.result()), (["m"], 1))
        d = self.dialog(); d.close_button.click()
        self.assertEqual(d.result(), 1)

    def test_the_picture_and_greeting(self):
        d = self.dialog()
        self.assertEqual(d.image.shown_picture, (TUTORIAL_DIR / "welcome.png").exists())
        d.resize(720, 640); d.show()
        self.assertGreater(d.grab().toImage().width(), 600)


class WindowWiringTests(Base):
    def test_launch_shows_the_welcome_once_when_the_setting_is_on(self):
        self.sql("UPDATE settings SET welcome_at_launch = 1, last_launch_at = NULL")
        w = self.window()
        self.assertTrue(w.show_welcome_at_launch())
        self.assertIsInstance(w.opened[0], WelcomeDialog)
        self.assertTrue(self.sql("SELECT last_launch_at FROM settings")[0][0])

    def test_launch_does_nothing_when_the_setting_is_off(self):
        self.sql("UPDATE settings SET welcome_at_launch = 0")
        w = self.window()
        self.assertFalse(w.show_welcome_at_launch())
        self.assertEqual(w.opened, [])

    def test_a_database_problem_at_launch_does_not_stop_the_app(self):
        w = self.window()
        w.db_path = self.dir / "nowhere" / "x.db"
        self.assertFalse(w.show_welcome_at_launch())

    def test_the_dialog_carries_the_whole_log_and_saves_dont_show_at_once(self):
        self.sql("DELETE FROM activity_log")
        self.sql("INSERT INTO activity_log (event_type, label, created_at) VALUES ('color_added', 'Rust', '2026-01-02T09:00:00')")
        self.sql("UPDATE settings SET welcome_at_launch = 1")
        w = self.window()
        w.show_welcome()
        d = w.opened[0]
        self.assertEqual([d.rows.item(r, 1).text() for r in range(d.rows.rowCount())], ["Rust"])
        d.dont_show.setChecked(True)
        self.assertEqual(self.sql("SELECT welcome_at_launch FROM settings")[0][0], 0)
        d.dont_show.setChecked(False)
        self.assertEqual(self.sql("SELECT welcome_at_launch FROM settings")[0][0], 1)

    def test_the_settings_checkbox_follows_the_dialog(self):
        w = self.window()
        w.show_page("settings")
        s = w.pages["settings"]
        self.sql("UPDATE settings SET welcome_at_launch = 1")
        s.refresh()
        self.assertTrue(s.welcome.isChecked())
        w.show_welcome()
        w.opened[0].dont_show.setChecked(True)
        self.assertFalse(s.welcome.isChecked())

    def test_the_settings_button_and_help_menu_open_it(self):
        w = self.window()
        w.show_page("settings")
        w.pages["settings"].welcome_now_button.click()
        self.assertEqual(len(w.opened), 1)
        for action in w.menuBar().actions()[-1].menu().actions():
            if action.text() == "&Welcome screen":
                action.trigger()
        self.assertEqual(len(w.opened), 2)

    def test_the_manual_button_makes_the_pdf_and_opens_it(self):
        w = self.window()
        w.show_welcome()
        w.opened[0].manual_button.click()
        target = self.dir / "exports" / "ColorBench Manual.pdf"
        self.assertEqual((w.files, w.warnings), ([target], []))
        self.assertEqual(target.read_bytes()[:5], b"%PDF-")

    def test_the_person_is_told_when_the_manual_cannot_be_made_or_opened(self):
        w = self.window()
        w._open_path = lambda path: False
        self.assertFalse(w.open_manual())
        self.assertIn("ColorBench Manual.pdf", w.warnings[-1])
        (self.dir / "blocked").write_text("a file where the folder should be")
        w.db_path = self.dir / "blocked" / "c.db"
        self.assertFalse(w.open_manual())
        self.assertIn("could not be made", w.warnings[-1])

    def test_the_tutorial_page_has_no_sidebar_row(self):
        w = self.window()
        w.navigate("tutorial")
        self.assertEqual((w.current_key(), w.windowTitle()), ("tutorial", "Tutorial - ColorBench"))
        self.assertIsInstance(w.stack.currentWidget(), TutorialPage)
        self.assertEqual(w.sidebar.currentRow(), -1)
        self.assertNotIn("tutorial", w.keys())

    def test_about_is_a_real_page_and_help_reaches_it_and_the_tutorial(self):
        w = self.window()
        self.assertTrue(w.show_page("about"))
        self.assertIsInstance(w.pages["about"], AboutPage)
        self.assertGreater(w.pages["about"].table.rowCount(), 50, "refreshed when shown")
        help_menu = w.menuBar().actions()[-1].menu()
        labels = [a.text() for a in help_menu.actions()]
        self.assertEqual(labels, ["&Tutorial", "&Welcome screen", "&About ColorBench"])
        help_menu.actions()[0].trigger()
        self.assertEqual(w.current_key(), "tutorial")
        help_menu.actions()[2].trigger()
        self.assertEqual(w.current_key(), "about")


if __name__ == "__main__":
    unittest.main()
