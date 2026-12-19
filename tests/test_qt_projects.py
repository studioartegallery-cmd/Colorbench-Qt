# rev 1.1
"""The Projects page, the project variant of the saved-shade viewer, and the picker's family filter
(Qt migration step 4l)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from colorbench.core import database, projects as P
from colorbench.qt import main as qt_main
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.projects_page import NotesDialog, ProjectCard, ProjectShadesDialog, ProjectsPage
from colorbench.qt.shades_page import ShadeViewDialog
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
    ACTIVATE = False        # True where the tests change a project: only the active one can be changed

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.sql("UPDATE settings SET prediction_pool = 'library'")
        self.state = AppState()
        self.nav = []
        self.ctx = AppContext(self.db, self.state, lambda key, **kw: self.nav.append((key, kw)))
        self.confirms = []
        self.answer = True

    def page(self):
        p = ProjectsPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(1200, 800)
        p.show()
        self.addCleanup(p.hide)
        p.refresh()

        def confirm(title, text):
            self.confirms.append((title, text))
            return self.answer
        p._confirm = confirm
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def make(self, name="Sunset", brand=BRAND, n_colors=0):
        with database.connection(self.db) as conn:
            pid = P.create(conn, name, brand)["id"]
            for number in self.numbers(n_colors):
                P.add_color(conn, pid, number)
            if self.ACTIVATE:
                P.open_project(conn, pid)
        return pid

    def numbers(self, n):
        return [r[0] for r in self.sql("SELECT number FROM colors WHERE in_brand_library = 1 AND brand = ? ORDER BY number LIMIT ?", BRAND, n)]

    def row(self, p, name):
        return next(r for r in p.rows if r.project["name"] == name)


class ListTests(Base):
    def test_an_empty_list_says_so_and_no_project_is_open(self):
        p = self.page()
        self.assertFalse(p.empty_note.isHidden())
        self.assertEqual(p.banner.text(), "No active project — press Make Active on one below.")
        self.assertEqual(p.working.text(), f"Working in: {BRAND} · Acrylic")

    def test_create_is_disabled_until_there_is_a_name(self):
        p = self.page()
        self.assertFalse(p.create_button.isEnabled())
        p.new_name.setText("   ")
        self.assertFalse(p.create_button.isEnabled())
        p.new_name.setText("Sunset")
        self.assertTrue(p.create_button.isEnabled())

    def test_create_adds_the_project_under_the_working_brand_and_clears_the_box(self):
        p = self.page()
        p.new_name.setText(" Sunset ")
        p.create_button.click()
        self.assertEqual(self.sql("SELECT name, brand FROM projects"), [("Sunset", BRAND)])
        self.assertEqual(p.new_name.text(), "")
        self.assertEqual([r.project["name"] for r in p.rows], ["Sunset"])
        self.assertTrue(p.empty_note.isHidden())
        self.assertEqual(p.rows[0].count_label.text(), "0 colors")

    def test_after_create_the_next_name_can_be_typed_straight_away(self):
        p = self.page()
        p.show()
        for name in ("First", "Second"):
            QTest.keyClicks(p.focusWidget() or p.new_name, name)      # the second name goes wherever the cursor is
            QTest.mouseClick(p.create_button, Qt.MouseButton.LeftButton)
            self.assertIs(p.focusWidget(), p.new_name)
        self.assertEqual(sorted(r.project["name"] for r in p.rows), ["First", "Second"])

    def test_pressing_enter_creates_too(self):
        p = self.page()
        p.new_name.setText("Harbor")
        QTest.keyClick(p.new_name, Qt.Key.Key_Return)
        self.assertEqual(self.sql("SELECT name FROM projects"), [("Harbor",)])

    def test_a_taken_name_is_explained_and_nothing_is_created(self):
        self.make("Sunset")
        p = self.page()
        p.new_name.setText("SUNSET")
        p.create_button.click()
        self.assertEqual(p.create_error.text(), f'"SUNSET" already exists for {BRAND}.')
        self.assertEqual(p.new_name.text(), "SUNSET", "the typed name stays for correcting")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM projects")[0][0], 1)
        p.new_name.setText("Sunset 2")
        p.create_button.click()
        self.assertEqual(p.create_error.text(), "")

    def test_rows_show_counts_dates_and_the_open_tag(self):
        a = self.make("Sunset", n_colors=3)
        self.make("Harbor", n_colors=1)
        with database.connection(self.db) as conn:
            P.open_project(conn, a)
        p = self.page()
        self.assertEqual([r.project["name"] for r in p.rows], ["Harbor", "Sunset"], "alphabetical")
        harbor, sunset = p.rows
        self.assertEqual((harbor.count_label.text(), sunset.count_label.text()), ("1 color", "3 colors"))
        self.assertIsNone(harbor.tag)
        self.assertEqual(sunset.tag.text(), "Active")
        self.assertEqual((harbor.open_button.text(), sunset.open_button.text()), ("Make Active", "Deactivate"))
        self.assertEqual(p.banner.text(), "Active project: Sunset")
        self.assertRegex(sunset.date_label.text(), r"^\d{4}-\d\d-\d\d$")

    def test_open_and_close(self):
        a, b = self.make("Sunset"), self.make("Harbor")
        p = self.page()
        self.row(p, "Sunset").open_button.click()
        self.assertEqual(self.sql("SELECT active_project_id FROM settings")[0][0], a)
        self.assertEqual(p.banner.text(), "Active project: Sunset")
        self.row(p, "Harbor").open_button.click()
        self.assertEqual(self.sql("SELECT active_project_id FROM settings")[0][0], b)
        self.assertIsNone(self.row(p, "Sunset").tag, "only one project is open at a time")
        self.row(p, "Harbor").open_button.click()
        self.assertIsNone(self.sql("SELECT active_project_id FROM settings")[0][0])
        self.assertEqual(p.banner.text(), "No active project — press Make Active on one below.")

    def test_opening_a_project_deleted_elsewhere_is_explained(self):
        a = self.make("Sunset")
        p = self.page()
        self.sql("DELETE FROM projects WHERE id = ?", a)
        p.open_project(a)
        self.assertEqual(p.message.text(), P.GONE)
        self.assertEqual(p.rows, [])
        self.assertIsNone(self.sql("SELECT active_project_id FROM settings")[0][0])

    def test_only_this_brands_projects_are_listed(self):
        self.make("Sunset")
        self.make("Other", brand="Liquitex")
        p = self.page()
        self.assertEqual([r.project["name"] for r in p.rows], ["Sunset"])


class RenameDeleteTests(Base):
    def test_rename_in_place(self):
        a = self.make("Sunset")
        p = self.page()
        row = self.row(p, "Sunset")
        row.rename_button.click()
        self.assertEqual(row.rename_input.text(), "Sunset")
        row.rename_input.setText("Dusk")
        row.rename_save.click()
        self.assertEqual(self.sql("SELECT name FROM projects WHERE id = ?", a), [("Dusk",)])
        self.assertEqual([r.project["name"] for r in p.rows], ["Dusk"])

    def test_rename_refusals_stay_in_the_editor_and_cancel_restores_the_row(self):
        self.make("Sunset")
        self.make("Harbor")
        p = self.page()
        row = self.row(p, "Harbor")
        row.rename_button.click()
        row.rename_input.setText("sunset")
        row.rename_save.click()
        self.assertEqual(row.rename_error.text(), f'"sunset" already exists for {BRAND}.')
        row.rename_input.setText("  ")
        QTest.keyClick(row.rename_input, Qt.Key.Key_Return)
        self.assertEqual(row.rename_error.text(), "A project needs a name.")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM projects WHERE name = 'Harbor'")[0][0], 1)
        row.rename_cancel.click()
        self.assertEqual(row.name_button.text(), "Harbor")

    def test_delete_asks_first_and_keeps_the_colors(self):
        a = self.make("Sunset", n_colors=2)
        colors = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        p = self.page()
        self.answer = False
        self.row(p, "Sunset").delete_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM projects")[0][0], 1, "declined")
        self.assertIn(f'Delete "Sunset"?', self.confirms[-1][1])
        self.assertIn(f"stay in the {BRAND} library", self.confirms[-1][1])
        self.answer = True
        self.row(p, "Sunset").delete_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM projects")[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], colors)
        self.assertEqual(p.rows, [])
        self.assertFalse(p.empty_note.isHidden())

    def test_deleting_the_open_project_closes_it_and_removes_its_source_image(self):
        a = self.make("Sunset")
        photos = self.db.parent / "photos"
        photos.mkdir()
        (photos / f".extraction_source_{a}.png").write_bytes(b"x")
        self.sql("UPDATE projects SET extraction_source_image = ? WHERE id = ?", f".extraction_source_{a}.png", a)
        with database.connection(self.db) as conn:
            P.open_project(conn, a)
        p = self.page()
        self.row(p, "Sunset").delete_button.click()
        self.assertIsNone(self.sql("SELECT active_project_id FROM settings")[0][0])
        self.assertEqual(list(photos.iterdir()), [])
        self.assertEqual(p.banner.text(), "No active project — press Make Active on one below.")


class DetailTests(Base):
    ACTIVATE = True

    def test_the_view_shows_counts_cards_and_the_inspector(self):
        a = self.make("Sunset", n_colors=3)
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number = ?", self.numbers(1)[0])
        with database.connection(self.db) as conn:
            P.open_project(conn, a)
            P.save_notes(conn, a, "keep the blues cool")
        self.sql("INSERT INTO shades_exports (start_number, end_number, start_name, end_name, created_at, project_id, steps_count) VALUES ('1-1','1-2','a','b','t',?,20)", a)
        for i, added in enumerate((1, 0), start=1):
            self.sql("INSERT INTO extraction_swatches (project_id, swatch_number, lab_l, lab_a, lab_b, hex_value, family, coverage_pct, nearest_json, added_to_library, created_at) "
                     "VALUES (?, ?, 50, 1, 1, '#808080', 'greys', 5, '[]', ?, 't')", a, i, added)
        p = self.page()
        self.assertTrue(p.show_detail(a))
        self.assertEqual(p.stack.currentIndex(), 1)
        self.assertEqual(p.detail_name.text(), "Sunset")
        self.assertFalse(p.active_badge.isHidden())
        self.assertIn(f"{BRAND} · Acrylic · created ", p.detail_brand.text())
        self.assertEqual({k: v.text() for k, v in p.stats_labels.items()},
                         {"colors": "3", "extracted": "2", "pending": "1", "shades": "1"})
        self.assertEqual(p.color_count.text(), "3 Colors")
        self.assertEqual(len(p.cards), 3)
        self.assertTrue(p.cards_empty.isHidden())
        self.assertEqual(p.inspector["status"].text(), "Active")
        self.assertEqual(p.inspector["colors"].text(), "3 colors")
        self.assertEqual(p.inspector["pending"].text(), "1 pending color")
        self.assertEqual(p.inspector["notes"].text(), "keep the blues cool")
        badges = [c.badge.text() for c in p.cards]
        self.assertEqual(badges.count("Custom mix"), 1)

    def test_an_empty_project_and_a_closed_one(self):
        a = self.make("Sunset")
        self.sql("UPDATE settings SET active_project_id = NULL")
        p = self.page()
        p.show_detail(a)
        self.assertFalse(p.cards_empty.isHidden())
        self.assertTrue(p.active_badge.isHidden())
        self.assertEqual(p.inspector["status"].text(), "Not active")
        self.assertEqual(p.inspector["notes"].text(), "No notes yet.")
        self.assertEqual(p.color_count.text(), "0 Colors")

    def test_a_card_shows_its_numbers_and_match_tier(self):
        a = self.make("Sunset", n_colors=1)
        n = self.numbers(1)[0]
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, target_hex, achieved_hex, delta_e) VALUES (?, 't', '[]', '#000', '#000', 3.4)", n)
        p = self.page()
        p.show_detail(a)
        card = p.cards[0]
        row = self.sql("SELECT name, hex_value FROM colors WHERE number = ?", n)[0]
        self.assertEqual(card.title.text(), f"#{n} — {row[0]}")
        self.assertEqual(card.hex_label.text(), row[1])
        self.assertRegex(card.lab_label.text(), r"^L [\d.]+  a -?[\d.]+  b -?[\d.]+$")
        self.assertEqual(card.delta_label.text(), "Fair match — ΔE 3.4")
        self.assertFalse(card.delta_label.isHidden())
        self.sql("DELETE FROM recipes")
        p.show_detail(a)
        self.assertEqual(p.cards[0].delta_label.text(), "No recipe — ΔE —")

    def test_remove_only_ends_the_membership(self):
        a = self.make("Sunset", n_colors=3)
        n = self.numbers(1)[0]
        colors = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        p = self.page()
        p.show_detail(a)
        next(c for c in p.cards if c.card["number"] == n).remove_button.click()
        self.assertEqual(len(p.cards), 2)
        self.assertEqual(p.stats_labels["colors"].text(), "2")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], colors)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors WHERE color_number = ?", n)[0][0], 0)

    def test_all_projects_returns_to_the_list(self):
        a = self.make("Sunset", n_colors=1)
        p = self.page()
        self.row(p, "Sunset").view_button.click()
        self.assertEqual(p.stack.currentIndex(), 1)
        p.back_button.click()
        self.assertEqual(p.stack.currentIndex(), 0)
        self.assertIsNone(p.detail)
        self.row(p, "Sunset").name_button.click()
        self.assertEqual(p.detail["project"]["id"], a)

    def test_deleting_the_project_being_viewed_returns_to_the_list(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        p.delete_project(a)
        self.assertEqual(p.stack.currentIndex(), 0)
        self.assertEqual(p.rows, [])

    def test_a_project_that_vanished_is_reported_and_refresh_goes_back_to_the_list(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        self.sql("DELETE FROM projects WHERE id = ?", a)
        p.refresh()
        self.assertEqual(p.stack.currentIndex(), 0)
        self.assertFalse(p.show_detail(a))
        self.assertEqual(p.message.text(), P.GONE)

    def test_open_item_hand_off(self):
        a = self.make("Sunset")
        p = self.page()
        p.open_item(a)
        self.assertEqual(p.detail["project"]["id"], a)

    def test_the_cards_use_as_many_columns_as_fit(self):
        a = self.make("Sunset", n_colors=6)
        p = self.page()
        p.show_detail(a)
        p.resize(1500, 800)
        QTest.qWait(10)
        columns = {p.cards_grid.getItemPosition(i)[1] for i in range(p.cards_grid.count())}
        self.assertGreaterEqual(len(columns), 3)
        p.resize(700, 800)
        QTest.qWait(10)
        columns = {p.cards_grid.getItemPosition(i)[1] for i in range(p.cards_grid.count())}
        self.assertLessEqual(len(columns), 2)


class AddColorTests(Base):
    ACTIVATE = True

    def test_the_picker_offers_the_projects_brand_without_members_and_adds_the_choice(self):
        a = self.make("Sunset", n_colors=1)
        member = self.numbers(1)[0]
        p = self.page()
        p.show_detail(a)
        seen = {}

        def fake(dialog):
            seen["choices"] = dialog.choices()
            seen["has_family"] = dialog.family_box is not None
            dialog.chosen = seen["choices"][0]
            return True
        with mock.patch.object(p, "_run_dialog", fake):
            p.add_button.click()
        self.assertTrue(seen["has_family"])
        self.assertNotIn(member, seen["choices"])
        brands = {self.sql("SELECT brand FROM colors WHERE number = ?", n)[0][0] for n in seen["choices"]}
        self.assertEqual(brands, {BRAND})
        self.assertEqual(len(p.cards), 2)
        self.assertEqual(p.stats_labels["colors"].text(), "2")

    def test_the_picker_follows_palette_only_and_ignore_custom(self):
        a = self.make("Sunset")
        n1, n2, n3 = self.numbers(3)
        self.sql("UPDATE colors SET is_basic = 1 WHERE number IN (?, ?)", n1, n2)
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE number = ?", n1)
        self.sql("UPDATE settings SET prediction_pool = 'basic'")
        self.state.ignore_custom_colors = False
        p = self.page()
        p.show_detail(a)
        got = {}
        with mock.patch.object(p, "_run_dialog", lambda d: got.setdefault("c", set(d.choices())) and False):
            p.add_button.click()
        self.assertEqual(got["c"], {n1, n2})
        self.state.ignore_custom_colors = True
        got.clear()
        with mock.patch.object(p, "_run_dialog", lambda d: got.setdefault("c", set(d.choices())) and False):
            p.add_button.click()
        self.assertEqual(got["c"], {n2})

    def test_cancelling_the_picker_adds_nothing(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        with mock.patch.object(p, "_run_dialog", lambda d: False):
            p.add_button.click()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 0)

    def test_a_color_of_another_brand_is_refused_with_the_reason(self):
        a = self.make("Sunset")
        other = self.sql("SELECT number FROM colors WHERE brand != ? LIMIT 1", BRAND)[0][0]
        p = self.page()
        p.show_detail(a)
        p.add_color_number(other)
        self.assertIn("a project can only hold colors from its own brand", p.message.text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 0)
        p.add_color_number(self.numbers(1)[0])
        self.assertEqual(p.message.text(), "", "a good add clears the old message")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 1)


class PickerTests(Base):
    def colors(self):
        return [{"number": "1", "name": "Plain", "brand": "B", "family": "reds", "hex_value": "#FF0000"},
                {"number": "2", "name": "Mixed", "brand": "B", "family": "reds", "hex_value": "#EE0000", "custom": True},
                {"number": "3", "name": "Taken", "brand": "B", "family": "blues", "hex_value": "#0000EE", "extracted": True}]

    def test_without_the_options_it_is_unchanged(self):
        calls = []
        d = ColorPickerDialog(lambda text: calls.append(text) or self.colors(), parent=None)
        self.addCleanup(d.deleteLater)
        self.assertIsNone(d.family_box)
        texts = [d.list.item(i).text() for i in range(d.list.count())]
        self.assertFalse(any("[" in t for t in texts))

    def test_family_filter_and_badges(self):
        calls = []

        def search(text, family):
            calls.append((text, family))
            return [c for c in self.colors() if not family or c["family"] == family]
        d = ColorPickerDialog(search, families=["reds", "blues"], badges=True)
        self.addCleanup(d.deleteLater)
        self.assertEqual(calls[-1], ("", ""))
        self.assertEqual([d.family_box.itemText(i) for i in range(d.family_box.count())], ["All families", "Reds", "Blues"])
        texts = [d.list.item(i).text() for i in range(d.list.count())]
        self.assertTrue(any(t.endswith("[Custom]") for t in texts))
        self.assertTrue(any(t.endswith("[Extracted]") for t in texts))
        d.family_box.setCurrentIndex(d.family_box.findData("blues"))
        self.assertEqual(calls[-1], ("", "blues"))
        self.assertEqual(d.choices(), ["3"])
        d.box.setText("zz")
        self.assertEqual(calls[-1], ("zz", "blues"))


class NotesTests(Base):
    ACTIVATE = True

    def open_notes(self, p):
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or True):
            p.view_notes()
        return shown[0]

    def test_the_dialog_shows_the_saved_notes_and_a_live_word_count(self):
        a = self.make("Sunset")
        with database.connection(self.db) as conn:
            P.save_notes(conn, a, "one two three")
        p = self.page()
        p.show_detail(a)
        d = self.open_notes(p)
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.text.toPlainText(), "one two three")
        self.assertEqual(d.count.text(), "3 / 3000")
        d.text.setPlainText("one two")
        self.assertEqual(d.count.text(), "2 / 3000")

    def test_save_keeps_the_dialog_open_and_updates_the_preview(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        d = self.open_notes(p)
        self.addCleanup(d.deleteLater)
        d.text.setPlainText("mix warm greys")
        d.save_button.click()
        self.assertEqual(d.feedback.text(), "Saved.")
        self.assertEqual(self.sql("SELECT notes FROM projects WHERE id = ?", a), [("mix warm greys",)])
        self.assertEqual(p.inspector["notes"].text(), "mix warm greys")
        d.text.setPlainText("changed")
        self.assertEqual(d.feedback.text(), "", "typing clears the old Saved.")

    def test_closing_saves_what_was_typed(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        d = self.open_notes(p)
        self.addCleanup(d.deleteLater)
        d.text.setPlainText("typed then closed")
        d.close_button.click()
        self.assertEqual(d.result(), 1)
        self.assertEqual(self.sql("SELECT notes FROM projects WHERE id = ?", a), [("typed then closed",)])

    def test_too_many_words_is_refused_and_the_dialog_stays_open(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        d = self.open_notes(p)
        self.addCleanup(d.deleteLater)
        d.text.setPlainText("w " * 3001)
        d.close_button.click()
        self.assertNotEqual(d.result(), 1)
        self.assertIn("3001 words -- notes are capped at 3000", d.feedback.text())
        self.assertEqual(self.sql("SELECT notes FROM projects WHERE id = ?", a), [(None,)])
        d.text.setPlainText("w " * 3000)
        d.close_button.click()
        self.assertEqual(d.result(), 1)

    def test_delete_notes_asks_first(self):
        a = self.make("Sunset")
        with database.connection(self.db) as conn:
            P.save_notes(conn, a, "keep me")
        p = self.page()
        p.show_detail(a)
        d = self.open_notes(p)
        self.addCleanup(d.deleteLater)
        self.answer = False
        d.delete_button.click()
        self.assertEqual(self.sql("SELECT notes FROM projects WHERE id = ?", a), [("keep me",)])
        self.assertEqual(self.confirms[-1][0], "Delete notes")
        self.answer = True
        d.delete_button.click()
        self.assertIsNone(self.sql("SELECT notes FROM projects WHERE id = ?", a)[0][0])
        self.assertEqual(d.text.toPlainText(), "")
        self.assertEqual(p.inspector["notes"].text(), "No notes yet.")
        d.close_button.click()
        self.assertIsNone(self.sql("SELECT notes FROM projects WHERE id = ?", a)[0][0], "closing does not bring them back")

    def test_both_buttons_that_open_notes(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        n = []
        with mock.patch.object(p, "_run_dialog", lambda d: n.append(type(d).__name__) or False):
            p.notes_button.click()
            p.open_notes_button.click()
        self.assertEqual(n, ["NotesDialog", "NotesDialog"])


class ShadesTests(Base):
    def saved(self, pid, start="1-1", end="1-2"):
        self.sql("INSERT INTO shades_exports (start_number, end_number, start_name, end_name, created_at, project_id, steps_count) "
                 "VALUES (?, ?, 'Start', 'End', '2026-01-01T00:00:00', ?, 20)", start, end, pid)
        return self.sql("SELECT MAX(id) FROM shades_exports")[0][0]

    def test_browse_lists_only_this_projects_sets_and_opens_the_reduced_viewer(self):
        a, b = self.make("Sunset"), self.make("Harbor")
        mine, theirs = self.saved(a), self.saved(b, "1-2", "1-3")
        p = self.page()
        p.show_detail(a)
        opened = []

        def fake(dialog):
            if type(dialog).__name__ == "ProjectShadesDialog":
                opened.append([dialog.list.item(i).data(Qt.ItemDataRole.UserRole)["id"] for i in range(dialog.list.count())])
                dialog.list.setCurrentRow(0)
                dialog.choose_current()
                return True
            opened.append(dialog)
            return False
        with mock.patch.object(p, "_run_dialog", fake):
            p.browse_button.click()
        self.assertEqual(opened[0], [mine])
        viewer = opened[1]
        self.addCleanup(viewer.deleteLater)
        self.assertEqual(type(viewer).__name__, "ShadeViewDialog")
        self.assertEqual(viewer.project_id, a)
        self.assertNotEqual(theirs, mine)

    def test_an_empty_browse_says_how_to_save_one(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or False):
            p.browse_button.click()
        d = shown[0]
        self.addCleanup(d.deleteLater)
        self.assertFalse(d.empty.isHidden())
        self.assertIn("Save to Project on the Shades page", d.empty.text())
        self.assertFalse(d.open_button.isEnabled())

    def test_load_project_shades_opens_the_newest_or_says_there_are_none(self):
        a = self.make("Sunset")
        p = self.page()
        p.show_detail(a)
        p.load_shades_button.click()
        self.assertEqual(p.message.text(), "No shades are saved to this project yet.")
        old = self.saved(a, "1-1", "1-2")
        self.sql("UPDATE shades_exports SET created_at = '2025-01-01T00:00:00' WHERE id = ?", old)
        new = self.saved(a, "1-2", "1-3")
        shown = []
        with mock.patch.object(p, "_run_dialog", lambda d: shown.append(d) or False):
            p.load_shades_button.click()
        self.addCleanup(shown[0].deleteLater)
        self.assertEqual(shown[0].entry["id"], new)
        self.assertEqual(p.message.text(), "")

    def test_the_reduced_viewer_unlinks_but_keeps_the_set(self):
        a = self.make("Sunset")
        export = self.saved(a)
        entry = {"id": export, "start_number": "1-1", "end_number": "1-2", "start_name": "Start", "end_name": "End"}
        p = self.page()
        d = ShadeViewDialog(p, entry, p, project_id=a)
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.delete_button.text(), "Remove from Project")
        for b in (d.image_button, d.project_button):
            self.assertTrue(b.isHidden())
        d._confirm = lambda text: False
        d.delete_button.click()
        self.assertEqual(self.sql("SELECT project_id FROM shades_exports WHERE id = ?", export), [(a,)])
        asked = []
        d._confirm = lambda text: asked.append(text) or True
        d.delete_button.click()
        self.assertIn("It stays saved", asked[0])
        self.assertEqual(self.sql("SELECT project_id FROM shades_exports WHERE id = ?", export), [(None,)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports WHERE id = ?", export)[0][0], 1, "the set itself stays")
        self.assertEqual(d.result(), 1)

    def test_removing_a_set_that_moved_on_is_explained(self):
        a, b = self.make("Sunset"), self.make("Harbor")
        export = self.saved(b)
        entry = {"id": export, "start_number": "1-1", "end_number": "1-2", "start_name": "Start", "end_name": "End"}
        p = self.page()
        d = ShadeViewDialog(p, entry, p, project_id=a)
        self.addCleanup(d.deleteLater)
        d._confirm = lambda text: True
        d.delete_button.click()
        self.assertIn("no longer linked to this project", d.feedback.text())
        self.assertNotEqual(d.result(), 1)
        self.assertEqual(self.sql("SELECT project_id FROM shades_exports WHERE id = ?", export), [(b,)])

    def test_the_normal_viewer_is_unchanged(self):
        entry = {"id": 1, "start_number": "1-1", "end_number": "1-2", "start_name": "S", "end_name": "E"}
        page = mock.Mock()
        page.context.db_path = self.db
        d = ShadeViewDialog(page, entry)
        self.addCleanup(d.deleteLater)
        self.assertIsNone(d.project_id)
        self.assertEqual(d.delete_button.text(), "Delete")
        self.assertFalse(d.image_button.isHidden() and d.project_button.isHidden())


class ViewOnlyTests(Base):
    def viewing(self):
        """An inactive project with two colors and notes, shown on screen, while another one is active."""
        a, b = self.make("Active one"), self.make("Looked at", n_colors=2)
        self.sql("UPDATE projects SET notes = 'as it was' WHERE id = ?", b)
        with database.connection(self.db) as conn:
            P.open_project(conn, a)
        p = self.page()
        self.assertTrue(p.show_detail(b))
        return p, a, b

    def test_its_colors_are_shown_with_nothing_to_press(self):
        p, _a, _b = self.viewing()
        self.assertEqual(len(p.cards), 2)
        self.assertFalse(p.view_only.isHidden())
        self.assertFalse(p.add_button.isEnabled())
        self.assertFalse(p.extract_button.isEnabled())
        self.assertTrue(all(c.remove_button.isHidden() for c in p.cards))

    def test_nothing_changes_it_even_when_asked_directly(self):
        p, _a, b = self.viewing()
        p.remove_color(p.cards[0].card["number"])
        p.add_color_number(self.numbers(3)[2])
        self.assertIsNotNone(p.save_notes("changed"))
        self.assertIsNotNone(p.delete_notes())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors WHERE project_id = ?", b), [(2,)])
        self.assertEqual(self.sql("SELECT notes FROM projects WHERE id = ?", b), [("as it was",)])

    def test_its_notes_can_be_read_but_not_written(self):
        p, _a, _b = self.viewing()
        d = NotesDialog(p, p.detail["project"], p)
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.text.toPlainText(), "as it was")
        self.assertTrue(d.text.isReadOnly())
        self.assertTrue(d.save_button.isHidden() and d.delete_button.isHidden())

    def test_the_active_project_can_be_changed(self):
        p, a, _b = self.viewing()
        self.assertTrue(p.show_detail(a))
        self.assertTrue(p.view_only.isHidden())
        self.assertTrue(p.add_button.isEnabled() and p.extract_button.isEnabled())


class RegistrationTests(Base):
    def test_the_main_window_builds_the_real_page(self):
        window = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(window.deleteLater)
        window.show_page("project")
        self.assertIsInstance(window.pages["project"], ProjectsPage)
        a = self.make("Sunset")
        window.navigate("project", id=a)
        self.assertEqual(window.pages["project"].detail["project"]["id"], a)


if __name__ == "__main__":
    unittest.main()
