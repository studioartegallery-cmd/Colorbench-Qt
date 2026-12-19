# rev 1.5
"""The Prediction page (Qt migration step 4g-2)."""
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QCoreApplication, QSettings

from colorbench.qt import main as qt_main
from colorbench.qt import prediction_page
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.prediction_page import AcceptDialog, CompareDialog, PredictionPage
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
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE settings SET prediction_pool='basic'")
            c.executemany("UPDATE colors SET is_basic = 1 WHERE number = ?", [(n,) for n in BASIC])
            c.commit()
        self.nav = []
        self.ctx = AppContext(self.db, AppState(), lambda key, **kw: self.nav.append((key, kw)))

    def page(self):
        p = PredictionPage(self.ctx)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.shutdown)
        p.resize(1100, 900)
        p.refresh()
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def run_search(self, p, hex_value="#A3512F"):
        p.hex_input.setText(hex_value)
        p.suggest()
        p.wait_for_search()
        for _ in range(5):
            QCoreApplication.processEvents()


class SuggestTests(Base):
    def test_suggest_shows_a_recipe_and_the_tier(self):
        p = self.page()
        self.run_search(p)
        self.assertFalse(p.result_box.isHidden())
        self.assertEqual(p.error.text(), "")
        self.assertEqual(len(p.rows), len(p.ingredients))
        self.assertEqual(p.target_label.text(), "#A3512F")
        self.assertIn("match — ΔE", p.badge.text())
        self.assertTrue(p.accept_button.isEnabled())
        self.assertTrue(p.suggest_button.isEnabled(), "the search finished and the page is usable again")
        self.assertTrue(p.progress_row.isHidden())

    def test_the_context_line_names_medium_brand_and_pool(self):
        p = self.page()
        self.assertIn("Acrylic", p.context_label.text())
        self.assertIn("Palette only", p.context_label.text())
        self.sql("UPDATE settings SET prediction_pool='library'")
        p.refresh()
        self.assertIn("Whole library", p.context_label.text())

    def test_a_bad_hex_is_refused_without_a_search(self):
        p = self.page()
        with mock.patch.object(prediction_page, "SearchWorker") as worker:
            p.hex_input.setText("blue")
            p.suggest()
        worker.assert_not_called()
        self.assertIn("Type a 6-digit hex color", p.error.text())
        self.assertTrue(p.result_box.isHidden())

    def test_a_core_refusal_is_shown_and_the_page_recovers(self):
        p = self.page()
        self.sql("UPDATE colors SET in_brand_library = 0")
        self.run_search(p)
        self.assertIn("nothing in the library to search", p.error.text())
        self.assertTrue(p.suggest_button.isEnabled())
        self.assertTrue(p.result_box.isHidden())

    def test_palette_only_follows_the_setting(self):
        p = self.page()
        self.run_search(p, "#7A8F3C")
        self.assertTrue({i["number"] for i in p.ingredients} <= set(BASIC))
        self.sql("UPDATE settings SET prediction_pool='library'")
        p.refresh()
        self.run_search(p, "#7A8F3C")
        self.assertTrue(any(i["number"] not in BASIC for i in p.ingredients))

    def test_the_flag_is_shared_with_the_rest_of_the_app(self):
        p = self.page()
        p.ignore_custom.setChecked(False)
        self.assertFalse(self.ctx.state.ignore_custom_colors)
        self.ctx.state.ignore_custom_colors = True
        self.assertTrue(p.ignore_custom.isChecked())

    def test_the_search_uses_ignore_custom(self):
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number = '1-12'")
        target = self.sql("SELECT hex_value FROM colors WHERE number='1-12'")[0][0]
        p = self.page()
        p.ignore_custom.setChecked(False)
        self.run_search(p, target)
        self.assertIn("1-12", [i["number"] for i in p.ingredients])
        p.ignore_custom.setChecked(True)
        self.run_search(p, target)
        self.assertNotIn("1-12", [i["number"] for i in p.ingredients])

    def test_the_active_project_is_shown(self):
        p = self.page()
        self.assertIn("None", p.project_label.text())

    def test_a_color_handed_over_fills_the_target(self):
        p = self.page()
        p.set_target("a3512f")
        self.assertEqual(p.hex_input.text(), "#A3512F")
        self.assertEqual(p.target(), "#A3512F")


