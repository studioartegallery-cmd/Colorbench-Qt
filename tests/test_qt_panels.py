# rev 1.0
"""The borders around the parts of a page. Runs headless (QT_QPA_PLATFORM=offscreen)."""
import os
import unittest
from contextlib import closing
import sqlite3

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from colorbench.qt import panels
from colorbench.qt.mainwindow import MainWindow
from test_qt_palette import Base, setUpModule, tearDownModule  # noqa: F401  (the module fixtures)


class PanelTests(Base):
    def palette(self):
        w = MainWindow(self.db, admin_enabled=False)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(1280, 800)
        w.show()
        w.show_page("palette")
        QApplication.processEvents()
        return w, w.pages["palette"]

    def test_each_column_has_a_visible_border_in_light_and_dark(self):
        w, page = self.palette()
        for theme in ("light", "dark"):
            w.set_theme(theme)
            QApplication.processEvents()
            box = page.tables["Custom"].parentWidget()
            self.assertTrue(box.property("panel"), "the column is not a box")
            image = box.grab().toImage()
            edge = image.pixelColor(0, image.height() // 2)
            inside = image.pixelColor(4, image.height() - 6)
            self.assertEqual(edge.name(), panels.line_color(QApplication.instance().palette()), theme)
            self.assertGreater(abs(edge.lightness() - inside.lightness()), 30, theme)

    def test_an_empty_column_keeps_its_text_at_the_top(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE colors SET is_custom_mix = 0")
            conn.commit()
        _, page = self.palette()
        box = page.empty_labels["Custom"].parentWidget()
        top = page.empty_labels["Custom"].mapTo(box, QPoint(0, 0)).y()
        self.assertLess(top, 90)
        self.assertGreater(box.height(), 400)


class LineColorTests(unittest.TestCase):
    def test_the_line_sits_between_the_window_and_the_text(self):
        from PySide6.QtGui import QPalette
        for window, text in (("#252529", "#e4e4e8"), ("#f4f4f6", "#1e1e22")):
            p = QPalette()
            p.setColor(QPalette.ColorRole.Window, QColor(window))
            p.setColor(QPalette.ColorRole.WindowText, QColor(text))
            values = sorted(QColor(c).lightness() for c in (window, text))
            self.assertTrue(values[0] < QColor(panels.line_color(p)).lightness() < values[1])
