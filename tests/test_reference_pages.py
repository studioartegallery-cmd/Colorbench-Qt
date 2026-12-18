"""The Web Colors and Ridgway pages and their tables."""
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from colorbench.core import reference_colors
from colorbench.qt.mainwindow import PER_BRAND_PAGES
from colorbench.qt.reference_page import MIN_WIDTH, SWATCH
from test_qt_munsell import PageCase


def one(groups, name):
    return next(ref for group in groups for ref in group.refs if ref.name == name)


class TableTests(unittest.TestCase):
    def test_web_colors(self):
        groups = reference_colors.web_colors()
        self.assertEqual(sum(len(g.refs) for g in groups), 143)
        self.assertEqual(one(groups, "Rebecca Purple").hex, "#663399")
        self.assertEqual((one(groups, "Green").hex, one(groups, "Green (X11)").hex), ("#008000", "#00FF00"))
        self.assertEqual([r.name for r in reference_colors.search(groups, "slate grey")][0], "Slate Gray")

    def test_ridgway_has_the_books_plates_and_names(self):
        groups = reference_colors.ridgway()
        refs = [ref for g in groups for ref in g.refs]
        self.assertEqual((len(groups), len(refs), len({r.name for r in refs})), (53, 1117, 1115))
        self.assertTrue(all(len(g.columns) == 3 for g in groups))
        self.assertTrue(all(len(c) == 7 for g in groups[:52] for c in g.columns))
        self.assertNotEqual(one(groups, "Neutral Gray").hex, one(groups, "White").hex)
        self.assertTrue(groups[0].title.startswith("Plate I  ·  hues 1, 3, 5"))
        self.assertEqual(reference_colors.roman(48), "XLVIII")


class ReferencePageTests(PageCase):
    def open(self, key):
        self.window.navigate(key)
        self.app.processEvents()
        return self.window.pages[key]

    def test_both_keep_a_screen_for_each_brand(self):
        for key in ("web_colors", "ridgway"):
            self.assertIn(key, self.window.keys())
            self.assertIn(key, PER_BRAND_PAGES)
            self.assertIn("Golden Heavy Body", self.open(key).context_label.text())

    def test_click_then_find_mix_searches_in_prediction(self):
        for key, note in (("web_colors", "Web color"), ("ridgway", "Ridgway")):
            page = self.open(key)
            self.assertFalse(page.find_button.isEnabled())
            ref = page.grid.places()[(0, 0)]
            self.assertGreaterEqual(page.grid.cell_width(), MIN_WIDTH)
            QTest.mouseClick(page.grid, Qt.MouseButton.LeftButton, pos=page.grid.rect_of(ref).center().toPoint())
            self.assertEqual((page.ref, page.name_label.text()), (ref, ref.name))
            page.find_button.click()
            prediction = self.prediction()
            self.assertEqual(prediction.hex_input.text(), ref.hex)
            self.assertEqual(prediction.source_label.text(), f"Target: {note} {ref.name}")
            self.assertTrue(prediction.ingredients)

    def test_plates_and_finding_by_name(self):
        page = self.open("ridgway")
        page.previous_button.click()
        self.assertTrue(page.group_box.currentText().startswith("Plate LIII"), "the plates run in a circle")
        page.next_button.click()
        self.assertTrue(page.group_box.currentText().startswith("Plate I "))
        self.assertGreater(page.grid.rect_of(page.grid.places()[(6, 2)]).height(), SWATCH)
        page.find_input.setText("absinthe")
        self.assertEqual([r.name for r in page.grid.refs], ["Absinthe Green"])
        QTest.keyClick(page.grid, Qt.Key.Key_Right)
        QTest.keyClick(page.grid, Qt.Key.Key_Return)
        self.assertEqual(self.prediction().source_label.text(), "Target: Ridgway Absinthe Green")
        page = self.open("ridgway")
        page.find_input.setText("no such name")
        self.assertIn("No name", page.find_message.text())
        page.step(1)
        self.assertEqual(page.find_input.text(), "")


if __name__ == "__main__":
    unittest.main()
