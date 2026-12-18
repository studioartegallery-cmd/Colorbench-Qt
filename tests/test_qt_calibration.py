# rev 1.1
"""Calibration in the Edit / New Color dialog (Qt migration step 4o)."""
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
from PySide6.QtCore import QSettings

from colorbench.qt import main as qt_main
from colorbench.qt.color_dialog import ColorDialog, PhysicalMixDialog
from colorbench.qt.state import AppContext, AppState
from fixture_db import fixture_db_path

BRAND = "Golden Heavy Body"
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
        self.photo = self.dir / "swatch.png"
        Image.fromarray(np.full((10, 10, 3), (200, 60, 40), dtype="uint8")).save(self.photo)
        self.csv = self.dir / "reading.csv"
        self.csv.write_text("D65_10_L,D65_10_a,D65_10_b,D65_10_hex\n50.5,12.25,-3.5,a1b2c3\n")
        self.pair = self.dir / "pair.csv"
        self.pair.write_text("std_D65_10_L,std_D65_10_a,std_D65_10_b,std_D65_10_hex,smp_D65_10_L,smp_D65_10_a,smp_D65_10_b,smp_D65_10_hex\n"
                             "50,1,2,aabbcc,51,3,4,112233\n")
        self.answer = True
        self.asked = []

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def dialog(self, number=None, brand=BRAND, medium="Acrylic"):
        d = ColorDialog(self.ctx, number, default_brand=brand, default_medium=medium)
        self.addCleanup(d.deleteLater)

        def confirm(title, text):
            self.asked.append((title, text))
            return self.answer
        d._confirm = confirm
        d.mix_runs = []
        d._run_dialog = lambda dlg: self.run_mix(d, dlg)
        return d

    def run_mix(self, d, dlg):
        """Stand-in for exec(): the physical-mix dialog is filled by self.mix (None cancels)."""
        d.mix_runs.append(dlg)
        mix = getattr(self, "mix", None)
        if mix is None:
            return False
        for i, (num, pct) in enumerate(mix):
            dlg.set_color(i, num)
            dlg.pcts[i].setText(pct)
        return True

    def row(self, number):
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory = sqlite3.Row
            return dict(c.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone())


