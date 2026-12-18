# rev 1.0
"""Palette extraction on the Projects page: the dialogs, the worker threads and the Extracted Palette
panel (Qt migration step 4m)."""
import json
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
from PySide6.QtWidgets import QApplication

from colorbench.core import database, extraction, projects as P
from colorbench.qt import main as qt_main
from colorbench.qt.extraction_ui import ExtractDialog, NamingDialog, SwatchCard
from colorbench.qt.projects_page import ProjectsPage
from colorbench.qt.state import AppContext, AppState
from fixture_db import fixture_db_path

BRAND = "Golden Heavy Body"
FOUR = [(200, 40, 30), (30, 90, 180), (240, 220, 60), (40, 120, 60)]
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
        self.sql("UPDATE settings SET prediction_pool = 'library'")
        self.state = AppState()
        self.state.ignore_custom_colors = False
        self.ctx = AppContext(self.db, self.state, lambda key, **kw: None)
        self.confirms, self.answer = [], True
        self.dialogs = []
        self.image = self.make_image("blocks.png", np.concatenate([np.full((60, 40, 3), c) for c in FOUR], axis=1))

    def make_image(self, name, array):
        path = Path(self.tmp.name) / name
        Image.fromarray(np.asarray(array).astype("uint8")).save(path)
        return str(path)

    def page(self, image=None, k=10, naming=("", "")):
        p = ProjectsPage(self.ctx)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.wait_for_work)
        p.resize(1300, 900)
        p.show()
        self.addCleanup(p.hide)
        p.refresh()
        p.image, p.k, p.naming, p.picks = image or self.image, k, naming, []

        def confirm(title, text):
            self.confirms.append((title, text))
            return self.answer

        def run_dialog(dialog):
            self.dialogs.append(dialog)
            if isinstance(dialog, ExtractDialog):
                if p.image is None:
                    return False
                dialog._choose_image = lambda: p.image
                dialog.choose_image()
                dialog.slider.setValue(p.k)
                return True
            if isinstance(dialog, NamingDialog):
                if p.naming is None:
                    return False
                dialog.prefix_input.setText(p.naming[0])
                dialog.suffix_input.setText(p.naming[1])
                return True
            return True

        def choose_project(labels):
            p.picks.append(labels)
            return labels[0] if p.pick is None else p.pick
        p.pick = None
        p._confirm, p._run_dialog, p._choose_project = confirm, run_dialog, choose_project
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def make(self, name="Sunset", brand=BRAND, open_it=False):
        with database.connection(self.db) as conn:
            pid = P.create(conn, name, brand)["id"]
            if open_it:
                P.open_project(conn, pid)
        return pid

    def extract(self, p, pid=None, via_detail=True):
        """Open the project and press Extract in its view; wait for the work."""
        if pid is not None and via_detail:
            with database.connection(self.db) as conn:
                P.open_project(conn, pid)          # only the active project can be changed
            p.show_detail(pid)
        p.extract_button.click() if via_detail else p.extract_list_button.click()
        p.wait_for_work()

    def pending(self):
        return self.sql("SELECT COUNT(*) FROM extraction_swatches WHERE added_to_library = 0")[0][0]