class CancelTests(Base):
    def test_cancel_stops_the_search_and_says_so(self):
        p = self.page()
        gate = threading.Event()
        real = prediction_page.prediction.suggest

        def slow(conn, **kw):
            kw["progress"](0, 10)
            gate.wait(10)
            return real(conn, **kw)

        with mock.patch.object(prediction_page.prediction, "suggest", slow):
            p.hex_input.setText("#A3512F")
            p.suggest()
            self.assertFalse(p.progress_row.isHidden())
            self.assertFalse(p.suggest_button.isEnabled())
            p.cancel_search()
            self.assertFalse(p.cancel_button.isEnabled())
            gate.set()
            p.wait_for_search()
            for _ in range(5):
                QCoreApplication.processEvents()
        self.assertEqual(p.error.text(), "Search cancelled.")
        self.assertTrue(p.result_box.isHidden())
        self.assertTrue(p.suggest_button.isEnabled())
        self.assertTrue(p.progress_row.isHidden())

    def test_a_second_suggest_while_running_is_ignored(self):
        p = self.page()
        gate = threading.Event()
        real = prediction_page.prediction.suggest
        calls = []

        def slow(conn, **kw):
            calls.append(1)
            gate.wait(10)
            return real(conn, **kw)

        with mock.patch.object(prediction_page.prediction, "suggest", slow):
            p.hex_input.setText("#A3512F")
            p.suggest()
            p.suggest()
            gate.set()
            p.wait_for_search()
            for _ in range(5):
                QCoreApplication.processEvents()
        self.assertEqual(len(calls), 1)

    def test_a_crashing_search_reports_instead_of_hanging(self):
        p = self.page()
        with mock.patch.object(prediction_page.prediction, "suggest", side_effect=RuntimeError("boom")):
            self.run_search(p)
        self.assertIn("The search failed: boom", p.error.text())
        self.assertTrue(p.suggest_button.isEnabled())

    def test_closing_the_window_stops_a_running_search(self):
        window = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(window.deleteLater)
        window.show_page("prediction")
        p = window.pages["prediction"]
        started = threading.Event()
        real = prediction_page.prediction.suggest

        def slow(conn, **kw):
            started.set()
            while not kw["cancelled"]():
                threading.Event().wait(0.01)
            return real(conn, **kw)

        with mock.patch.object(prediction_page.prediction, "suggest", slow):
            p.hex_input.setText("#A3512F")
            p.suggest()
            started.wait(5)
            window.close()
            worker = p.worker
            self.assertTrue(worker is None or not worker.isRunning(), "the thread was stopped before the window went away")


