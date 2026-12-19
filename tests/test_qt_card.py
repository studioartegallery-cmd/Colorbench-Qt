# rev 1.1
"""The Color Card page and its crop dialog (Qt migration step 4p)."""
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from PIL import Image
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QPushButton

from colorbench.qt import main as qt_main
from colorbench.qt.card_page import CardPage, CropDialog, CropView
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.state import AppContext, AppState
from fixture_db import fixture_db_path

ING = json.dumps([
    {"number": "1-9", "name": "Ultramarine Blue", "brand": "Golden Heavy Body", "hex": "#353463", "percentage": 60.0},
    {"number": "1-45", "name": "Phthalo Blue", "brand": "", "hex": "#123D6B", "percentage": 40.0}])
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
        self.navigated = []
        self.ctx = AppContext(self.db, AppState(), navigator=lambda key, **k: self.navigated.append((key, k)))
        a = np.zeros((80, 120, 3)); a[:, :60] = (200, 40, 30); a[:, 60:] = (30, 90, 180)
        self.photo = self.dir / "a.png"
        Image.fromarray(a.astype("uint8")).save(self.photo)
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, target_hex, achieved_hex, delta_e) "
                 "VALUES ('1-9', '2026-01-01T10:00:00', ?, '#223366', '#353463', 4.2)", ING)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def page(self, number="1-9", return_to=None):
        p = CardPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.show_color(number)
        if return_to:
            p.receive(return_to=return_to)
        p._choose_photo = lambda: str(self.photo)
        p.dialogs = []
        p.crop_to = (0, 0, 60)

        def run(dialog):
            p.dialogs.append(dialog)
            if p.crop_to is None:
                return False
            dialog.crop = p.crop_to
            return True
        p._run_dialog = run
        p.opened = []
        p._open_path = p.opened.append
        return p

    def texts(self, p):
        from PySide6.QtWidgets import QLabel
        return [l.text() for l in p.body.findChildren(QLabel)]


class NoCardTests(Base):
    def test_a_color_without_a_recipe(self):
        p = self.page("1-45")
        self.assertIn("has no recipe, so it has no card", p.notice.text())
        self.assertIsNone(p.title_label)
        p.exit_button.click()
        self.assertEqual(self.navigated, [("library", {})])

    def test_an_unknown_color(self):
        p = self.page("9-999")
        self.assertIn("Color not found.", self.texts(p))