class DialogTests(Base):
    def test_extract_dialog_needs_an_image_and_offers_5_to_20_colors(self):
        d = ExtractDialog("Sunset")
        self.addCleanup(d.deleteLater)
        self.assertFalse(d.run_button.isEnabled())
        self.assertEqual((d.slider.minimum(), d.slider.maximum(), d.k(), d.k_label.text()), (5, 20, 10, "10"))
        d.slider.setValue(14)
        self.assertEqual((d.k(), d.k_label.text()), (14, "14"))
        self.assertIn("Sunset", d.intro.text())
        d._choose_image = lambda: ""
        d.choose_image()
        self.assertFalse(d.run_button.isEnabled())
        self.assertEqual(d.image_path, "")
        d._choose_image = lambda: self.image
        d.choose_image()
        self.assertTrue(d.run_button.isEnabled())
        self.assertEqual((d.image_path, d.file_label.text()), (self.image, "blocks.png"))
        self.assertFalse(d.thumbnail.pixmap().isNull())
        self.assertLessEqual(d.thumbnail.pixmap().width(), 380)

    def test_a_file_that_is_not_an_image_has_no_preview(self):
        d = ExtractDialog("Sunset")
        self.addCleanup(d.deleteLater)
        junk = Path(self.tmp.name) / "junk.png"
        junk.write_bytes(b"nope")
        d.set_image(str(junk))
        self.assertEqual(d.thumbnail.text(), "No preview for this file")
        self.assertTrue(d.thumbnail.pixmap().isNull())
        self.assertTrue(d.run_button.isEnabled(), "the run itself reports the problem")

    def test_naming_dialog_builds_the_example_and_drops_blank_parts(self):
        d = NamingDialog("Soft Blue")
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.preview.text(), "Example: Soft Blue")
        d.prefix_input.setText("  Sky ")
        self.assertEqual((d.prefix(), d.preview.text()), ("Sky", "Example: Sky – Soft Blue"))
        d.suffix_input.setText("v2")
        self.assertEqual(d.preview.text(), "Example: Sky – Soft Blue – v2")
        d.prefix_input.setText("")
        self.assertEqual(d.preview.text(), "Example: Soft Blue – v2")
        self.assertEqual(d.prefix_input.maxLength(), 30)


class StartTests(Base):
    def test_with_no_projects_it_says_to_create_one(self):
        p = self.page()
        p.extract_list_button.click()
        self.assertEqual(p.message.text(), "Create a project first, then extract a palette into it.")
        self.assertEqual(self.dialogs, [])
        self.assertIsNone(p.worker)

    def test_the_open_project_is_used_without_asking(self):
        pid = self.make("Sunset", open_it=True)
        self.make("Other")
        p = self.page()
        self.extract(p, via_detail=False)
        self.assertEqual(p.picks, [])
        self.assertEqual({r[0] for r in self.sql("SELECT project_id FROM extraction_swatches")}, {pid})
        self.assertEqual(p.detail["project"]["id"], pid, "the project view opens to show the swatches")

    def test_with_none_active_nothing_is_extracted(self):
        self.make("Sunset")
        p = self.page()
        p.extract_list_button.click()
        self.assertIn("Make Active", p.message.text())
        self.assertEqual(self.dialogs, [])
        self.assertIsNone(p.worker)

    def test_cancelling_the_dialog_stages_nothing(self):
        self.make("Sunset", open_it=True)
        p = self.page()
        p.image = None
        p.extract_list_button.click()
        self.assertEqual(len(self.dialogs), 1)
        self.assertIsNone(p.worker)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches")[0][0], 0)

    def test_a_project_that_is_not_active_cannot_be_extracted_into(self):
        self.make("Active one", open_it=True)
        viewed = self.make("Viewed")
        p = self.page()
        self.assertTrue(p.show_detail(viewed))
        self.assertFalse(p.extract_button.isEnabled())
        p.extract_palette()
        self.assertEqual(self.dialogs, [])
        self.assertIsNone(p.worker)


