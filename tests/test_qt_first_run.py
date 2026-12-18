# rev 1.0
"""First start (ask where the library is), Stop ColorBench (--stop and the graceful quit) -- step 6."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QCoreApplication, QSettings, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from colorbench.qt import first_run, main as qt_main
from colorbench.qt.single_instance import SingleInstance
from fixture_db import fixture_db_path

_settings_dir = None


def setUpModule():
    global _settings_dir
    _settings_dir = tempfile.TemporaryDirectory()
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, _settings_dir.name)
    qt_main.make_application(["colorbench-tests"])


def tearDownModule():
    _settings_dir.cleanup()


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.lib = self.root / "lib"; self.lib.mkdir()
        shutil.copy2(fixture_db_path(), self.lib / "colorbench.db")

    def dialog(self, sources):
        d = first_run.FirstRunDialog(sources, self.root / "data")
        self.addCleanup(d.deleteLater)
        return d

    def test_with_a_library_to_offer_it_is_the_default(self):
        d = self.dialog([self.lib])
        self.assertTrue(d.options[0][0].isChecked())
        self.assertIn(str(self.lib), d.options[0][0].text())
        self.assertEqual(d.selection(), self.lib)

    def test_new_library_gives_none(self):
        d = self.dialog([self.lib])
        d.new_radio.setChecked(True)
        self.assertIsNone(d.selection())

    def test_with_nothing_to_offer_a_new_library_is_the_default(self):
        d = self.dialog([])
        self.assertTrue(d.new_radio.isChecked())
        self.assertIsNone(d.selection())

    def test_a_folder_picked_by_hand_must_hold_a_library(self):
        d = self.dialog([])
        d.browse(folder=str(self.root))
        self.assertIn("There is no ColorBench library", d.error.text())
        self.assertTrue(d.new_radio.isChecked())
        d.browse(folder=str(self.lib))
        self.assertEqual(d.error.text(), "")
        self.assertEqual(d.selection(), self.lib)
        d.new_radio.setChecked(True)
        self.assertIsNone(d.selection())
        d.pick_radio.setChecked(True)
        self.assertEqual(d.selection(), self.lib)

    def test_cancelling_the_browser_changes_nothing(self):
        d = self.dialog([])
        d.browse(folder="")
        self.assertTrue(d.new_radio.isChecked())

    def test_ask_reports_a_closed_dialog_as_quit(self):
        with mock.patch.object(first_run.FirstRunDialog, "exec", return_value=0):
            self.assertEqual(first_run.ask([], self.root), (False, None))
        with mock.patch.object(first_run.FirstRunDialog, "exec", return_value=1):
            self.assertEqual(first_run.ask([self.lib], self.root), (True, self.lib))


class MainFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.lib = self.root / "lib"; self.lib.mkdir()
        shutil.copy2(fixture_db_path(), self.lib / "colorbench.db")
        (self.lib / "photos").mkdir(); (self.lib / "photos" / "p.jpg").write_bytes(b"jpg")
        QSettings("ColorBench", "ColorBench").clear()

    def run_main(self, ask_result):
        """Run main() with the first-run answer given, and the window closed straight after it shows."""
        def finish():
            modal = QApplication.activeModalWidget()
            if modal:
                modal.close()
            QTimer.singleShot(100, QCoreApplication.quit)
        timer = QTimer()                      # stopped afterwards: a timer left pending would end a later test's loop
        timer.setSingleShot(True)
        timer.timeout.connect(finish)
        timer.start(800)
        try:
            with mock.patch.object(qt_main, "DATA_DIR", self.data), \
                 mock.patch("colorbench.qt.first_run.ask", return_value=ask_result) as ask:
                code = qt_main.main(["colorbench"])
        finally:
            timer.stop()
        return code, ask

    def test_copying_an_existing_library_on_first_start(self):
        code, ask = self.run_main((True, self.lib))
        self.assertEqual(code, 0)
        ask.assert_called_once()
        with closing(sqlite3.connect(self.data / "colorbench.db")) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM colors").fetchone()[0], 864)
        self.assertEqual((self.data / "photos" / "p.jpg").read_bytes(), b"jpg")
        self.assertTrue((self.lib / "colorbench.db").exists(), "the original is still there")

    def test_a_new_library_on_first_start(self):
        code, _ = self.run_main((True, None))
        self.assertEqual(code, 0)
        with closing(sqlite3.connect(self.data / "colorbench.db")) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM colors").fetchone()[0], 128)

    def test_closing_the_question_quits_without_creating_a_library(self):
        code, _ = self.run_main((False, None))
        self.assertEqual(code, 0)
        self.assertFalse((self.data / "colorbench.db").exists())

    def test_an_existing_library_is_not_asked_about(self):
        self.data.mkdir()
        shutil.copy2(fixture_db_path(), self.data / "colorbench.db")
        code, ask = self.run_main((True, None))
        ask.assert_not_called()

    def test_a_failed_copy_is_reported_and_nothing_is_half_made(self):
        with mock.patch.object(QMessageBox, "critical") as critical:
            self.lib.joinpath("colorbench.db").write_bytes(b"not a database" * 50)
            code, _ = self.run_main((True, self.lib))
        self.assertEqual(code, 1)
        critical.assert_called_once()
        self.assertFalse((self.data / "colorbench.db").exists())


class StopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def test_stop_with_nothing_running_says_so(self):
        with mock.patch.object(qt_main, "DATA_DIR", self.folder):
            self.assertEqual(qt_main.main(["colorbench", "--stop"]), 1)

    def stop_from_another_process(self, owner_asked):
        """Run `python -m colorbench.qt --stop` in a separate process while this one answers (as the real program would)."""
        import subprocess, sys
        env = {**os.environ, "COLORBENCH_DATA": str(self.folder), "QT_QPA_PLATFORM": "offscreen"}
        project = Path(__file__).resolve().parents[1]
        proc = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "colorbench.qt", "--stop"], cwd=project, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        timer = QTimer()
        timer.timeout.connect(lambda: QCoreApplication.quit() if proc.poll() is not None else None)
        timer.start(50)
        QTimer.singleShot(20000, QCoreApplication.quit)
        QCoreApplication.instance().exec()
        timer.stop()
        proc.wait(timeout=10)
        self.stderr = proc.stderr.read()
        return proc.returncode

    def test_stop_asks_the_running_instance_to_quit(self):
        owner = SingleInstance(self.folder)
        self.assertTrue(owner.acquire())
        self.addCleanup(owner.release)
        asked = []
        owner.listen(lambda: None, lambda: asked.append(1))
        self.assertEqual(self.stop_from_another_process(asked), 0, getattr(self, "stderr", ""))
        self.assertEqual(asked, [1])

    def test_the_quit_message_is_not_mistaken_for_a_raise(self):
        owner = SingleInstance(self.folder)
        self.assertTrue(owner.acquire())
        self.addCleanup(owner.release)
        raised = []
        owner.listen(lambda: raised.append(1), lambda: None)
        self.assertEqual(self.stop_from_another_process(raised), 0)
        self.assertEqual(raised, [])

    def test_stop_application_closes_the_windows_and_quits(self):
        app = mock.Mock()
        qt_main.stop_application(app)
        app.closeAllWindows.assert_called_once()
        app.quit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