class EditTests(Base):
    def test_the_section_shows_the_electronic_and_measured_values(self):
        d = self.dialog("1-9")
        self.assertEqual(d.cal_status.text(), "Not verified")
        self.assertFalse(d.cal_delete_button.isEnabled())
        self.sql("UPDATE colors SET electronic_hex = '#112233', measured_hex = '#445566', verified_at = '2026-01-02T10:00:00' WHERE number = '1-9'")
        d2 = self.dialog("1-9")
        self.assertEqual((d2.cal_hex["electronic_hex"].text(), d2.cal_hex["measured_hex"].text()), ("#112233", "#445566"))
        self.assertTrue(d2.cal_status.text().startswith("Verified"))
        self.assertTrue(d2.cal_delete_button.isEnabled())

    def test_a_photo_is_recorded_shown_and_put_in_the_fields(self):
        d = self.dialog("1-9")
        d._choose_photo = lambda: str(self.photo)
        d.cal_upload_button.click()
        self.assertEqual(d.cal["measured_hex"], "#C83C28")
        self.assertEqual(d.cal_hex["measured_hex"].text(), "#C83C28")
        self.assertEqual(d.cal_hex["electronic_hex"].text(), self.row("1-9")["electronic_hex"])
        self.assertTrue(d.cal_status.text().startswith("Verified"))
        self.assertEqual(d.fields["hex_value"].text(), "#C83C28")
        self.assertEqual([e.text() for e in d.lab][0][:2], "46")      # the L of the measured hex
        self.assertNotEqual(d.fields["munsell"].text(), "")
        self.assertTrue(d.dirty and d.save_button.isEnabled())
        self.assertEqual(self.row("1-9")["measured_hex"], "#C83C28", "recorded straight away")
        self.assertNotEqual(self.row("1-9")["hex_value"], "#C83C28", "but the color itself changes only on Save")
        self.assertTrue((self.dir / "calibration" / "1-9.png").exists())
        self.assertEqual(d.mix_runs, [], "no physical-mix question for an existing color")
        d.save()
        self.assertEqual(self.row("1-9")["hex_value"], "#C83C28")

    def test_cancelling_the_file_chooser_does_nothing(self):
        d = self.dialog("1-9")
        d._choose_photo = lambda: ""
        d.cal_upload_button.click()
        d._choose_csv = lambda: ""
        d.cal_csv_button.click()
        self.assertIsNone(self.row("1-9")["measured_hex"])
        self.assertFalse(d.dirty)

    def test_a_bad_photo_is_reported(self):
        junk = self.dir / "junk.png"
        junk.write_bytes(b"nope")
        d = self.dialog("1-9")
        d._choose_photo = lambda: str(junk)
        d.cal_upload_button.click()
        self.assertTrue(d.cal_feedback.text().startswith("could not read that photo"), d.cal_feedback.text())
        self.assertIsNone(self.row("1-9")["measured_hex"])
        self.assertFalse(d.dirty)

    def test_a_plain_csv_reading_uses_the_files_own_lab(self):
        d = self.dialog("1-9")
        d._choose_csv = lambda: str(self.csv)
        d.cal_csv_button.click()
        self.assertTrue(d.cal_choice.isHidden())
        self.assertEqual(d.cal["measured_hex"], "#A1B2C3")
        self.assertEqual([e.text() for e in d.lab], ["50.5", "12.25", "-3.5"])
        r = self.row("1-9")
        self.assertEqual((r["measured_lab_l"], r["measured_lab_a"], r["measured_lab_b"]), (50.5, 12.25, -3.5))
        self.assertEqual(d.fields["hex_value"].text(), "#A1B2C3")

    def test_a_pair_asks_which_reading_to_use(self):
        d = self.dialog("1-9")
        d._choose_csv = lambda: str(self.pair)
        d.cal_csv_button.click()
        self.assertFalse(d.cal_choice.isHidden())
        self.assertIn("#AABBCC", d.cal_std_button.text())
        self.assertIn("#112233", d.cal_smp_button.text())
        self.assertIsNone(self.row("1-9")["measured_hex"], "nothing recorded until one is chosen")
        d.cal_smp_button.click()
        self.assertTrue(d.cal_choice.isHidden())
        self.assertEqual(self.row("1-9")["measured_hex"], "#112233")
        d._choose_csv = lambda: str(self.pair)
        d.cal_csv_button.click()
        d.cal_std_button.click()
        self.assertEqual(self.row("1-9")["measured_hex"], "#AABBCC")
        self.assertEqual(self.row("1-9")["measured_lab_l"], 50.0)

    def test_csv_problems(self):
        d = self.dialog("1-9")
        for text, expect in (("", "no data row"), ("a,b\n1,2\n", "Couldn't find D65 10"),
                             ("D65_10_hex,D65_10_L\nnothex,1\n", "hex value didn't look valid")):
            f = self.dir / "x.csv"
            f.write_text(text)
            d._choose_csv = lambda f=f: str(f)
            d.cal_csv_button.click()
            self.assertIn(expect, d.cal_feedback.text())
        d._choose_csv = lambda: str(self.dir / "missing.csv")
        d.cal_csv_button.click()
        self.assertEqual(d.cal_feedback.text(), "Could not read that file.")
        self.assertIsNone(self.row("1-9")["measured_hex"])

    def test_delete_asks_and_restores_the_electronic_value(self):
        original = self.row("1-9")
        d = self.dialog("1-9")
        d._choose_photo = lambda: str(self.photo)
        d.cal_upload_button.click()
        d.save()
        d = self.dialog("1-9")
        self.answer = False
        d.cal_delete_button.click()
        self.assertEqual(self.asked[-1][0], "Delete calibration")
        self.assertEqual(self.row("1-9")["measured_hex"], "#C83C28")
        self.answer = True
        d.cal_delete_button.click()
        r = self.row("1-9")
        self.assertIsNone(r["measured_hex"])
        self.assertEqual((r["hex_value"], r["munsell"]), (original["hex_value"], original["munsell"]))
        self.assertEqual((d.cal_hex["measured_hex"].text(), d.cal_status.text()), ("—", "Not verified"))
        self.assertEqual(d.fields["hex_value"].text(), original["hex_value"])
        self.assertFalse(d.cal_delete_button.isEnabled())
        self.assertFalse((self.dir / "calibration" / "1-9.png").exists())

    def test_the_reading_does_not_change_the_colors_name_or_other_fields_on_save(self):
        d = self.dialog("1-9")
        name = d.fields["name"].text()
        d._choose_csv = lambda: str(self.csv)
        d.cal_csv_button.click()
        d.save()
        r = self.row("1-9")
        self.assertEqual((r["name"], r["hex_value"]), (name, "#A1B2C3"))