class RunTests(Base):
    def test_a_run_stages_the_swatches_and_shows_the_panel(self):
        pid = self.make()
        p = self.page()
        self.extract(p, pid)
        self.assertEqual(p.message.text(), "Found 4 colors in the image. Check the swatches you want, then add them to the library.")
        self.assertEqual(len(p.extracted.cards), 4)
        self.assertFalse(p.extracted.isHidden())
        self.assertEqual((p.stats_labels["extracted"].text(), p.stats_labels["pending"].text()), ("4", "4"))
        self.assertEqual(p.inspector["pending"].text(), "4 pending colors")
        self.assertTrue((Path(self.tmp.name) / "photos" / f".extraction_source_{pid}.png").exists())
        self.assertFalse(p.extracted.source.pixmap().isNull())
        self.assertTrue(p.busy_row.isHidden())
        self.assertIsNone(p.worker)
        self.assertTrue(p.extract_button.isEnabled() and p.extract_list_button.isEnabled())

    def test_the_slider_sets_how_many_colors_are_looked_for(self):
        pid = self.make()
        rng = np.random.RandomState(3)
        noisy = self.make_image("noise.png", rng.randint(0, 256, (80, 80, 3)))
        p = self.page(image=noisy, k=7)
        self.extract(p, pid)
        self.assertEqual(len(p.extracted.cards), 7)

    def test_the_cards_show_name_color_family_coverage_and_recipe(self):
        pid = self.make()
        p = self.page()
        self.extract(p, pid)
        card = p.extracted.cards[0]
        sw = card.swatch_data
        self.assertEqual(card.title.text(), sw["suggested_name"])
        self.assertIn(sw["hex"], card.hex_label.text())
        self.assertIn(sw["family"], card.hex_label.text())
        self.assertIn("25% of the image", card.hex_label.text())
        self.assertIn(sw["recipe"][0]["name"], card.recipe_label.text())
        self.assertRegex(card.recipe_label.text(), r"^#\d+-\d+ .+ — \d+(\.\d+)?%")
        self.assertEqual(len(card.recipe_label.text().splitlines()), len(sw["recipe"]))
        self.assertIn("Closest in library: #", card.nearest_label.text())
        self.assertFalse(card.check.isChecked())

    def test_a_swatch_with_no_recipe_says_so(self):
        pid = self.make()
        self.sql("UPDATE settings SET prediction_pool = 'basic'")          # the fixture's Palette is empty
        p = self.page()
        self.extract(p, pid)
        self.assertTrue(all(c.recipe_label.text() == "No recipe could be predicted for this swatch." for c in p.extracted.cards))

    def test_ignore_custom_colors_follows_the_checkbox(self):
        pid = self.make()
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE brand = ?", BRAND)
        self.state.ignore_custom_colors = True
        p = self.page()
        self.extract(p, pid)
        self.assertTrue(all("No recipe" in c.recipe_label.text() for c in p.extracted.cards))
        self.state.ignore_custom_colors = False
        self.answer = True
        self.extract(p, pid)
        self.assertTrue(all("No recipe" not in c.recipe_label.text() for c in p.extracted.cards))

    def test_the_checkbox_and_the_shared_setting_stay_in_step(self):
        p = self.page()
        self.assertFalse(p.extracted.ignore_custom.isChecked())
        p.extracted.ignore_custom.setChecked(True)
        self.assertTrue(self.state.ignore_custom_colors)
        self.state.ignore_custom_colors = False
        self.assertFalse(p.extracted.ignore_custom.isChecked())

    def test_the_page_is_locked_while_the_work_runs(self):
        pid = self.make()
        p = self.page()
        with database.connection(self.db) as conn:
            P.open_project(conn, pid)
        p.show_detail(pid)
        p.message.setText("An old message")
        p.extract_button.click()
        self.assertIsNotNone(p.worker)
        first = p.worker
        self.assertFalse(p.busy_row.isHidden())
        self.assertEqual(p.busy_label.text(), "Scanning the image for colors…")
        self.assertFalse(p.extract_button.isEnabled())
        self.assertFalse(p.extract_list_button.isEnabled())
        self.assertEqual(p.message.text(), "", "an old message is cleared while the work runs")
        p.extract_palette()                                   # a second start is ignored
        self.assertIs(p.worker, first)
        self.assertEqual(len(self.dialogs), 1)
        p.wait_for_work()
        self.assertTrue(p.busy_row.isHidden())

    def test_a_second_run_asks_before_replacing_and_keeps_the_answer(self):
        pid = self.make()
        p = self.page()
        self.extract(p, pid)
        first_ids = self.sql("SELECT id FROM extraction_swatches ORDER BY id")
        self.answer = False
        p.extract_button.click()
        p.wait_for_work()
        self.assertEqual(self.confirms, [("Replace extraction?", "This project already has an unreviewed extraction (4 swatches). Replace it?")])
        self.assertEqual(self.sql("SELECT id FROM extraction_swatches ORDER BY id"), first_ids)
        self.answer = True
        p.extract_button.click()
        p.wait_for_work()
        self.assertEqual(len(self.confirms), 2)
        self.assertNotEqual(self.sql("SELECT id FROM extraction_swatches ORDER BY id"), first_ids)
        self.assertEqual(len(p.extracted.cards), 4)
        self.assertIsNone(p.worker)

    def test_the_replace_question_mentions_what_is_kept(self):
        pid = self.make()
        p = self.page()
        self.extract(p, pid)
        p.extracted.cards[0].check.setChecked(True)
        p.extracted.cards[1].check.setChecked(True)
        p.add_selected()
        p.wait_for_work()
        self.assertEqual(self.pending(), 2)
        self.answer = False
        p.extract_button.click()
        p.wait_for_work()
        self.assertEqual(self.confirms[-1][1], "This project already has an unreviewed extraction (2 swatches). "
                                                "Replace it? Your 2 previously added colors will be kept.")

    def test_problems_are_reported_and_leave_things_alone(self):
        pid = self.make()
        junk = Path(self.tmp.name) / "junk.png"
        junk.write_bytes(b"nope")
        text = Path(self.tmp.name) / "notes.txt"
        text.write_text("hi")
        p = self.page()
        p.image = str(junk)
        self.extract(p, pid)
        self.assertTrue(p.message.text().startswith("could not read that image"), p.message.text())
        p.image = str(text)
        self.extract(p, pid)
        self.assertEqual(p.message.text(), "that doesn't look like an image file this app can read")
        p.image = str(Path(self.tmp.name) / "missing.png")
        self.extract(p, pid)
        self.assertTrue(p.message.text().startswith("could not read that image"), p.message.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches")[0][0], 0)
        self.assertTrue(p.extracted.isHidden())
        self.assertTrue(p.busy_row.isHidden())
        self.assertIsNone(p.worker)
        self.assertTrue(p.extract_button.isEnabled())

    def test_a_project_without_swatches_has_no_panel_and_each_project_has_its_own(self):
        a, b = self.make("A"), self.make("B")
        p = self.page()
        p.show_detail(b)
        self.assertTrue(p.extracted.isHidden())
        self.extract(p, a)
        self.assertFalse(p.extracted.isHidden())
        p.back()
        p.show_detail(b)
        self.assertTrue(p.extracted.isHidden())
        p.back()
        p.show_detail(a)
        self.assertEqual(len(p.extracted.cards), 4, "swatches survive leaving and coming back")

    def test_shutdown_waits_for_a_running_extraction(self):
        pid = self.make(open_it=True)
        p = self.page()
        p.show_detail(pid)
        p.extract_button.click()
        p.shutdown()
        self.assertFalse(p.worker.isRunning())
        p.wait_for_work()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches")[0][0], 4)
        p.shutdown()


class PanelTests(Base):
    def staged(self, **kw):
        pid = self.make()
        p = self.page(**kw)
        self.extract(p, pid)
        return pid, p

    def test_add_and_delete_wait_for_a_ticked_swatch(self):
        pid, p = self.staged()
        panel = p.extracted
        self.assertFalse(panel.add_button.isEnabled())
        self.assertFalse(panel.delete_button.isEnabled())
        self.assertTrue(panel.select_all_button.isEnabled())
        panel.cards[2].check.setChecked(True)
        self.assertTrue(panel.add_button.isEnabled() and panel.delete_button.isEnabled())
        panel.cards[2].check.setChecked(False)
        self.assertFalse(panel.add_button.isEnabled())
        panel.select_all_button.click()
        self.assertEqual(len(panel.selected_ids()), 4)
        self.assertEqual(panel.selected_ids(), [c.swatch_data["id"] for c in panel.cards])

    def test_delete_selected_removes_only_the_ticked_ones_without_asking(self):
        pid, p = self.staged()
        keep = p.extracted.cards[3].swatch_data["id"]
        for c in p.extracted.cards[:2]:
            c.check.setChecked(True)
        p.extracted.delete_button.click()
        self.assertEqual(p.message.text(), "2 swatches removed.")
        self.assertEqual(self.confirms, [])
        self.assertEqual(len(p.extracted.cards), 2)
        self.assertEqual(p.stats_labels["pending"].text(), "2")
        self.assertIn(keep, [c.swatch_data["id"] for c in p.extracted.cards])
        p.extracted.cards[0].check.setChecked(True)
        p.extracted.delete_button.click()
        self.assertEqual(p.message.text(), "1 swatch removed.")
        p.extracted.select_all_button.click()
        p.extracted.delete_button.click()
        self.assertTrue(p.extracted.isHidden())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches")[0][0], 0)

    def test_add_selected_creates_the_colors_with_prefix_and_suffix(self):
        pid, p = self.staged(naming=("Pre", "Suf"))
        for c in p.extracted.cards[:2]:
            c.check.setChecked(True)
        p.extracted.add_button.click()
        self.assertIsNotNone(p.worker)
        self.assertEqual(p.busy_label.text(), "Adding to the library…")
        self.assertFalse(p.extracted.add_button.isEnabled())
        p.wait_for_work()
        self.assertEqual(p.message.text(), "2 new, 0 already in your library, 2 recipe cards predicted.")
        names = [r[0] for r in self.sql("SELECT name FROM colors WHERE is_extracted = 1 ORDER BY number")]
        self.assertEqual(len(names), 2)
        self.assertTrue(all(n.startswith("Pre – ") and n.endswith(" – Suf") for n in names), names)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors WHERE project_id = ?", pid)[0][0], 2)
        self.assertEqual(len(p.extracted.cards), 2)
        self.assertEqual((p.stats_labels["colors"].text(), p.stats_labels["extracted"].text(), p.stats_labels["pending"].text()), ("2", "4", "2"))
        self.assertEqual(len(p.cards), 2, "the project's color cards show the new colors")
        self.assertTrue(p.busy_row.isHidden())

    def test_the_naming_dialog_gets_the_first_ticked_swatchs_suggestion_and_cancel_adds_nothing(self):
        pid, p = self.staged(naming=None)
        p.extracted.cards[1].check.setChecked(True)
        p.extracted.cards[2].check.setChecked(True)
        p.extracted.add_button.click()
        self.assertIsInstance(self.dialogs[-1], NamingDialog)
        self.assertEqual(self.dialogs[-1].suggested, p.extracted.cards[1].swatch_data["suggested_name"])
        self.assertIsNone(p.worker)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE is_extracted = 1")[0][0], 0)
        self.assertEqual(self.pending(), 4)

    def test_everything_added_hides_the_panel_and_reports(self):
        pid, p = self.staged()
        p.extracted.select_all_button.click()
        p.extracted.add_button.click()
        p.wait_for_work()
        self.assertTrue(p.extracted.isHidden())
        self.assertEqual(p.message.text(), "4 new, 0 already in your library, 4 recipe cards predicted.")
        self.assertEqual(self.pending(), 0)

    def test_a_swatch_matching_an_existing_color_is_linked(self):
        pid = self.make()
        flat = self.make_image("ultramarine.png", np.full((30, 30, 3), (53, 52, 99)))
        p = self.page(image=flat)
        self.extract(p, pid)
        p.extracted.select_all_button.click()
        p.extracted.add_button.click()
        p.wait_for_work()
        self.assertEqual(p.message.text(), "0 new, 1 already in your library, 0 recipe cards predicted.")
        self.assertEqual(self.sql("SELECT color_number FROM project_colors"), [("1-9",)])

    def test_the_palette_cap_and_failures_are_reported(self):
        pid, p = self.staged()
        p.extracted.select_all_button.click()
        with mock.patch("colorbench.core.colors.add_to_basic_set_if_room", return_value=False):
            p.extracted.add_button.click()
            p.wait_for_work()
        self.assertEqual(p.message.text(), "4 new, 0 already in your library, 4 recipe cards predicted. "
                                           "(4 couldn't be added to Basic Set (cap reached).)")

    def test_a_failing_swatch_is_counted_and_stays_in_the_panel(self):
        pid, p = self.staged()
        p.extracted.select_all_button.click()
        real = extraction.create_extracted_color
        calls = []

        def flaky(*a, **kw):
            calls.append(1)
            if len(calls) == 2:
                raise sqlite3.OperationalError("boom")
            return real(*a, **kw)
        with mock.patch.object(extraction, "create_extracted_color", flaky):
            p.extracted.add_button.click()
            p.wait_for_work()
        self.assertIn("3 new, 0 already in your library, 3 recipe cards predicted. 1 could not be added.", p.message.text())
        self.assertEqual(len(p.extracted.cards), 1)

    def test_a_commit_that_cannot_run_reports_and_unlocks(self):
        pid, p = self.staged()
        p.extracted.select_all_button.click()
        with mock.patch.object(extraction, "commit_batch", side_effect=RuntimeError("disk gone")):
            p.extracted.add_button.click()
            p.wait_for_work()
        self.assertEqual(p.message.text(), "Adding to the library failed: disk gone")
        self.assertIsNone(p.worker)
        self.assertTrue(p.busy_row.isHidden())
        self.assertEqual(len(p.extracted.cards), 4)

    def test_delete_and_add_do_nothing_while_work_is_running(self):
        pid, p = self.staged()
        p.extracted.select_all_button.click()
        busy = mock.Mock()
        p.worker = busy
        p.delete_selected()
        p.add_selected()
        p.worker = None
        self.assertEqual(self.pending(), 4)
        self.assertEqual(len(self.dialogs), 1, "the naming dialog was not even opened")
        self.assertFalse(busy.method_calls)

    def test_custom_colors_count_as_ingredients_when_the_checkbox_is_off(self):
        pid, p = self.staged()
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE brand = ?", BRAND)
        self.assertFalse(self.state.ignore_custom_colors)
        p.extracted.select_all_button.click()
        p.extracted.add_button.click()
        p.wait_for_work()
        self.assertEqual(p.message.text(), "4 new, 0 already in your library, 4 recipe cards predicted.")

    def test_palette_only_limits_the_recipes_of_added_colors(self):
        pid, p = self.staged()
        self.sql("UPDATE settings SET prediction_pool = 'basic'")          # nothing in the Palette to mix from
        p.refresh()
        p.extracted.select_all_button.click()
        p.extracted.add_button.click()
        p.wait_for_work()
        # Each color added joins the Palette and can then serve the next one, so only the first goes without.
        self.assertEqual(p.message.text(), "4 new, 0 already in your library, 3 recipe cards predicted.")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE is_extracted = 1 AND is_basic = 1"), [(4,)])

    def test_the_ignore_custom_checkbox_reaches_the_recipe_of_added_colors(self):
        pid, p = self.staged()
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE brand = ?", BRAND)
        p.extracted.ignore_custom.setChecked(True)
        p.extracted.select_all_button.click()
        p.extracted.add_button.click()
        p.wait_for_work()
        self.assertEqual(p.message.text(), "4 new, 0 already in your library, 0 recipe cards predicted.")

    def test_only_the_projects_own_swatches_are_ticked_by_select_all(self):
        pid, p = self.staged()
        other = self.make("Other")
        self.sql("INSERT INTO extraction_swatches (project_id, swatch_number, lab_l, lab_a, lab_b, hex_value, family, coverage_pct, created_at) "
                 "VALUES (?, 1, 50, 0, 0, '#777777', 'grays', 100, 't')", other)
        p.extracted.select_all_button.click()
        self.assertEqual(len(p.extracted.selected_ids()), 4)
        p.extracted.delete_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches WHERE project_id = ?", other)[0][0], 1)

    def test_a_card_is_as_tall_as_its_wrapped_text_needs(self):
        base = {"id": 1, "hex": "#336699", "family": "blues", "suggested_name": "Soft Blue", "coverage": 12.5,
                "nearest": None}
        few = SwatchCard({**base, "recipe": [{"number": "1-9", "name": "Ultramarine Blue", "percentage": 100}]})
        many = SwatchCard({**base, "recipe": [{"number": f"1-{i}", "name": "A Rather Long Pigment Name Indeed", "percentage": 20}
                                              for i in range(5)]})
        for c in (few, many):
            self.addCleanup(c.deleteLater)
            self.assertEqual(c.height(), c.layout().totalHeightForWidth(c.width()))
        self.assertGreater(many.height(), few.height() + 60)

    def test_swatch_card_without_nearest_or_recipe(self):
        sw = {"id": 1, "hex": "#336699", "family": "blues", "suggested_name": "Soft Blue", "coverage": 12.5,
              "nearest": None, "recipe": None}
        card = SwatchCard(sw)
        self.addCleanup(card.deleteLater)
        self.assertTrue(card.nearest_label.isHidden())
        self.assertIn("12.5% of the image", card.hex_label.text())
        self.assertEqual(card.recipe_label.text(), "No recipe could be predicted for this swatch.")


if __name__ == "__main__":
    unittest.main()
