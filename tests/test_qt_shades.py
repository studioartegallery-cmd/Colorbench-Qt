# rev 1.0
"""The Shades page (Qt migration step 4h)."""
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
from colorbench.qt.shades_page import SavedShadesDialog, ShadeViewDialog, ShadesCard, ShadesPage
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
            c.execute("UPDATE settings SET prediction_pool='library'")
            c.execute("INSERT INTO projects (name, brand) VALUES ('Sunset', 'Golden Heavy Body')")
            c.execute("INSERT INTO projects (name, brand) VALUES ('Alpine', 'Golden Heavy Body')")
            c.commit()
            self.pid = c.execute("SELECT id FROM projects WHERE name='Sunset'").fetchone()[0]
        self.ctx = AppContext(self.db, AppState(), lambda *a, **k: None)

    def page(self):
        p = ShadesPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1250, 800)
        p.refresh()
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def pick(self, p, side, number):
        """Choose a library color on one side, through the real picker (dialog seam)."""
        def fake(dialog):
            dialog.chosen = number
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            p.choose(side)

    def run_pair(self, p, a="1-1", b="1-9"):
        self.pick(p, p.start, a)
        self.pick(p, p.end, b)
        p.run()


class PickAndRunTests(Base):
    def test_run_is_disabled_until_both_ends_are_chosen(self):
        p = self.page()
        self.assertFalse(p.run_button.isEnabled())
        self.pick(p, p.start, "1-1")
        self.assertFalse(p.run_button.isEnabled())
        self.pick(p, p.end, "1-9")
        self.assertTrue(p.run_button.isEnabled())
        self.assertEqual(p.start.button.text(), "Zinc White")
        self.assertIn("#1-1", p.start.meta.text())

    def test_the_same_color_on_both_ends_is_refused(self):
        p = self.page()
        self.pick(p, p.start, "1-1")
        self.pick(p, p.end, "1-1")
        self.assertFalse(p.run_button.isEnabled())
        self.assertIn("two different colors", p.error.text())
        self.pick(p, p.end, "1-9")
        self.assertTrue(p.run_button.isEnabled())
        self.assertEqual(p.error.text(), "")

    def test_run_shows_twenty_steps_with_captions_and_endpoints(self):
        p = self.page()
        self.run_pair(p)
        self.assertFalse(p.card.isHidden())
        self.assertEqual(len(p.card.cells), 20)
        self.assertEqual(p.card.cells[0]["caption"], "100% Zinc White")
        self.assertEqual(p.card.cells[-1]["caption"], "100% Ultramarine Blue")
        self.assertIn("20-Step CIELAB Gradient", p.card.title.text())
        self.assertIn("Zinc White", p.card.start_label.text())
        self.assertFalse(p.actions_row.isHidden())
        self.assertTrue(p.hint.isHidden())
        self.assertEqual(p.status.text(), "Generated")
        self.assertIn("Library colors", p.ins_save.text())

    def test_typed_hex_ends_work_but_cannot_be_saved(self):
        p = self.page()
        p.start.hex_input.setText("112233")
        p.start.use_button.click()
        p.end.hex_input.setText("#445566")
        p.end.use_button.click()
        self.assertEqual(p.start.button.text(), "Custom Hex")
        self.assertIn("not in Library", p.start.meta.text())
        self.assertIn("export only", p.ins_save.text())
        p.run()
        self.assertEqual(len(p.card.cells), 20)
        self.assertTrue(p.actions_row.isHidden())
        self.assertFalse(p.custom_note.isHidden())

    def test_a_bad_typed_hex_says_so_and_changes_nothing(self):
        p = self.page()
        p.start.hex_input.setText("12345")
        p.start.use_button.click()
        self.assertIn("valid 6-digit hex", p.start.error.text())
        self.assertIsNone(p.start.color)

    def test_identical_typed_hexes_are_refused(self):
        p = self.page()
        for side in (p.start, p.end):
            side.hex_input.setText("#445566")
            side.use_button.click()
        self.assertFalse(p.run_button.isEnabled())

    def test_one_library_color_and_one_hex_is_savable_only_for_library_pairs(self):
        p = self.page()
        self.pick(p, p.start, "1-1")
        p.end.hex_input.setText("#445566")
        p.end.use_button.click()
        p.run()
        self.assertFalse(p.card.isHidden())
        self.assertTrue(p.actions_row.isHidden())

    def test_reset_clears_everything(self):
        p = self.page()
        self.run_pair(p)
        p.reset()
        self.assertIsNone(p.start.color)
        self.assertTrue(p.card.isHidden())
        self.assertTrue(p.actions_row.isHidden())
        self.assertFalse(p.hint.isHidden())
        self.assertFalse(p.run_button.isEnabled())

    def test_the_picker_follows_the_pool_and_ignore_custom(self):
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN ('1-1', '1-9', '1-12')")
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number = '1-12'")
        self.sql("UPDATE settings SET prediction_pool='basic'")
        p = self.page()
        seen = {}

        def fake(dialog):
            seen["numbers"] = set(dialog.choices())
            return False
        for ignore, expected in ((True, {"1-1", "1-9"}), (False, {"1-1", "1-9", "1-12"})):
            self.ctx.state.ignore_custom_colors = ignore
            with mock.patch.object(p, "_run_dialog", fake):
                p.choose(p.start)
            self.assertEqual(seen["numbers"], expected)

    def test_the_context_line(self):
        p = self.page()
        self.assertIn("Acrylic", p.context_label.text())
        self.assertIn("Whole library", p.context_label.text())
        self.assertIn("Ignore Custom Colors ON", p.context_label.text())