class MixCardTests(Base):
    def test_what_the_card_shows(self):
        p = self.page()
        self.assertEqual((p.title_label.text(), p.hex_label.text()),
                         (self.sql("SELECT name FROM colors WHERE number = '1-9'")[0][0],
                          self.sql("SELECT hex_value FROM colors WHERE number = '1-9'")[0][0]))
        self.assertEqual(p.meta_label.text(), "Card #1-9 — created 2026-01-01T10:00:00")
        self.assertEqual(p.match_label.text(), "Fair match — achieves #353463 against target #223366, ΔE 4.2")
        self.assertEqual([l.text() for l in p.ingredient_rows],
                         ["#1-9 Ultramarine Blue (Golden Heavy Body) — 60.0%", "#1-45 Phthalo Blue — 40.0%"])
        self.assertEqual(p.revision_label.text(), "Not yet exported.")
        self.assertEqual(p.msgbox.text(), "")
        self.assertFalse(p.measured_hex.isVisible() or p.measured_note.isVisible())
        self.assertIn("no photo yet", self.texts(p))
        self.assertFalse(p.open_button.isEnabled())

    def test_the_stored_decision_and_photo_are_shown(self):
        p = self.page()
        p.replace(); p.save()
        p = self.page()
        self.assertEqual(p.msgbox.text(), "Replaced")
        self.assertEqual((p.measured_hex.text(), p.measured_source.text()), ("#C8281E", "Source: a.png"))
        self.assertTrue(p.measured_note.text().startswith("verified 20"))
        self.assertNotIn("no photo yet", self.texts(p))

    def test_keep_then_save(self):
        p = self.page()
        p.keep_button.click()
        self.assertEqual(p.msgbox.text(), "Kept")
        self.assertEqual(self.sql("SELECT verification_state FROM recipes")[1:] or [], [])
        p.save_button.click()
        self.assertEqual(self.sql("SELECT verification_state FROM recipes WHERE color_number = '1-9'")[0][0], "keep")
        self.assertEqual(p.save_message.text(), "Card saved")
        self.assertEqual(p.msgbox.text(), "Kept")

    def test_save_without_touching_anything_keeps_the_loaded_state(self):
        self.sql("UPDATE recipes SET verification_state = 'replace' WHERE color_number = '1-9'")
        p = self.page()
        p.save_button.click()
        self.assertEqual(self.sql("SELECT verification_state FROM recipes")[0][0], "replace")
        p = self.page()
        p.save_button.click()
        self.assertEqual(self.sql("SELECT verification_state FROM recipes")[0][0], "replace")

    def test_save_without_a_state_means_keep(self):
        p = self.page()
        p.save_button.click()
        self.assertEqual(self.sql("SELECT verification_state FROM recipes")[0][0], "keep")

    def test_replace_previews_and_only_save_records_it(self):
        p = self.page()
        p.replace_button.click()
        self.assertIsInstance(p.dialogs[0], CropDialog)
        self.assertEqual(p.msgbox.text(), "Replaced")
        self.assertEqual((p.measured_hex.text(), p.measured_note.text(), p.measured_source.text()),
                         ("#C8281E", "not yet saved", "Source: a.png"))
        self.assertEqual(self.sql("SELECT verification_state, photo_filename FROM recipes")[0], (None, None))
        self.assertFalse((self.dir / "photos").exists())
        p.save_button.click()
        self.assertEqual(self.sql("SELECT verification_state, photo_filename, measured_hex FROM recipes")[0],
                         ("replace", "1-9.png", "#C8281E"))
        self.assertTrue((self.dir / "photos" / "1-9_crop.jpg").exists())
        self.assertEqual(p.save_message.text(), "Card saved")
        self.assertEqual(p.measured_note.text()[:9], "verified ")

    def test_keep_after_a_pending_replace_drops_the_preview(self):
        p = self.page()
        p.replace_button.click()
        p.keep_button.click()
        self.assertEqual(p.msgbox.text(), "Kept")
        self.assertEqual(p.pending, "keep")
        self.assertIn("no photo yet", self.texts(p))
        self.assertFalse(p.measured_hex.isVisible())
        p.save_button.click()
        self.assertEqual(self.sql("SELECT verification_state, photo_filename FROM recipes")[0], ("keep", None))

    def test_keep_shows_the_stored_photo_again(self):
        p = self.page(); p.replace(); p.save()
        p = self.page()
        p.crop_to = (60, 10, 40)
        p.replace_button.click()
        self.assertEqual(p.measured_hex.text(), "#1E5AB4")
        p.keep_button.click()
        self.assertEqual((p.measured_hex.text(), p.measured_source.text()), ("#C8281E", "Source: a.png"))

    def test_cancelled_choices_change_nothing(self):
        p = self.page()
        p._choose_photo = lambda: ""
        p.replace_button.click()
        self.assertIsNone(p.pending)
        p._choose_photo = lambda: str(self.photo)
        p.crop_to = None
        p.replace_button.click()
        self.assertIsNone(p.pending)
        self.assertEqual(p.msgbox.text(), "")

    def test_a_bad_crop_or_photo_on_save_is_reported_and_keeps_the_page_usable(self):
        p = self.page()
        p.replace_button.click()
        self.photo.unlink()
        p.save_button.click()
        self.assertTrue(p.save_message.text().startswith("Could not read that photo"), p.save_message.text())
        self.assertTrue(p.save_button.isEnabled())
        self.assertEqual(p.save_button.text(), "Save this card")
        self.assertEqual(self.sql("SELECT verification_state FROM recipes")[0][0], None)

    def test_a_crop_outside_the_photo_is_reported_when_replacing(self):
        p = self.page()
        p.crop_to = (900, 900, 40)
        p.replace_button.click()
        self.assertIn("falls outside the photo", p.save_message.text())
        self.assertIsNone(p.pending)

    def test_exit_goes_to_the_library_or_the_palette(self):
        self.page().exit_button.click()
        self.page(return_to="palette").exit_button.click()
        self.assertEqual(self.navigated, [("library", {}), ("palette", {})])

    def test_the_whole_page_renders(self):
        p = self.page(); p.resize(900, 700); p.show()
        self.assertGreater(p.grab().toImage().width(), 800)