class EditTests(Base):
    def searched(self):
        p = self.page()
        self.run_search(p)
        return p

    def test_edit_mode_shows_keep_and_dont_use_and_done_clears_them(self):
        p = self.searched()
        self.assertTrue(p.edit_toolbar.isHidden())
        p.toggle_edit()
        self.assertFalse(p.edit_toolbar.isHidden())
        self.assertEqual(p.edit_button.text(), "Done editing")
        first = p.ingredients[0]["number"]
        p.rows[0].keep.setChecked(True)
        self.assertEqual(p.locked, {first})
        p.toggle_edit()
        self.assertEqual((p.locked, p.blocked), ({first}, set()))
        self.assertTrue(p.edit_toolbar.isHidden())
        self.assertFalse(p.choices_label.isHidden())
        self.assertIn(f"keep #{first}", p.choices_label.text())

    def test_suggest_after_done_editing_still_obeys_keep_and_dont_use(self):
        p = self.searched()
        p.toggle_edit()
        ruled_out, kept = p.ingredients[0]["number"], p.ingredients[1]["number"]
        p.rows[0].exclude.setChecked(True)
        p.rows[1].keep.setChecked(True)
        p.toggle_edit()
        self.run_search(p)
        numbers = [i["number"] for i in p.ingredients]
        self.assertNotIn(ruled_out, numbers)
        self.assertIn(kept, numbers)
        self.run_search(p)                      # and at the one after that
        self.assertNotIn(ruled_out, [i["number"] for i in p.ingredients])

    def test_ticking_ignore_custom_lets_go_of_a_kept_custom_color(self):
        self.ctx.state.ignore_custom_colors = False
        p = self.searched()
        p.toggle_edit()
        catalog_kept, own = p.ingredients[0]["number"], p.ingredients[1]["number"]
        p.ingredients[1]["extracted"] = True
        p.locked = {catalog_kept, own}
        p.ignore_custom.setChecked(True)
        self.assertEqual(p.locked, {catalog_kept})
        row = next(r for r in p.rows if r.number == own)
        self.assertFalse(row.keep.isChecked() or row.keep.isEnabled())

    def test_reset_or_a_new_target_forgets_the_choices(self):
        p = self.searched()
        for forget in (p.reset_edits, lambda: p.set_target("#336699")):
            p.locked, p.blocked = {p.ingredients[0]["number"]}, {p.ingredients[1]["number"]}
            forget()
            self.assertEqual((p.locked, p.blocked), (set(), set()))
            self.assertTrue(p.choices_label.isHidden())

    def test_a_failed_search_leaves_edit_recipe_reachable_when_choices_are_set(self):
        p = self.searched()
        p.blocked = {p.ingredients[0]["number"]}
        p.result_box.hide()
        p._on_failed("nothing left")
        self.assertFalse(p.result_box.isHidden())
        self.assertTrue(p.edit_button.isEnabled())

    def test_edit_mode_shows_each_percentage_beside_its_color(self):
        p = self.searched()
        p.toggle_edit()
        p.resize(2400, 900)
        p.show()
        QCoreApplication.processEvents()
        for row, ing in zip(p.rows, p.ingredients):
            self.assertEqual(row.pct.text(), f"{ing['percentage']:g}%")
            self.assertTrue(row.pct.isVisible())
            self.assertLess(row.pct.geometry().left() - row.swatch_button.geometry().right(), 20)

    def test_keep_and_dont_use_exclude_each_other(self):
        p = self.searched()
        p.toggle_edit()
        n = p.ingredients[0]["number"]
        p.rows[0].keep.setChecked(True)
        p.rows[0].exclude.setChecked(True)
        self.assertEqual((p.locked, p.blocked), (set(), {n}))
        self.assertFalse(p.rows[0].keep.isChecked())
        p.rows[0].keep.setChecked(True)
        self.assertEqual((p.locked, p.blocked), ({n}, set()))
        self.assertFalse(p.rows[0].exclude.isChecked())

    def test_reset_clears_the_flags(self):
        p = self.searched()
        p.toggle_edit()
        self.assertFalse(p.reset_button.isEnabled())
        p.rows[0].keep.setChecked(True)
        self.assertTrue(p.reset_button.isEnabled())
        p.reset_edits()
        self.assertEqual((p.locked, p.blocked), (set(), set()))
        self.assertFalse(p.rows[0].keep.isChecked())

    def test_suggest_again_sends_the_flags_and_honours_them(self):
        p = self.searched()
        p.toggle_edit()
        n = p.ingredients[0]["number"]
        p.rows[0].exclude.setChecked(True)
        self.assertEqual(p.search_params()["excluded"], [n])
        self.run_search(p)
        self.assertNotIn(n, [i["number"] for i in p.ingredients])
        p.toggle_edit()
        self.assertEqual(p.search_params()["excluded"], [n], "the choices are still sent after Done editing")

    def test_a_kept_color_stays_in_the_next_recipe(self):
        p = self.searched()
        p.toggle_edit()
        n = p.ingredients[-1]["number"]
        p.rows[-1].keep.setChecked(True)
        p.hex_input.blockSignals(True)
        self.run_search(p, "#A3512F")
        p.hex_input.blockSignals(False)
        self.assertIn(n, [i["number"] for i in p.ingredients])

    def test_changing_the_target_leaves_edit_mode(self):
        p = self.searched()
        p.toggle_edit()
        p.rows[0].keep.setChecked(True)
        p.hex_input.setText("#336699")
        self.assertFalse(p.editing)
        self.assertEqual(p.locked, set())
        self.assertTrue(p.edit_toolbar.isHidden())

    def test_swapping_a_color_replaces_it_keeps_its_share_and_locks_the_new_one(self):
        p = self.searched()
        p.toggle_edit()
        old = p.ingredients[0]
        share = old["percentage"]
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory = sqlite3.Row
            pick = c.execute("SELECT * FROM colors WHERE number='1-60'").fetchone()
        with mock.patch.object(p, "_choose_color", return_value=pick) as chooser:
            p.swap(old["number"])
        offered = chooser.call_args.args[0]
        self.assertIn(old["number"], offered, "the picker is told which colors the recipe already has")
        self.assertEqual(p.ingredients[0]["number"], "1-60")
        self.assertEqual(p.ingredients[0]["percentage"], share)
        self.assertEqual(p.locked, {"1-60"})
        self.assertEqual(len(p.rows), len(p.ingredients))

    def test_cancelling_the_picker_changes_nothing(self):
        p = self.searched()
        p.toggle_edit()
        before = [dict(i) for i in p.ingredients]
        with mock.patch.object(p, "_choose_color", return_value=None):
            p.swap(before[0]["number"])
            p.add_color()
        self.assertEqual(p.ingredients, before)

    def test_add_color_adds_a_locked_zero_percent_color_until_full(self):
        p = self.searched()
        p.toggle_edit()
        p.ingredients = p.ingredients[:1]
        p._render_recipe()
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory = sqlite3.Row
            row = c.execute("SELECT * FROM colors WHERE number='1-60'").fetchone()
        with mock.patch.object(p, "_choose_color", return_value=row):
            p.add_color()
        self.assertEqual((p.ingredients[-1]["number"], p.ingredients[-1]["percentage"]), ("1-60", 0))
        self.assertIn("1-60", p.locked)
        p.ingredients = [dict(p.ingredients[0], number=f"1-{i}") for i in range(5)]
        p._render_recipe()
        self.assertFalse(p.add_color_button.isEnabled())
        with mock.patch.object(p, "_choose_color", return_value=row) as chooser:
            p.add_color()
        chooser.assert_not_called()

    def test_the_picker_offers_the_pool_of_the_search(self):
        p = self.searched()
        seen = {}

        def fake_run(dialog):
            seen["numbers"] = set(dialog.choices())
            return False
        with mock.patch.object(p, "_run_dialog", fake_run):
            p._choose_color(["1-1"])
        self.assertEqual(seen["numbers"], set(BASIC) - {"1-1"})


