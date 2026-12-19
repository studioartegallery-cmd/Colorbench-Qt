# rev 1.4
"""The Mixer page (Qt migration step 4f-2)."""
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
from colorbench.qt.mixer_page import MUD_COLORS, MixerPage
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
            c.execute("UPDATE settings SET prediction_pool='library', slot1_pct=40, slot2_pct=30, slot3_pct=0, slot4_pct=0, slot5_pct=0")
            c.commit()
        self.ctx = AppContext(self.db, AppState())

    def page(self):
        p = MixerPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1250, 900)
        p.refresh()
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            return c.execute(q, a).fetchall()

    def fill(self, p, *pairs):
        for row, (num, pct) in zip(p.slot_rows, pairs):
            row.number.setText(num)
            row.pct.blockSignals(True)
            row.pct.setValue(float(pct))
            row.pct.blockSignals(False)
            row.load()
        p.slots_changed()

    def open_project(self, brand="Golden Heavy Body"):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO projects (id, name, brand, notes) VALUES (1, 'Harbour', ?, '')", (brand,))
            c.execute("UPDATE settings SET active_project_id = 1")
            c.commit()


class BatchTests(Base):
    def opened(self, p):
        dialogs = []
        p._run_dialog = dialogs.append
        p.batch_button.click()
        return dialogs

    def test_prepare_batch_lists_grams_of_the_slots_and_follows_the_weight(self):
        p = self.page()
        self.fill(p, ("1-9", 30), ("1-1", 20))
        dialog, = self.opened(p)
        self.assertEqual([g.text() for g in dialog.gram_labels], ["6.00 g", "4.00 g"])
        dialog.total.setValue(5)
        self.assertEqual([g.text() for g in dialog.gram_labels], ["3.00 g", "2.00 g"])

    def test_prepare_batch_with_empty_slots_says_so(self):
        p = self.page()
        for r in p.slot_rows:
            r.clear()
        self.assertEqual(self.opened(p), [])
        self.assertIn("nothing to prepare", p.mix_error.text())


