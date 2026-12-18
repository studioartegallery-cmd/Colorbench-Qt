# rev 1.0
"""Wide-gamut swatches in the Qt pages (step 4t)."""
import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor

from colorbench.core import database, gamut as core_gamut, projects as P
from colorbench.qt import gamut, main as qt_main
from colorbench.qt.color_table import ColorTableModel
from colorbench.qt.compare_page import ComparePage
from colorbench.qt.harmony_page import HarmonyPage
from colorbench.qt.library_page import LibraryPage
from colorbench.qt.mainwindow import MainWindow
from colorbench.qt.mixer_page import set_swatch, swatch
from colorbench.qt.projects_page import ProjectsPage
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


def background(widget):
    return re.search(r"background:\s*(#[0-9A-Fa-f]{6})", widget.styleSheet()).group(1).upper()


class Base(unittest.TestCase):
    def setUp(self):
        gamut.set_mode(None)
        self.addCleanup(gamut.set_mode, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.sql("UPDATE settings SET prediction_pool = 'library', admin_warning_dismissed = 1")
        # a very saturated source Lab on 1-9, so wide and sRGB clearly differ
        self.sql("UPDATE colors SET lab_l = 50, lab_a = 75, lab_b = 55, measured_lab_l = NULL WHERE number = '1-9'")
        self.ctx = AppContext(self.db, AppState())

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall(); c.commit(); return rows

    def row(self, number="1-9"):
        with database.connection(self.db) as conn:
            r = conn.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone()
            return dict(r)

    def wide_of(self, number="1-9", mode="display-p3"):
        return core_gamut.row_wide_hex(self.row(number), mode)


class HolderTests(Base):
    def test_default_is_srgb_and_display_hex_is_the_plain_hex(self):
        self.assertIsNone(gamut.mode())
        self.assertEqual(gamut.display_hex(self.row()), self.row()["hex_value"])

    def test_a_wide_mode_changes_the_hex_of_a_color_with_a_source_lab(self):
        gamut.set_mode("display-p3")
        wide = gamut.display_hex(self.row())
        self.assertEqual(wide, self.wide_of())
        self.assertNotEqual(wide, self.row()["hex_value"])

    def test_reload_reads_the_active_screen_and_survives_a_bad_database(self):
        self.sql("DELETE FROM screens")
        self.sql("INSERT INTO screens (name, gamut_mode, is_active) VALUES ('M', 'a98-rgb', 1)")
        self.assertEqual(gamut.reload(self.db), "a98-rgb")
        self.assertEqual(gamut.mode(), "a98-rgb")
        self.sql("UPDATE screens SET is_active = 0")
        self.assertIsNone(gamut.reload(self.db))
        gamut.set_mode("display-p3")
        self.assertIsNone(gamut.reload(self.db.parent / "missing" / "x.db"))
        self.assertIsNone(gamut.mode())

    def test_wide_function_follows_the_mode(self):
        self.assertIsNone(gamut.wide_function())
        gamut.set_mode("display-p3")
        self.assertEqual(gamut.wide_function()("#336699", 50.0, 10.0, -30.0),
                         core_gamut.wide_hex("#336699", "display-p3", 50.0, 10.0, -30.0))

    def test_set_swatch_prefers_the_wide_value(self):
        f = swatch(20)
        set_swatch(f, "#112233", "#445566")
        self.assertEqual(background(f), "#445566")
        set_swatch(f, "#112233")
        self.assertEqual(background(f), "#112233")
        set_swatch(f, None)
        self.assertEqual(background(f), "#E8E8E8")


class LibraryTests(Base):
    def library(self):
        p = LibraryPage(self.ctx); self.addCleanup(p.deleteLater)
        p.resize(1300, 800); p.refresh()
        return p

    def test_the_inspector_swatch_uses_the_wide_color(self):
        p = self.library()
        p.show_color("1-9")
        self.assertIn(self.row()["hex_value"].upper(), p.inspector.swatch.styleSheet().upper())
        gamut.set_mode("display-p3")
        p.show_color("1-9")
        self.assertIn(self.wide_of().upper(), p.inspector.swatch.styleSheet().upper())

    def test_the_table_paints_with_the_wide_color(self):
        painted = []
        import colorbench.qt.color_table as ct
        original = ct._qcolor
        ct._qcolor = lambda h: (painted.append(h), original(h))[1]
        self.addCleanup(setattr, ct, "_qcolor", original)
        p = self.library(); p.show()
        gamut.set_mode("display-p3")
        painted.clear()
        p.table.viewport().repaint()
        p.grab()
        self.assertIn("1-9", [c["number"] for c in p.table.table_model.colors])
        self.assertIn(self.wide_of(), painted)
        self.assertNotIn(self.row()["hex_value"], painted, "1-9 is drawn wide, not as its sRGB hex")


class HarmonyTests(Base):
    def test_cards_use_the_wide_color_only_when_a_wide_screen_is_active(self):
        p = HarmonyPage(self.ctx); self.addCleanup(p.deleteLater)
        p.resize(1250, 900); p.refresh()
        p.set_origin("1-9"); p.calculate()
        plain = [background(c.findChildren(type(swatch(1)))[0]) for c in p.cards]
        self.assertTrue(plain)
        gamut.set_mode("display-p3")
        p.calculate()
        wide = [background(c.findChildren(type(swatch(1)))[0]) for c in p.cards]
        self.assertEqual(len(wide), len(plain))
        self.assertNotEqual(plain, wide)


class ProjectsTests(Base):
    def test_member_cards_use_the_wide_color(self):
        with database.connection(self.db) as conn:
            pid = P.create(conn, "Wall", "Golden Heavy Body")["id"]
            P.add_color(conn, pid, "1-9")
            P.open_project(conn, pid)
        p = ProjectsPage(self.ctx); self.addCleanup(p.deleteLater)
        p.resize(1200, 800); p.show(); self.addCleanup(p.hide); p.refresh()
        self.assertTrue(p.show_detail(pid))
        self.assertEqual(background(p.cards[0].swatch), self.row()["hex_value"].upper())
        gamut.set_mode("display-p3")
        self.assertTrue(p.show_detail(pid))
        self.assertEqual(background(p.cards[0].swatch), self.wide_of())


class CompareTests(Base):
    def test_a_library_color_is_drawn_wide_and_a_typed_hex_never_is(self):
        p = ComparePage(self.ctx); self.addCleanup(p.deleteLater)
        p.resize(1200, 800); p.refresh()
        gamut.set_mode("display-p3")
        p.set_number(0, "1-9")
        self.assertEqual(background(p.sides[0].swatch), self.wide_of())
        p.sides[1].hex_input.setText("#336699")
        p.sides[1].show_color({"number": None, "name": "Custom hex", "brand": "", "hex_value": "#336699", "munsell": ""})
        self.assertEqual(background(p.sides[1].swatch), "#336699")


    def test_the_split_comparison_is_drawn_wide_too(self):
        p = ComparePage(self.ctx); self.addCleanup(p.deleteLater)
        p.resize(1200, 800); p.refresh()
        gamut.set_mode("display-p3")
        p.set_number(0, "1-9"); p.set_number(1, "1-1")
        self.assertEqual(background(p.split_swatches[0]), self.wide_of("1-9"))
        self.assertEqual(background(p.split_swatches[1]), self.wide_of("1-1") or self.row("1-1")["hex_value"].upper())


class WindowTests(Base):
    def test_showing_a_page_reloads_the_active_screens_gamut(self):
        self.sql("DELETE FROM screens")
        self.sql("INSERT INTO screens (name, gamut_mode, is_active) VALUES ('M', 'display-p3', 1)")
        w = MainWindow(self.db, version="t", admin_enabled=False); self.addCleanup(w.deleteLater)
        w.show_page("library")
        self.assertEqual(gamut.mode(), "display-p3")
        self.sql("UPDATE screens SET gamut_mode = 'srgb'")
        w.show_page("search")
        self.assertIsNone(gamut.mode())


if __name__ == "__main__":
    unittest.main()