class RemoveTests(EditTests.__base__):
    searched = EditTests.searched

    def test_remove_makes_room_and_asks_for_a_new_search(self):
        p = self.searched()
        p.toggle_edit()
        before = [i["number"] for i in p.ingredients]
        self.assertGreater(len(before), 1)
        p.set_keep(before[0], True)
        p.rows[0].remove_button.click()
        self.assertEqual([i["number"] for i in p.ingredients], before[1:])
        self.assertEqual([r.number for r in p.rows], before[1:])
        self.assertNotIn(before[0], p.locked)
        self.assertTrue(p.add_color_button.isEnabled())
        self.assertFalse(p.accept_button.isEnabled(), "the match on screen is not this recipe's")
        self.assertFalse(p.compare_button.isEnabled())
        p.suggest()
        p.wait_for_search()
        self.assertTrue(p.accept_button.isEnabled())

    def test_the_last_color_cannot_be_removed(self):
        p = self.searched()
        p.toggle_edit()
        while len(p.ingredients) > 1:
            p.remove(p.ingredients[0]["number"])
        self.assertFalse(p.rows[0].remove_button.isEnabled())


class DifferenceTests(unittest.TestCase):
    def test_each_axis_says_which_way_the_mix_is_off(self):
        from colorbench.qt.mixer_page import difference_text
        text = difference_text((50, 10, 10), (52, 7, 10.2))
        self.assertIn("L* +2.0 lighter", text)
        self.assertIn("a* -3.0 greener", text)
        self.assertIn("b* same", text)