class BatchTests(Base):
    def test_prepare_batch_lists_the_cards_ingredients_in_grams(self):
        p = self.page()
        p.batch_button.click()
        dialog, = p.dialogs
        self.assertEqual(len(dialog.gram_labels), len(p.ingredient_rows))
        dialog.total.setValue(20)
        grams = [float(g.text().removesuffix(" g")) for g in dialog.gram_labels]
        self.assertAlmostEqual(sum(grams), 20.0, places=2)


class OtherVariantTests(Base):
    def test_a_photo_only_card(self):
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only, photo_filename, measured_hex, "
                 "verified_at, original_photo_filename, achieved_hex, delta_e) VALUES ('1-45', '2026-01-02', ?, 1, '1-45.png', "
                 "'#445566', '2026-01-02T10:00:00', 'x.jpg', '#123D6B', 1.5)", ING)
        p = self.page("1-45")
        self.assertIn("no photo on file", self.texts(p))
        self.assertIsNone(p.keep_button)
        self.assertIsNone(p.save_button)
        joined = " ".join(self.texts(p))
        self.assertIn("Catalogued from a photograph on 2026-01-02T10:00:00", joined)
        self.assertIn("Source: x.jpg", joined)
        self.assertEqual(p.match_label.text(), "Close match — achieves #123D6B, ΔE 1.5")
        photos = self.dir / "photos"; photos.mkdir()
        shutil.copy2(self.photo, photos / "1-45_crop.jpg")
        p = self.page("1-45")
        self.assertNotIn("no photo on file", self.texts(p))
        self.assertIsNotNone(p.photo_label)

    def test_a_physical_mix_card(self):
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only, physical_mix, measured_hex, verified_at) "
                 "VALUES ('1-1', '2026-01-03', ?, 1, 1, '#778899', '2026-01-03T10:00:00')", ING)
        p = self.page("1-1")
        self.assertEqual(p.hex_label.text(), "#778899")
        joined = " ".join(self.texts(p))
        self.assertIn("Measured via colorimeter on 2026-01-03T10:00:00", joined)
        self.assertNotIn("Enrico", joined)
        self.assertIsNone(p.photo_label)
        self.sql("UPDATE recipes SET photo_filename = '1-1.png' WHERE color_number = '1-1'")
        photos = self.dir / "photos"; photos.mkdir()
        shutil.copy2(self.photo, photos / "1-1_crop.jpg")
        p = self.page("1-1")
        self.assertIn("Measured — with reference photo".upper(), self.texts(p))
        self.assertIn("Reference photo".upper(), self.texts(p))
        self.assertIn("Measured via photo", " ".join(self.texts(p)))
        self.assertIsNotNone(p.photo_label)

    def test_a_card_with_no_ingredients(self):
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only) VALUES ('1-2', '2026-01-03', '[]', 1)")
        self.assertIn("No recipe — Accept was used without a Suggest result.", self.texts(self.page("1-2")))