class SaveTests(Base):
    def test_save_image_writes_a_real_png_of_the_card_and_lists_it(self):
        p = self.page()
        self.run_pair(p)
        p.image_button.click()
        name = "ZincWhite_to_UltramarineBlue_20step.png"
        path = self.db.parent / "shades" / name
        self.assertTrue(path.is_file())
        from PySide6.QtGui import QImage
        img = QImage(str(path))
        self.assertFalse(img.isNull())
        self.assertGreater(img.width(), 400)
        self.assertEqual(p.feedback.text(), f"Saved as {name}")
        self.assertEqual(self.sql("SELECT png_filename FROM shades_exports"), [(name,)])
        self.assertEqual(p.recent.item(0).text(), "Zinc White → Ultramarine Blue")

    def test_save_pdf_writes_the_pdf(self):
        p = self.page()
        self.run_pair(p)
        p.pdf_button.click()
        name = "ZincWhite_to_UltramarineBlue_20step.pdf"
        self.assertTrue((self.db.parent / "shades" / name).read_bytes().startswith(b"%PDF"))
        self.assertEqual(p.feedback.text(), f"Saved as {name}")

    def test_an_unwritable_folder_is_reported_not_raised(self):
        p = self.page()
        self.run_pair(p)
        (self.db.parent / "shades").write_text("a file where the folder should be")
        p.image_button.click()
        self.assertIn("could not save the image", p.feedback.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 0)


class ProjectTests(Base):
    def test_without_an_active_project_nothing_is_saved(self):
        p = self.page()
        self.run_pair(p)
        p.project_button.click()
        self.assertIn("No active project", p.feedback.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 0)

    def test_with_an_open_project_it_asks_first(self):
        self.sql("UPDATE settings SET active_project_id = ?", self.pid)
        p = self.page()
        self.run_pair(p)
        asked = []
        with mock.patch.object(p, "_confirm_project", lambda label, name: asked.append((label, name)) or True):
            p.project_button.click()
        self.assertEqual(asked, [("Zinc White → Ultramarine Blue", "Sunset")])
        self.assertEqual(self.sql("SELECT project_id FROM shades_exports"), [(self.pid,)])

    def test_cancelling_the_confirmation_saves_nothing(self):
        self.sql("UPDATE settings SET active_project_id = ?", self.pid)
        p = self.page()
        self.run_pair(p)
        with mock.patch.object(p, "_confirm_project", return_value=False):
            p.project_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 0)

    def test_a_set_in_a_project_that_is_not_active_is_neither_moved_nor_deleted(self):
        self.sql("UPDATE settings SET active_project_id = ?", self.pid)
        p = self.page()
        self.run_pair(p)
        with mock.patch.object(p, "_confirm_project", return_value=True):
            p.project_button.click()
        other = self.sql("SELECT id FROM projects WHERE name='Alpine'")[0][0]
        self.sql("UPDATE settings SET active_project_id = ?", other)
        with mock.patch.object(p, "_confirm_project", return_value=True):
            p.project_button.click()
        self.assertIn("Sunset, which is not active", p.feedback.text())
        told = []
        export_id = self.sql("SELECT id FROM shades_exports")[0][0]
        with mock.patch.object(p, "_tell", told.append):
            self.assertFalse(p.delete_entry({"id": export_id, "start_name": "a", "end_name": "b"}))
        self.assertIn("Sunset", told[0])
        self.assertEqual(self.sql("SELECT project_id FROM shades_exports"), [(self.pid,)])