class TryInMixerTests(EditTests.__base__):
    searched = EditTests.searched

    def test_the_mixer_opens_with_the_recipe_and_follows_the_delta_e(self):
        from colorbench.qt.mainwindow import MainWindow
        window = MainWindow(self.db, version="t", admin_enabled=False)
        self.addCleanup(window.deleteLater)
        window.navigate("prediction")
        p = window.pages["prediction"]
        self.run_search(p)
        self.assertTrue(p.mixer_button.isHidden(), "offered while editing")
        p.toggle_edit()
        self.assertFalse(p.mixer_button.isHidden())
        recipe = [(i["number"], i["percentage"]) for i in p.ingredients]
        p.mixer_button.click()
        self.assertEqual(window.current_key(), "mixer")
        mixer = window.pages["mixer"]
        filled = [(r.number.text(), r.pct.value()) for r in mixer.slot_rows if r.number.text()]
        self.assertEqual(filled, recipe)
        self.assertFalse(mixer.target_row.isHidden())
        self.assertAlmostEqual(mixer.delta, p.result["delta_e"], delta=0.2)
        started = mixer.delta
        mixer.slot_rows[0].pct.setValue(mixer.slot_rows[0].pct.value() + 40)
        self.assertNotEqual(mixer.delta, started)
        self.assertIn(f"started at {started}", mixer.delta_label.text())
        first = mixer.pin_panels[1]
        self.assertTrue(first.holds_target, "the target is pinned as Mix 1")
        self.assertIn(p.result["target_hex"], first.hex_label.text())
        for axis in ("L*", "a*", "b*"):
            self.assertIn(axis, first.l_label.text())
            self.assertIn(axis, mixer.difference_label.text())
        self.assertFalse(first.keep_button.isEnabled())
        self.assertIsNone(mixer.keep_pin(1))
        mixer.pin_buttons[1].click()                # without pressing Mix first
        self.assertIn("b*", mixer.pin_panels[2].l_label.text())
        hex_then = mixer.pins[2]["hex"]
        mixer.slot_rows[0].pct.setValue(mixer.slot_rows[0].pct.value() + 100)
        mixer.pin_buttons[1].click()
        self.assertNotEqual(mixer.pins[2]["hex"], hex_then, "the pin is what the slots hold now")
        self.assertEqual(mixer.pins[2]["slots"], mixer.slots())
        mixer.clear_target_button.click()
        self.assertTrue(mixer.target_row.isHidden())
        self.assertFalse(first.holds_target)
        self.assertEqual(first.hex_label.text(), "")


class BatchTests(Base):
    def test_prepare_batch_lists_the_recipe_in_grams(self):
        p = self.page()
        self.run_search(p)
        dialogs = []
        p._run_dialog = dialogs.append
        p.batch_button.click()
        dialog, = dialogs
        self.assertEqual(len(dialog.gram_labels), sum(1 for i in p.ingredients if i["percentage"] > 0))
        grams = [float(g.text().removesuffix(" g")) for g in dialog.gram_labels]
        self.assertAlmostEqual(sum(grams), 10.0, places=2)