class NewColorTests(Base):
    def new(self, name="Fresh Blue"):
        d = self.dialog()
        d.fields["name"].setText(name)
        d.fields["name"].textEdited.emit(name)
        d.apply_suggestions()
        return d

    def count(self):
        return self.sql("SELECT COUNT(*) FROM colors")[0][0]

    def test_a_name_is_needed_before_a_reading_can_be_recorded(self):
        d = self.dialog()
        d._choose_photo = lambda: str(self.photo)
        before = self.count()
        self.assertFalse(d.cal_upload_button.isEnabled())
        self.assertFalse(d.cal_csv_button.isEnabled())
        d.upload_photo()
        self.assertIn("Give the color a name first", d.cal_feedback.text())
        self.assertEqual(self.count(), before)
        self.assertFalse(d.provisional)

    def test_the_name_box_calls_for_attention_until_a_letter_is_typed(self):
        d = self.dialog()
        name = d.fields["name"]
        self.assertEqual(name.placeholderText(), "Name is required before the color can be created.")
        self.assertTrue(name.calling_attention())
        name.setText("F")
        self.assertFalse(name.calling_attention())
        self.assertTrue(d.cal_upload_button.isEnabled() and d.cal_csv_button.isEnabled())
        name.setText("")
        self.assertFalse(d.cal_upload_button.isEnabled())

    def test_editing_an_existing_color_does_not_call_for_a_name(self):
        d = self.dialog("1-9")
        self.assertFalse(d.fields["name"].calling_attention())
        self.assertEqual(d.fields["name"].placeholderText(), "")
        self.assertTrue(d.cal_upload_button.isEnabled())

    def test_the_first_reading_creates_the_color_provisionally(self):
        d = self.new()
        d._choose_photo = lambda: str(self.photo)
        before = self.count()
        d.cal_upload_button.click()
        self.assertTrue(d.provisional)
        self.assertEqual(self.count(), before + 1)
        n = d.number
        self.assertEqual(self.sql("SELECT name, brand, is_custom_mix FROM colors WHERE number = ?", n), [("Fresh Blue", BRAND, 1)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log WHERE event_type = 'color_added'")[0][0], 0, "nothing is logged yet")
        self.assertEqual(self.row(n)["measured_hex"], "#C83C28")

    def test_a_second_reading_reuses_the_same_color(self):
        d = self.new()
        d._choose_photo = lambda: str(self.photo)
        d.cal_upload_button.click()
        before = self.count()
        d._choose_csv = lambda: str(self.csv)
        d.cal_csv_button.click()
        self.assertEqual(self.count(), before)

    def test_save_keeps_the_provisional_color_and_logs_it_once(self):
        d = self.new()
        d._choose_photo = lambda: str(self.photo)
        d.cal_upload_button.click()
        n = d.number
        before = self.count()
        self.assertTrue(d.save())
        self.assertEqual((d.saved_number, self.count()), (n, before))
        self.assertEqual(self.row(n)["hex_value"], "#C83C28")
        self.assertEqual(self.sql("SELECT label FROM activity_log WHERE event_type = 'color_added'"), [(f"Fresh Blue ({BRAND})",)])

    def test_cancel_removes_the_provisional_color_and_its_files_without_a_trace(self):
        d = self.new()
        d._choose_photo = lambda: str(self.photo)
        before = self.count()
        d.cal_upload_button.click()
        n = d.number
        self.mix = [("1-9", "60"), ("1-45", "40")]
        d.offer_physical_mix()                       # also leaves a recipe and promoted photos behind
        self.assertTrue((self.dir / "photos" / f"{n}.png").exists())
        d.dirty = False
        d.reject()
        self.assertEqual(self.count(), before - 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE number = ?", n)[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number = ?", n)[0][0], 0)
        self.assertEqual(list((self.dir / "calibration").glob(f"{n}.*")), [])
        self.assertEqual(list((self.dir / "photos").glob(f"{n}*")), [])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log WHERE event_type IN ('color_added', 'color_deleted')")[0][0], 0)

    def test_cancelling_a_new_color_with_no_reading_touches_nothing(self):
        d = self.new()
        before = self.count()
        d.dirty = False
        d.reject()
        self.assertEqual(self.count(), before)

    def test_a_new_colors_reading_offers_the_physical_mix_and_records_it(self):
        d = self.new()
        d._choose_csv = lambda: str(self.csv)
        self.mix = [("1-9", "60"), ("1-45", "40")]
        d.cal_csv_button.click()
        self.assertEqual(len(d.mix_runs), 1)
        n = d.number
        rec = self.sql("SELECT photo_only, physical_mix, measured_hex, photo_filename FROM recipes WHERE color_number = ?", n)
        self.assertEqual(rec, [(1, 1, "#A1B2C3", None)])

    def test_skipping_the_mix_or_choosing_none_records_nothing(self):
        d = self.new()
        d._choose_csv = lambda: str(self.csv)
        self.mix = None
        d.cal_csv_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number = ?", d.number)[0][0], 0)
        self.mix = []
        d.offer_physical_mix()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number = ?", d.number)[0][0], 0)

    def test_a_refused_mix_keeps_the_dialog_open_for_another_try(self):
        d = self.new()
        d._choose_csv = lambda: str(self.csv)
        self.mix = None
        d.cal_csv_button.click()
        attempts = []

        def run(dlg):
            attempts.append(dlg.error.text())
            if len(attempts) == 1:
                dlg.set_color(0, "1-9"); dlg.pcts[0].setText("x")
                return True
            if len(attempts) == 2:
                dlg.set_color(0, "1-9"); dlg.pcts[0].setText("100")
                return True
            return False
        d._run_dialog = run
        d.offer_physical_mix()
        self.assertEqual(len(attempts), 2)
        self.assertNotEqual(attempts[1], "", "the refusal is shown before the second try")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number = ?", d.number)[0][0], 1)

    def test_an_edit_does_not_ask_for_a_mix(self):
        d = self.dialog("1-9")
        d._choose_csv = lambda: str(self.csv)
        self.mix = [("1-9", "100")]
        d.cal_csv_button.click()
        self.assertEqual(d.mix_runs, [])


class PhysicalMixDialogTests(Base):
    def test_slots_lists_only_chosen_colors_with_their_percentages(self):
        dlg = PhysicalMixDialog(lambda text="": [])
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.slots(), [])
        dlg.set_color(0, "1-9"); dlg.pcts[0].setText(" 60 ")
        dlg.set_color(3, "1-45")
        self.assertEqual(dlg.slots(), [("1-9", "60"), ("1-45", "")])
        self.assertEqual(dlg.buttons[0].text(), "#1-9")

    def test_pick_uses_the_picker_seam(self):
        dlg = PhysicalMixDialog(lambda text="": [])
        self.addCleanup(dlg.deleteLater)

        class Fake:
            chosen = "1-12"
        dlg._run_dialog = lambda d: True
        with mock.patch("colorbench.qt.color_dialog.ColorPickerDialog", lambda *a, **k: Fake()):
            dlg.pick(1)
        self.assertEqual(dlg.numbers[1], "1-12")


if __name__ == "__main__":
    unittest.main()