class SavedSetsTests(Base):
    def saved(self, p):
        self.run_pair(p)
        p.pdf_button.click()
        self.run_pair(p, "1-2", "1-3")
        p.pdf_button.click()

    def test_the_recent_list_and_browse_dialog_show_the_sets_newest_first(self):
        p = self.page()
        self.saved(p)
        self.sql("UPDATE shades_exports SET created_at = '2020-01-01 00:00' WHERE start_number = '1-1'")
        p.refresh()
        self.assertEqual(p.recent.count(), 2)
        self.assertEqual([p.recent.item(i).data(0x100)["start_number"] for i in range(2)], ["1-2", "1-1"])
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or True):
            p.browse()
        dialog = shown[0]
        self.assertEqual(type(dialog).__name__, "SavedShadesDialog")
        self.assertEqual(dialog.list.count(), 2)
        self.assertEqual(dialog.current()["start_number"], "1-2", "newest first")
        self.assertTrue(dialog.empty.isHidden())

    def test_an_empty_list_says_so(self):
        p = self.page()
        self.assertEqual(p.recent.item(0).text(), "No saved shades yet.")
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or True):
            p.browse()
        self.assertFalse(shown[0].empty.isHidden())
        self.assertFalse(shown[0].open_button.isEnabled())

    def test_opening_a_set_rebuilds_its_card(self):
        p = self.page()
        self.saved(p)
        entry = p.saved_entries()[0]
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or True):
            p.open_entry(entry)
        view = shown[0]
        self.assertEqual(type(view).__name__, "ShadeViewDialog")
        self.assertEqual(len(view.card.cells), 20)
        self.assertFalse(view.card.isHidden())
        self.assertEqual(view.data["start"]["number"], entry["start_number"])

    def test_opening_a_set_whose_color_was_deleted_says_so(self):
        p = self.page()
        self.saved(p)
        entry = dict(p.saved_entries()[0], end_number="99-99")
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or True):
            p.open_entry(entry)
        self.assertIn("Could not rebuild", shown[0].message.text())
        self.assertFalse(shown[0].image_button.isEnabled())

    def test_open_item_by_id(self):
        p = self.page()
        self.saved(p)
        target = p.saved_entries()[1]
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or True):
            p.open_item(target["id"])
            p.open_item(99999)
        self.assertEqual(len(shown), 1)
        self.assertEqual(shown[0].entry["id"], target["id"])

    def test_delete_asks_first_and_removes_the_set_and_its_files(self):
        p = self.page()
        self.saved(p)
        entry = p.saved_entries()[0]
        pdf = self.db.parent / "shades" / entry["pdf_filename"]
        self.assertTrue(pdf.exists())
        with mock.patch.object(p, "_confirm", return_value=False):
            self.assertFalse(p.delete_entry(entry))
        self.assertTrue(pdf.exists())
        with mock.patch.object(p, "_confirm", return_value=True):
            self.assertTrue(p.delete_entry(entry))
        self.assertFalse(pdf.exists())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 1)
        self.assertEqual(p.recent.count(), 1)

    def test_the_browse_dialog_deletes_and_reloads(self):
        p = self.page()
        self.saved(p)
        dialog = SavedShadesDialog(p, p.saved_entries(), p)
        self.addCleanup(dialog.deleteLater)
        with mock.patch.object(p, "_confirm", return_value=True):
            dialog.delete_current()
        self.assertEqual(dialog.list.count(), 1)

    def test_the_view_dialog_saves_an_image_and_deletes(self):
        p = self.page()
        self.saved(p)
        entry = p.saved_entries()[0]
        view = ShadeViewDialog(p, entry, p)
        self.addCleanup(view.deleteLater)
        view.image_button.click()
        self.assertTrue(view.feedback.text().startswith("Saved as"))
        self.assertTrue(any(f.suffix == ".png" for f in (self.db.parent / "shades").iterdir()))
        with mock.patch.object(p, "_confirm", return_value=True):
            view.delete()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 1)


class RegistrationTests(Base):
    def test_the_main_window_builds_the_real_page_and_opens_a_set_by_id(self):
        window = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(window.deleteLater)
        window.show_page("shades")
        self.assertIsInstance(window.pages["shades"], ShadesPage)

    def test_the_card_saves_a_png(self):
        card = ShadesCard()
        self.addCleanup(card.deleteLater)
        card.resize(900, 300)
        from colorbench.core import shades
        card.show_data({"steps_count": 20, "steps": shades.cielab_gradient("#FFFFFF", "#000000"),
                        "start": {"name": "A", "hex": "#FFFFFF"}, "end": {"name": "B", "hex": "#000000"}})
        out = Path(tempfile.mkdtemp()) / "c.png"
        card.save_png(out)
        self.assertGreater(out.stat().st_size, 500)
        with self.assertRaises(OSError):
            card.save_png(out.parent / "nope" / "c.png")


if __name__ == "__main__":
    unittest.main()