class CompareAndAcceptTests(Base):
    def searched(self):
        p = self.page()
        self.run_search(p)
        return p

    def test_compare_reports_the_difference(self):
        p = self.searched()
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or True):
            p.compare()
        self.assertEqual(type(shown[0]).__name__, "CompareDialog")
        self.assertEqual(shown[0].report["delta_e"], shown[0].report["delta_e"])
        self.assertGreater(shown[0].report["delta_e"], 0)
        self.assertIn(f"{shown[0].report['delta_e']:.2f}", shown[0].de_label.text())

    def test_accept_saves_a_custom_color_with_its_recipe(self):
        p = self.searched()
        before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        ings = [(i["number"], i["percentage"]) for i in p.ingredients]

        def fake(dialog):
            self.assertEqual(type(dialog).__name__, "AcceptDialog")
            dialog.name.setText("Predicted Rust")
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            res = p.accept_result()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], before + 1)
        row = self.sql("SELECT name, is_custom_mix FROM colors WHERE number=?", res["number"])[0]
        self.assertEqual(row, ("Predicted Rust", 1))
        recipe = self.sql("SELECT target_hex, achieved_hex, delta_e, ingredients_json FROM recipes WHERE color_number=?", res["number"])[0]
        self.assertEqual(recipe[0], "#A3512F")
        self.assertEqual(recipe[1], p.result["achieved_hex"])
        self.assertAlmostEqual(recipe[2], p.result["delta_e"], places=1)
        import json
        saved = json.loads(recipe[3])
        self.assertEqual([(i["number"], i["percentage"]) for i in saved], ings)
        self.assertIn(res["number"], p.saved_label.text())
        self.assertFalse(p.show_in_library_button.isHidden())
        p.show_in_library_button.click()
        self.assertEqual(self.nav[-1], ("library", {"number": res["number"]}))
        self.assertFalse(p.view_card_button.isHidden())
        p.view_card_button.click()
        self.assertEqual(self.nav[-1], ("card", {"number": res["number"]}))

    def test_cancelling_the_accept_dialog_saves_nothing(self):
        p = self.searched()
        before = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        with mock.patch.object(p, "_run_dialog", return_value=False):
            self.assertIsNone(p.accept_result())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], before)

    def test_the_accept_dialog_is_prefilled_with_a_guessed_name_and_family(self):
        p = self.searched()
        seen = {}

        def fake(dialog):
            seen["name"], seen["family"] = dialog.name.text(), dialog.family.currentData()
            return False
        with mock.patch.object(p, "_run_dialog", fake):
            p.accept_result()
        self.assertTrue(seen["name"])
        self.assertIn(seen["family"], p.families)

    def test_accepting_with_an_open_project_can_also_save_there(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO projects (name, brand) VALUES ('Sunset', 'Golden Heavy Body')")
            pid = c.execute("SELECT id FROM projects").fetchone()[0]
            c.execute("UPDATE settings SET active_project_id=?", (pid,))
            c.commit()
        p = self.searched()
        p.refresh()
        self.assertIn("Sunset", p.project_label.text())

        def fake(dialog):
            self.assertIsNotNone(dialog.to_project)
            dialog.to_project.setChecked(True)
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            res = p.accept_result()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors WHERE project_id=? AND color_number=?", pid, res["number"])[0][0], 1)

    def test_a_save_error_is_shown_not_raised(self):
        p = self.searched()
        with mock.patch.object(p, "_run_dialog", return_value=True), \
                mock.patch.object(prediction_page.mixing, "save_mix", side_effect=prediction_page.mixing.MixError("nope")):
            self.assertIsNone(p.accept_result())
        self.assertEqual(p.error.text(), "nope")


class RegistrationTests(Base):
    def test_the_main_window_builds_the_real_page(self):
        window = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(window.deleteLater)
        window.show_page("prediction")
        self.assertIsInstance(window.pages["prediction"], PredictionPage)


if __name__ == "__main__":
    unittest.main()
