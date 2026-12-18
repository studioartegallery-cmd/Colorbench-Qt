# rev 1.0
"""The Inspect page and the photo hand-off to Prediction (Qt migration step 4n)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from PIL import Image
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLabel

from colorbench.qt import main as qt_main
from colorbench.qt.inspect_page import InspectPage
from colorbench.qt.prediction_page import PredictionPage
from colorbench.qt.state import AppContext, AppState
from fixture_db import fixture_db_path

BASIC = ["1-1", "1-2", "1-3", "1-9", "1-12", "1-20", "1-41", "1-60"]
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
        self.sql("UPDATE settings SET prediction_pool='basic'")
        for n in BASIC:
            self.sql("UPDATE colors SET is_basic = 1 WHERE number = ?", n)
        self.nav = []
        self.ctx = AppContext(self.db, AppState(), lambda key, **kw: self.nav.append((key, kw)))
        self.photo = self.make_photo("warm.png", (163, 81, 47))

    def make_photo(self, name, rgb):
        path = Path(self.tmp.name) / name
        Image.fromarray(np.full((30, 40, 3), rgb, dtype="uint8")).save(path)
        return str(path)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows


class InspectPageTests(Base):
    def page(self):
        p = InspectPage(self.ctx)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.shutdown)
        p.resize(900, 800)
        p.show()
        self.addCleanup(p.hide)
        return p

    def load(self, p, path=None):
        p.load_photo(path or self.photo)
        p.wait_for_work()

    def test_it_starts_empty(self):
        p = self.page()
        self.assertFalse(p.done_button.isEnabled())
        self.assertTrue(p.result_row.isHidden())
        self.assertEqual(p.workflow["source"].text(), "No file selected")
        self.assertEqual(p.workflow["measurement"].text(), "Not measured")

    def test_a_photo_is_measured_and_shown(self):
        p = self.page()
        self.assertFalse(p.preview.pixmap() is not None and not p.preview.pixmap().isNull())
        self.load(p)
        self.assertEqual(p.hex, "#A3512F")
        self.assertEqual(p.hex_label.text(), "#A3512F")
        self.assertFalse(p.result_row.isHidden())
        self.assertTrue(p.done_button.isEnabled())
        self.assertEqual((p.workflow["source"].text(), p.workflow["measurement"].text(), p.workflow["hex"].text()),
                         ("warm.png", "Measured", "#A3512F"))
        self.assertFalse(p.preview.pixmap().isNull())
        self.assertTrue(p.choose_button.isEnabled())
        self.assertIsNone(p.worker)
        self.assertIn("Press Done", p.status.text())

    def test_choose_photo_uses_the_seam_and_ignores_a_cancel(self):
        p = self.page()
        p._choose_photo = lambda: ""
        p.choose_button.click()
        self.assertIsNone(p.path)
        p._choose_photo = lambda: self.photo
        p.choose_button.click()
        p.wait_for_work()
        self.assertEqual(p.hex, "#A3512F")

    def test_a_second_photo_replaces_the_first(self):
        p = self.page()
        self.load(p)
        self.load(p, self.make_photo("blue.png", (40, 90, 160)))
        self.assertEqual((p.hex, p.workflow["source"].text()), ("#285AA0", "blue.png"))

    def test_the_page_is_locked_while_measuring(self):
        p = self.page()
        p.load_photo(self.photo)
        self.assertFalse(p.choose_button.isEnabled())
        self.assertFalse(p.done_button.isEnabled())
        self.assertEqual(p.workflow["measurement"].text(), "Measuring…")
        first = p.worker
        p.load_photo(self.make_photo("x.png", (1, 2, 3)))
        self.assertIs(p.worker, first)
        p.wait_for_work()
        self.assertEqual(p.hex, "#A3512F")

    def test_a_bad_photo_is_reported_and_nothing_can_be_done_with_it(self):
        p = self.page()
        bad = Path(self.tmp.name) / "junk.png"
        bad.write_bytes(b"nope")
        self.load(p, str(bad))
        self.assertTrue(p.status.text().startswith("Could not read that photo -- "), p.status.text())
        self.assertEqual(p.workflow["measurement"].text(), "Failed")
        self.assertTrue(p.result_row.isHidden())
        self.assertFalse(p.done_button.isEnabled())
        self.assertTrue(p.preview.pixmap().isNull())
        self.assertEqual(p.preview.text(), "No preview for this file")
        self.assertTrue(p.choose_button.isEnabled())

    def test_a_failed_photo_after_a_good_one_clears_the_old_result(self):
        p = self.page()
        self.load(p)
        bad = Path(self.tmp.name) / "junk.png"
        bad.write_bytes(b"nope")
        self.load(p, str(bad))
        self.assertIsNone(p.hex)
        self.assertTrue(p.result_row.isHidden())
        p.done()
        self.assertEqual(self.nav, [])

    def test_copy_hex(self):
        p = self.page()
        p.copy_button.click()
        self.assertEqual(p.copy_note.text(), "")
        self.load(p)
        p.copy_button.click()
        self.assertEqual(QGuiApplication.clipboard().text(), "#A3512F")
        self.assertEqual(p.copy_note.text(), "Copied #A3512F")

    def test_done_hands_the_color_and_photo_to_prediction(self):
        p = self.page()
        self.load(p)
        p.done_button.click()
        self.assertEqual(self.nav, [("prediction", {"target_hex": "#A3512F", "photo": (self.photo, "warm.png")})])

    def test_exit_clears_and_goes_to_the_library(self):
        p = self.page()
        self.load(p)
        p.exit_button.click()
        self.assertEqual(self.nav, [("library", {})])
        self.assertIsNone(p.hex)
        self.assertTrue(p.result_row.isHidden())
        self.assertFalse(p.done_button.isEnabled())
        self.assertEqual(p.workflow["source"].text(), "No file selected")
        self.assertEqual(p.preview.text(), "No photo chosen")

    def test_shutdown_waits_for_a_running_measurement(self):
        p = self.page()
        p.load_photo(self.photo)
        p.shutdown()
        self.assertFalse(p.worker.isRunning())
        p.wait_for_work()
        self.assertEqual(p.hex, "#A3512F")


class PredictionHandOffTests(Base):
    def page(self):
        p = PredictionPage(self.ctx)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.shutdown)
        p.resize(1100, 900)
        p.refresh()
        return p

    def searched(self, p):
        p.receive(target_hex="#A3512F", photo=(self.photo, "warm.png"))
        p.suggest()
        p.wait_for_search()
        for _ in range(5):
            QCoreApplication.processEvents()

    def accept(self, p, name="Photo Rust", **dialog):
        seen = []

        def fake(d):
            seen.append(d)
            d.name.setText(name)
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            res = p.accept_result()
        return res, seen

    def test_receive_sets_the_target_and_shows_the_photo(self):
        p = self.page()
        self.assertTrue(p.photo_label.isHidden())
        p.receive(target_hex="a3512f", photo=(self.photo, "warm.png"))
        self.assertEqual(p.hex_input.text(), "#A3512F")
        self.assertFalse(p.photo_label.isHidden())
        self.assertIn("warm.png", p.photo_label.text())
        p.receive(photo=None)
        self.assertTrue(p.photo_label.isHidden())
        self.assertEqual(p.hex_input.text(), "#A3512F", "the target stays")

    def test_main_window_passes_extra_arguments_to_receive(self):
        from colorbench.qt.mainwindow import MainWindow
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.close)
        w.navigate("prediction", target_hex="#112233", photo=(self.photo, "warm.png"))
        page = w.pages["prediction"]
        self.assertEqual((page.hex_input.text(), page.photo), ("#112233", (self.photo, "warm.png")))

    def test_accept_saves_the_photos_color_with_the_photo_and_the_recipe(self):
        p = self.page()
        self.searched(p)
        res, dialogs = self.accept(p)
        self.assertEqual(dialogs[0].__class__.__name__, "AcceptDialog")
        self.assertTrue(res["number"])
        n = res["number"]
        self.assertEqual(self.sql("SELECT name, hex_value, is_custom_mix FROM colors WHERE number = ?", n), [("Photo Rust", "#A3512F", 1)])
        rec = self.sql("SELECT photo_filename, original_photo_filename, measured_hex, photo_only, delta_e, verification_state "
                       "FROM recipes WHERE color_number = ?", n)[0]
        self.assertEqual(rec[:4], (f"{n}.png", "warm.png", "#A3512F", 1))
        self.assertIsNotNone(rec[4])
        self.assertEqual(rec[5], "replace")
        photos = Path(self.tmp.name) / "photos"
        self.assertTrue((photos / f"{n}.png").exists() and (photos / f"{n}_crop.jpg").exists())
        self.assertIn(f"#{n} — Photo Rust, with its photo.", p.saved_label.text())
        self.assertFalse(p.show_in_library_button.isHidden())
        self.assertIsNone(p.photo)
        self.assertTrue(p.photo_label.isHidden())

    def test_the_dialog_shows_the_photos_hex_not_the_recipes(self):
        p = self.page()
        self.searched(p)
        self.assertNotEqual(p.result["achieved_hex"], "#A3512F")
        _, dialogs = self.accept(p)
        text = " ".join(l.text() for l in dialogs[0].findChildren(QLabel))
        self.assertIn("#A3512F", text)
        self.assertNotIn(p.result["achieved_hex"], text)

    def test_a_name_that_already_has_a_card_is_refused_and_nothing_is_saved(self):
        p = self.page()
        self.searched(p)
        res, _ = self.accept(p, "Taken")
        self.assertIsNotNone(res)
        p.receive(photo=(self.photo, "warm.png"))
        colors = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        res, _ = self.accept(p, "taken")
        self.assertIsNone(res)
        self.assertIn("already has a card", p.error.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], colors)
        self.assertIsNotNone(p.photo, "the photo stays attached so another name can be tried")

    def test_the_photo_color_can_also_be_saved_to_the_open_project(self):
        self.sql("INSERT INTO projects (name, brand) VALUES ('Sunset', 'Golden Heavy Body')")
        self.sql("UPDATE settings SET active_project_id = 1")
        p = self.page()
        self.searched(p)

        def fake(d):
            d.name.setText("In Project")
            d.to_project.setChecked(True)
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            res = p.accept_result()
        self.assertEqual(self.sql("SELECT color_number FROM project_colors"), [(res["number"],)])
        self.assertIn("Also saved to Sunset.", p.saved_label.text())

    def test_without_a_photo_accept_still_saves_the_predicted_color(self):
        p = self.page()
        p.hex_input.setText("#A3512F")
        p.suggest(); p.wait_for_search()
        for _ in range(5):
            QCoreApplication.processEvents()
        res, _ = self.accept(p, "No Photo")
        self.assertEqual(self.sql("SELECT photo_only FROM recipes WHERE color_number = ?", res["number"])[0][0], None)

    def test_cancelling_the_dialog_keeps_the_photo_and_saves_nothing(self):
        p = self.page()
        self.searched(p)
        colors = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        with mock.patch.object(p, "_run_dialog", lambda d: False):
            self.assertIsNone(p.accept_result())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], colors)
        self.assertIsNotNone(p.photo)

    def test_a_photo_that_vanished_is_reported(self):
        p = self.page()
        self.searched(p)
        Path(self.photo).unlink()
        res, _ = self.accept(p)
        self.assertIsNone(res)
        self.assertIn("no longer there", p.error.text())


if __name__ == "__main__":
    unittest.main()