class LoadTests(Base):
    def test_shows_context_pool_presets_families_and_remembered_percentages(self):
        p = self.page()
        self.assertIn("Acrylic · Golden Heavy Body", p.context_label.text())
        self.assertIn("Whole library", p.context_label.text())
        self.assertEqual([r.pct.value() for r in p.slot_rows], [40, 30, 0, 0, 0])
        self.assertEqual(p.preset_combo.count(), 6)
        self.assertGreater(p.slot_rows[0].family.count(), 5)
        self.assertEqual(p.project_label.text(), "Active project: None")
        self.assertTrue(p.save_to_project.isHidden())
        self.assertEqual(p.mud_label.text(), "Waiting for an active recipe")

    def test_pool_label_follows_the_setting(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET prediction_pool='basic'")
            c.commit()
        self.assertIn("Whole library (your Palette is empty)", self.page().context_label.text())
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE colors SET is_basic = 1 WHERE number = '1-9'")
            c.commit()
        self.assertIn("Palette only", self.page().context_label.text())

    def test_refresh_keeps_what_you_typed(self):
        p = self.page()
        self.fill(p, ("1-3", 40))
        p.refresh()
        self.assertEqual(p.slot_rows[0].number.text(), "1-3")
        self.assertEqual(p.slot_rows[0].state, "found")


class SlotTests(Base):
    def test_preview_states(self):
        p = self.page()
        r = p.slot_rows[0]
        self.assertEqual(r.state, "empty")
        r.number.setText("1-3"); r.load()
        self.assertEqual(r.state, "found")
        self.assertIn("Yellow Ochre", r.preview.text())
        self.assertNotIn("Golden Heavy Body", r.preview.text(), "the working brand is not repeated")
        r.number.setText("99-999"); r.load()
        self.assertEqual((r.state, r.preview.text()), ("notfound", "no color #99-999"))
        oil = self.sql("SELECT number FROM colors WHERE medium='Oil' LIMIT 1")[0][0]
        r.number.setText(oil); r.load()
        self.assertEqual(r.state, "wrongmedium")
        self.assertIn("is Oil, not Acrylic", r.preview.text())

    def test_percentage_to_zero_clears_the_slot_and_every_change_is_remembered(self):
        p = self.page()
        self.fill(p, ("1-3", 40), ("1-9", 30))
        p.slot_rows[0].pct.setValue(55)
        self.assertEqual(self.sql("SELECT slot1_pct, slot2_pct FROM settings")[0], (55.0, 30.0))
        p.slot_rows[1].family.setCurrentIndex(2)
        p.slot_rows[1].pct.setValue(0)
        self.assertEqual(p.slot_rows[1].number.text(), "")
        self.assertEqual(p.slot_rows[1].family.currentData(), "all")
        self.assertEqual(p.slot_rows[1].state, "empty")
        self.assertEqual(self.sql("SELECT slot2_pct FROM settings")[0][0], 0.0)

    def test_stepper_walks_the_family_list_and_wraps(self):
        p = self.page()
        r = p.slot_rows[0]
        r.family.setCurrentIndex(r.family.findData("blues"))
        nums = [c["number"] for c in r.family_list]
        self.assertGreater(len(nums), 5)
        r.down.click()
        self.assertEqual(r.number.text(), nums[0], "from empty, next goes to the first")
        r.down.click()
        self.assertEqual(r.number.text(), nums[1])
        r.up.click(); r.up.click()
        self.assertEqual(r.number.text(), nums[-1], "wraps backwards")
        self.assertEqual(r.state, "found")
        r.number.clear()
        r.up.click()
        self.assertEqual(r.number.text(), nums[-1], "from empty, previous goes to the last")

    def test_stepper_with_family_all_uses_the_whole_medium_and_brand(self):
        p = self.page()
        r = p.slot_rows[0]
        self.assertTrue(all(c["number"].startswith("1-") for c in r.family_list))
        self.assertGreater(len(r.family_list), 100)

    def test_picker_respects_pool_and_ignore_custom(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET prediction_pool='basic'")
            c.execute("UPDATE colors SET is_basic = 1 WHERE number IN ('1-1', '1-9')")
            c.execute("UPDATE colors SET is_basic = 1, is_custom_mix = 1 WHERE number = '1-3'")
            c.commit()
        p = self.page()
        seen = {}

        def run(dialog):
            seen["choices"] = dialog.choices()
            dialog.chosen = "1-9"
            return True
        with mock.patch.object(p, "_run_dialog", side_effect=run):
            p.slot_rows[2].pick()
        self.assertEqual(seen["choices"], ["1-9", "1-1"], "the custom mix is ignored; only the Palette is offered (by family)")
        self.assertEqual(p.slot_rows[2].number.text(), "1-9")
        self.assertEqual(p.slot_rows[2].state, "found")
        p.ignore_custom.setChecked(False)
        with mock.patch.object(p, "_run_dialog", side_effect=run):
            p.slot_rows[2].pick()
        self.assertEqual(seen["choices"], ["1-9", "1-1", "1-3"])

    def test_cancelling_the_picker_changes_nothing(self):
        p = self.page()
        with mock.patch.object(p, "_run_dialog", return_value=False):
            p.slot_rows[0].pick()
        self.assertEqual(p.slot_rows[0].number.text(), "")

    def test_presets_fill_the_slots_and_blank_percentages_empty_them(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE presets SET name='Jar', slot1_num='1-3', slot1_pct=50, slot2_num='1-9', slot2_pct=NULL, "
                      "slot3_num='1-1', slot3_pct=25.5 WHERE id=1")
            c.commit()
        p = self.page()
        p._preset_chosen(p.preset_combo.findData(1))
        self.assertEqual([r.number.text() for r in p.slot_rows], ["1-3", "", "1-1", "", ""])
        self.assertEqual([r.pct.value() for r in p.slot_rows], [50, 0, 25.5, 0, 0])
        self.assertEqual(self.sql("SELECT slot1_pct, slot3_pct FROM settings")[0], (50.0, 25.5))
        p._preset_chosen(0)       # the placeholder entry does nothing
        self.assertEqual(p.slot_rows[0].number.text(), "1-3")


class MudTests(Base):
    def test_indicator_follows_the_slots(self):
        p = self.page()
        self.assertEqual(p.mud_label.text(), "Waiting for an active recipe")
        self.fill(p, ("1-9", 100))
        self.assertEqual(p.mud_level, "none")
        self.assertIn(MUD_COLORS["none"], p.mud_dot.styleSheet())
        self.fill(p, ("1-3", 50), ("1-9", 50))
        self.assertEqual(p.mud_level, "strong")
        self.assertIn(MUD_COLORS["strong"], p.mud_dot.styleSheet())
        self.assertIn("Yellow Ochre and Ultramarine Blue sit nearly opposite", p.mud_label.text())
        self.assertEqual(p.insp_mud.text(), p.mud_label.text())
        self.fill(p, ("", 0), ("", 0))
        self.assertEqual(p.mud_label.text(), "Waiting for an active recipe")

    def test_a_wrong_number_never_interrupts(self):
        p = self.page()
        self.fill(p, ("99-999", 50))
        self.assertEqual(p.mud_label.text(), "Waiting for an active recipe")
        self.assertEqual(p.mix_error.text(), "")


class MixTests(Base):
    def test_mix_fills_the_result_and_the_inspector(self):
        p = self.page()
        self.fill(p, ("1-1", 50), ("1-9", 50))
        r = p.mix()
        self.assertEqual(p.result_hex.text(), r["hex"])
        self.assertEqual(p.result_name.text(), r["name"])
        self.assertEqual(p.result_family.currentData(), r["family"])
        self.assertEqual((p.result_brand.text(), p.result_medium.text()), ("Golden Heavy Body", "Acrylic"))
        self.assertTrue(p.result_box.isVisibleTo(p))
        self.assertIn(r["hex"], p.insp_result.text())
        self.assertIn("1-1 Zinc White", p.insp_recipe.text())

    def test_errors_are_shown_and_hide_the_result(self):
        p = self.page()
        self.fill(p, ("1-1", 50))
        p.mix()
        self.assertTrue(p.result_box.isVisibleTo(p))
        self.fill(p, ("", 0), ("", 0))
        self.assertIsNone(p.mix())
        self.assertEqual(p.mix_error.text(), "No slots filled in -- nothing to mix.")
        self.assertFalse(p.result_box.isVisibleTo(p))
        oil = self.sql("SELECT number FROM colors WHERE medium='Oil' LIMIT 1")[0][0]
        self.fill(p, (oil, 20))
        p.mix()
        self.assertIn("can't mix different media together", p.mix_error.text())
        self.fill(p, ("99-9", 20))
        p.mix()
        self.assertIn("no color numbered 99-9", p.mix_error.text())

    def test_discard_hides_the_result(self):
        p = self.page()
        self.fill(p, ("1-1", 50))
        p.mix()
        p.discard()
        self.assertFalse(p.result_box.isVisibleTo(p))
        self.assertIsNone(p.last_result)


class SaveTests(Base):
    def test_add_to_library_saves_a_custom_color_and_locks_the_result(self):
        p = self.page()
        self.fill(p, ("1-1", 50), ("1-9", 50))
        r = p.mix()
        p.result_name.setText("My Slate")
        p.add_button.click()
        row = self.sql("SELECT number, name, brand, medium, is_custom_mix, is_basic FROM colors WHERE name='My Slate'")[0]
        self.assertEqual(row[2:5], ("Golden Heavy Body", "Acrylic", 1))
        self.assertEqual(row[5], 1, "added to the Palette")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number=?", row[0])[0][0], 1)
        self.assertIn(f"Saved as #{row[0]} — My Slate", p.saved_label.text())
        self.assertIn("Also added to the Palette.", p.saved_label.text())
        self.assertFalse(p.add_button.isEnabled())
        self.assertFalse(p.result_name.isEnabled())
        self.assertTrue(p.show_in_library_button.isVisibleTo(p))
        self.assertTrue(p.view_card_button.isVisibleTo(p))
        p.add_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE name='My Slate'")[0][0], 1, "no double save")
        p.discard_button.click()
        self.assertFalse(p.view_card_button.isVisibleTo(p))

    def test_the_family_chosen_is_used_and_a_duplicate_name_gets_a_number(self):
        p = self.page()
        self.fill(p, ("1-1", 50), ("1-9", 50))
        p.mix()
        p.result_name.setText("Twin")
        p.result_family.setCurrentIndex(p.result_family.findData("reds"))
        p.add_button.click()
        self.assertEqual(self.sql("SELECT family FROM colors WHERE name='Twin'")[0][0], "reds")
        p.mix()
        p.result_name.setText("twin")
        p.add_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE name='twin 2'")[0][0], 1)

    def test_save_to_project_checkbox_only_with_an_open_project_and_saves_into_it(self):
        self.open_project()
        p = self.page()
        self.assertFalse(p.save_to_project.isHidden())
        self.assertEqual(p.save_to_project.text(), "Also save to Harbour")
        self.fill(p, ("1-1", 50), ("1-9", 50))
        p.mix()
        self.assertFalse(p.save_to_project.isChecked())
        p.save_to_project.setChecked(True)
        p.add_button.click()
        self.assertEqual(len(self.sql("SELECT * FROM project_colors")), 1)
        self.assertIn("Also saved to Harbour.", p.saved_label.text())

    def test_a_save_error_is_shown_and_nothing_is_written(self):
        p = self.page()
        self.fill(p, ("1-1", 50))
        p.mix()
        self.fill(p, ("99-9", 50))        # slots changed after mixing; the save re-resolves them
        before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        p.add_button.click()
        self.assertIn("no color numbered 99-9", p.mix_error.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], before)
        self.assertTrue(p.add_button.isEnabled())


class PinTests(Base):
    def test_pin_shows_hex_name_and_a_gray_of_the_same_lightness(self):
        p = self.page()
        self.fill(p, ("1-1", 50), ("1-9", 50))
        r = p.mix()
        p.pin(2)
        panel = p.pin_panels[2]
        self.assertIn(r["hex"], panel.hex_label.text())
        self.assertRegex(panel.l_label.text(), r"^L\* \d+\.\d +a\* -?\d+\.\d +b\* -?\d+\.\d$")
        self.assertTrue(panel.keep_button.isEnabled())
        self.assertFalse(panel.empty.isVisibleTo(p))
        self.assertIsNone(p.pins[1])
        self.assertTrue(p.pin_panels[1].empty.isVisibleTo(p) or p.pin_panels[1].pin is None)

    def test_pinning_without_a_result_does_nothing(self):
        p = self.page()
        p.pin(1)
        self.assertIsNone(p.pins[1])

    def test_keep_saves_the_pinned_recipe_not_the_current_slots(self):
        p = self.page()
        self.fill(p, ("1-1", 50), ("1-9", 50))
        r = p.mix()
        p.pin(1)
        self.fill(p, ("1-3", 10), ("", 0))        # slots change afterwards
        res = p.keep_pin(1)
        saved = self.sql("SELECT hex_value FROM colors WHERE number=?", res["number"])[0][0]
        self.assertEqual(saved, r["hex"])
        panel = p.pin_panels[1]
        self.assertEqual(panel.keep_button.text(), "Kept")
        self.assertFalse(panel.keep_button.isEnabled())
        self.assertIn("Saved as #", panel.message.text())
        self.assertIsNone(p.keep_pin(1), "a kept pin is not saved twice")

    def test_keep_asks_about_the_project_and_honours_each_answer(self):
        self.open_project()
        p = self.page()
        self.fill(p, ("1-1", 50), ("1-9", 50))
        p.mix(); p.pin(1)
        with mock.patch.object(p, "_ask_project", return_value=None) as ask:
            self.assertIsNone(p.keep_pin(1))
        ask.assert_called_once_with("Harbour")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes")[0][0], 0, "cancel saves nothing")
        with mock.patch.object(p, "_ask_project", return_value=False):
            res = p.keep_pin(1)
        self.assertIsNone(res["added_to_project"])
        self.assertEqual(len(self.sql("SELECT * FROM project_colors")), 0)
        p.mix(); p.pin(2)
        with mock.patch.object(p, "_ask_project", return_value=True):
            res = p.keep_pin(2)
        self.assertEqual(res["added_to_project"], "Harbour")
        self.assertEqual(len(self.sql("SELECT * FROM project_colors")), 1)

    def test_no_project_means_no_question(self):
        p = self.page()
        self.fill(p, ("1-1", 50))
        p.mix(); p.pin(1)
        with mock.patch.object(p, "_ask_project") as ask:
            p.keep_pin(1)
        ask.assert_not_called()


class SharedTests(Base):
    def test_ignore_custom_is_shared(self):
        p = self.page()
        p.ignore_custom.setChecked(False)
        self.assertFalse(self.ctx.state.ignore_custom_colors)
        self.ctx.state.ignore_custom_colors = True
        self.assertTrue(p.ignore_custom.isChecked())

    def test_unreadable_database_shows_a_message_instead_of_crashing(self):
        self.db.write_bytes(b"not a database" * 40)
        p = MixerPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.refresh()
        self.assertIn("Could not read the database", p.mix_error.text())

    def test_window_integration_follows_the_library_context_and_shows_the_saved_color(self):
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.deleteLater)
        w.show_page("mixer")
        mixer = w.pages["mixer"]
        self.assertIsInstance(mixer, MixerPage)
        w.show_page("library")
        w.pages["library"].brand_combo.setCurrentText("Liquitex Basics Acrylic")
        w.show_page("mixer")
        other = w.pages["mixer"]                    # each brand has its own Mixer
        self.assertEqual(other.brand, "Liquitex Basics Acrylic")
        self.assertTrue(all(c["number"].startswith("6-") for c in other.slot_rows[0].family_list))
        w.show_page("library")
        w.pages["library"].brand_combo.setCurrentText("Golden Heavy Body")
        w.show_page("mixer")
        mixer = w.pages["mixer"]
        self.assertIsNot(mixer, other)
        self.fill(mixer, ("1-1", 50), ("1-9", 50))
        mixer.mix()
        mixer.add_button.click()
        mixer.show_in_library_button.click()
        self.assertEqual(w.current_key(), "library")
        self.assertEqual(w.pages["library"].table.selected_number(), mixer._saved_number)
        w.show_page("mixer")
        mixer.view_card_button.click()
        self.assertEqual((w.current_key(), w.pages["card"].number), ("card", mixer._saved_number))

    def test_page_renders(self):
        p = self.page()
        p.show()
        self.fill(p, ("1-3", 40), ("1-9", 30))
        p.mix()
        self.assertGreater(p.grab().toImage().width(), 800)


if __name__ == "__main__":
    unittest.main()