class ExportTests(Base):
    def test_export_reuse_and_force(self):
        p = self.page()
        p.export_button.click()
        self.assertTrue(p.revision_label.text().startswith("Current revision: 1 — exported 20"))
        name = self.sql("SELECT name FROM colors WHERE number = '1-9'")[0][0]
        self.assertIn(f"file: {name} rev1.pdf", p.revision_label.text())
        self.assertEqual(p.export_message.text(), f'Saved as "{name} rev1.pdf" in the cards folder.')
        self.assertTrue((self.dir / "cards" / f"{name} rev1.pdf").exists())
        self.assertTrue(p.open_button.isEnabled())
        p.export_button.click()
        self.assertIn("No changes since the last export", p.export_message.text())
        p.force_button.click()
        self.assertIn("Saved as", p.export_message.text())
        self.assertEqual(len(self.sql("SELECT * FROM activity_log WHERE event_type = 'card_created'")), 2)

    def test_a_decision_makes_a_new_revision(self):
        p = self.page(); p.export_button.click()
        p.keep_button.click(); p.save_button.click()
        p.export_button.click()
        self.assertIn("Current revision: 2", p.revision_label.text())

    def test_open_pdf_uses_the_seam(self):
        p = self.page(); p.export_button.click()
        p.open_button.click()
        name = self.sql("SELECT name FROM colors WHERE number = '1-9'")[0][0]
        self.assertEqual(p.opened, [self.dir / "cards" / f"{name} rev1.pdf"])

    def test_a_failed_write_is_reported(self):
        (self.dir / "cards").write_text("a file where the folder should be")
        p = self.page(); p.export_button.click()
        self.assertTrue(p.export_message.text().startswith("The PDF was not written"), p.export_message.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM card_exports")[0][0], 0)

    def test_the_other_variants_export_too(self):
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only, physical_mix, measured_hex) "
                 "VALUES ('1-1', '2026-01-03', ?, 1, 1, '#778899')", ING)
        p = self.page("1-1"); p.export_button.click()
        self.assertIn("Saved as", p.export_message.text())


class CropViewTests(Base):
    def view(self, size=(120, 80)):
        img = Image.fromarray(np.full((size[1], size[0], 3), 120, dtype="uint8"))
        v = CropView(img, size)
        self.addCleanup(v.deleteLater)
        v.setMinimumSize(0, 0)
        v.resize(240, 160)               # exactly twice the photo
        return v

    def test_the_square_starts_centered_at_forty_five_percent(self):
        v = self.view()
        x, y, s = v.sq
        self.assertAlmostEqual(s, 36); self.assertAlmostEqual(x, 42); self.assertAlmostEqual(y, 22)
        self.assertEqual(v.crop(), (42, 22, 36))

    def test_dragging_moves_in_photo_pixels_and_stays_inside(self):
        v = self.view()
        r = v.square_rect()
        start = r.center()
        self.assertTrue(v.press(start))
        v.drag(QPointF(start.x() + 20, start.y() + 10))
        self.assertEqual(v.crop(), (52, 27, 36))
        v.drag(QPointF(start.x() + 5000, start.y() + 5000))
        self.assertEqual(v.crop(), (84, 44, 36))
        v.drag(QPointF(start.x() - 5000, start.y() - 5000))
        self.assertEqual(v.crop(), (0, 0, 36))
        v.release()
        v.drag(QPointF(0, 0))
        self.assertEqual(v.crop(), (0, 0, 36))

    def test_the_handle_resizes_and_never_leaves_the_photo(self):
        v = self.view()
        h = v.handle_rect().center()
        self.assertTrue(v.press(h))
        v.drag(QPointF(h.x() + 20, h.y() + 20))
        self.assertEqual(v.crop(), (42, 22, 46))
        v.drag(QPointF(h.x() + 5000, h.y() + 5000))
        self.assertEqual(v.crop(), (42, 22, 58))             # the photo's bottom edge: 80 - 22
        v.drag(QPointF(h.x() - 5000, h.y() - 5000))
        self.assertEqual(v.crop()[2], 15)                    # 30 screen pixels = 15 photo pixels
        self.assertEqual(v.crop()[:2], (42, 22))

    def test_pressing_elsewhere_starts_nothing(self):
        v = self.view()
        self.assertFalse(v.press(QPointF(2, 2)))

    def test_it_follows_the_window_size(self):
        v = self.view(); v.resize(480, 320)
        self.assertAlmostEqual(v.scale(), 4)
        v.resize(480, 160)
        self.assertAlmostEqual(v.scale(), 2); self.assertAlmostEqual(v.origin().x(), 120)

    def test_real_mouse_events_drive_it(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        v = self.view(); v.show()
        c = v.square_rect().center().toPoint()
        QTest.mousePress(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, c)
        QTest.mouseMove(v, c + c.__class__(20, 0))
        QTest.mouseRelease(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, c + c.__class__(20, 0))
        self.assertEqual(v.crop()[0], 52)
        self.assertGreater(v.grab().toImage().width(), 100)


class CropDialogTests(Base):
    def test_ok_returns_the_square(self):
        d = CropDialog(str(self.photo))
        self.addCleanup(d.deleteLater)
        d.view.sq = [10, 5, 40]
        d.ok_button.click()
        self.assertEqual(d.crop, (10, 5, 40))
        self.assertEqual(d.result(), 1)

    def test_an_unreadable_photo_disables_ok(self):
        junk = self.dir / "junk.png"; junk.write_bytes(b"nope")
        d = CropDialog(str(junk))
        self.addCleanup(d.deleteLater)
        self.assertFalse(d.ok_button.isEnabled())
        self.assertTrue(d.error.text().startswith("Could not read that photo"))
        self.assertIsNone(d.view)

    def test_an_empty_square_is_refused(self):
        d = CropDialog(str(self.photo)); self.addCleanup(d.deleteLater)
        d.view.sq = [0, 0, 0.2]
        d.ok_button.click()
        self.assertIsNone(d.crop)
        self.assertIn("crop square is off", d.error.text())

    def test_cancel(self):
        d = CropDialog(str(self.photo)); self.addCleanup(d.deleteLater)
        d.cancel_button.click()
        self.assertIsNone(d.crop)


class WindowTests(Base):
    def window(self):
        w = MainWindow(self.db, version="test", admin_enabled=False)
        self.addCleanup(w.deleteLater)
        return w

    def test_the_card_is_a_page_without_a_sidebar_row(self):
        w = self.window()
        rows = w.sidebar.count()
        self.assertTrue(w.navigate("card", number="1-9", return_to="palette"))
        self.assertEqual((w.current_key(), w.sidebar.count(), w.sidebar.currentRow()), ("card", rows, -1))
        self.assertEqual(w.stack.currentWidget(), w.pages["card"])
        self.assertEqual((w.pages["card"].number, w.pages["card"].return_to), ("1-9", "palette"))
        self.assertEqual(w.windowTitle(), "Color Card - ColorBench")
        self.assertNotIn("card", w.keys())

    def test_leaving_the_card_by_the_sidebar_or_by_exit(self):
        w = self.window()
        w.navigate("card", number="1-9")
        w.show_page("mixer")
        self.assertEqual(w.current_key(), "mixer")
        w.navigate("card", number="1-9")
        w.pages["card"].exit_button.click()
        self.assertEqual(w.current_key(), "library")
        w.navigate("card", number="1-9", return_to="palette")
        w.pages["card"].exit_button.click()
        self.assertEqual(w.current_key(), "palette")

    def test_the_same_sidebar_page_can_be_chosen_again_after_a_card(self):
        w = self.window()
        w.show_page("library")
        w.navigate("card", number="1-9")
        w.show_page("library")
        self.assertEqual((w.current_key(), w.stack.currentWidget()), ("library", w.pages["library"]))

    def test_library_and_palette_inspectors_open_the_card_only_for_colors_with_a_recipe(self):
        self.sql("UPDATE settings SET prediction_pool = 'library'")
        w = self.window()
        lib = w.show_page("library") and w.pages["library"]
        lib.show_color("1-45")
        self.assertFalse(lib.card_button.isEnabled())
        self.assertIn("physical mix", lib.card_button.toolTip())
        lib.show_color("1-9")
        self.assertTrue(lib.card_button.isEnabled())
        self.assertEqual(lib.card_button.toolTip(), "")
        lib.card_button.click()
        self.assertEqual((w.current_key(), w.pages["card"].number), ("card", "1-9"))
        lib.inspector.clear()
        self.assertFalse(lib.card_button.isEnabled())

    def test_the_palette_inspector_remembers_to_come_back_to_the_palette(self):
        self.sql("INSERT OR IGNORE INTO settings (id) VALUES (1)")
        self.sql("UPDATE colors SET is_basic = 1 WHERE number = '1-9'")
        w = self.window()
        w.show_page("palette")
        pal = w.pages["palette"]
        pal.select_number("1-9")
        self.assertTrue(pal.card_button.isEnabled())
        pal.card_button.click()
        self.assertEqual((w.current_key(), w.pages["card"].return_to), ("card", "palette"))
        w.pages["card"].exit_button.click()
        self.assertEqual(w.current_key(), "palette")


if __name__ == "__main__":
    unittest.main()
