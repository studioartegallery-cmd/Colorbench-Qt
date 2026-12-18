# rev 1.1
"""
colorbench/qt/color_picker.py

A searchable, family-grouped list for choosing one color from a given list.
Used by the Palette's "Add New"; Mixer and Prediction use it for their own
pickers. The caller decides which colors are offered and filters them again
with `search(text)` (so the same query rules, not a second copy, apply).
rev 1.1: optional `families` adds a family filter (then `search(text, family)` is called, "" = all)
and optional `badges` marks Custom / Extracted colors, as the Projects page's Add Color does.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout,
)

NUMBER_ROLE = Qt.ItemDataRole.UserRole


def swatch_icon(hex_value, size=22):
    pix = QPixmap(size, size)
    pix.fill(QColor(hex_value or "#808080"))
    return QIcon(pix)


class ColorPickerDialog(QDialog):
    def __init__(self, search, title="Choose a color", prompt="", confirm_text="Choose", parent=None,
                 families=None, badges=False):
        """`search(text)` returns the colors (dicts with number, name, brand, family,
        hex_value) to list, already ordered by family. With `families` (a list of names) the
        dialog also has a family filter and calls `search(text, family)`."""
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(520, 560)
        self._search = search
        self._badges = badges
        self.chosen = None
        layout = QVBoxLayout(self)
        if prompt:
            layout.addWidget(QLabel(prompt))
        self.family_box = None
        if families is not None:
            self.family_box = QComboBox()
            self.family_box.addItem("All families", "")
            for name in families:
                self.family_box.addItem(name.capitalize(), name)
            layout.addWidget(self.family_box)
        self.box = QLineEdit()
        self.box.setPlaceholderText("Search by name, number, or brand…")
        self.box.setClearButtonEnabled(True)
        layout.addWidget(self.box)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        self.empty = QLabel("No colors match.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setEnabled(False)
        layout.addWidget(self.empty)
        buttons = QDialogButtonBox()
        self.ok_button = buttons.addButton(confirm_text, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept_choice)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.box.textChanged.connect(lambda _t: self.reload())
        if self.family_box is not None:
            self.family_box.currentIndexChanged.connect(lambda _i: self.reload())
        self.list.itemDoubleClicked.connect(self._choose_item)
        self.list.currentItemChanged.connect(lambda *_: self._update_ok())
        self.reload()
        self.box.setFocus()

    def reload(self):
        if self.family_box is not None:
            colors = self._search(self.box.text(), self.family_box.currentData())
        else:
            colors = self._search(self.box.text())
        self.list.clear()
        family = None
        for c in colors:
            fam = c.get("family") or "uncategorized"
            if fam != family:
                family = fam
                head = QListWidgetItem(fam.capitalize())
                head.setFlags(Qt.ItemFlag.NoItemFlags)
                f = head.font(); f.setBold(True); head.setFont(f)
                self.list.addItem(head)
            brand = f" ({c['brand']})" if c.get("brand") else ""
            badge = ""
            if self._badges:
                badge = "  [Custom]" if c.get("custom") else "  [Extracted]" if c.get("extracted") else ""
            item = QListWidgetItem(swatch_icon(c.get("hex_value")), f"#{c['number']} — {c['name']}{brand}{badge}")
            item.setData(NUMBER_ROLE, c["number"])
            self.list.addItem(item)
        self.empty.setVisible(not colors)
        self.list.setVisible(bool(colors))
        self._first_choice()
        self._update_ok()

    def _first_choice(self):
        for i in range(self.list.count()):
            if self.list.item(i).data(NUMBER_ROLE) is not None:
                self.list.setCurrentRow(i)
                return

    def _update_ok(self):
        item = self.list.currentItem()
        self.ok_button.setEnabled(item is not None and item.data(NUMBER_ROLE) is not None)

    def choices(self):
        return [self.list.item(i).data(NUMBER_ROLE) for i in range(self.list.count())
                if self.list.item(i).data(NUMBER_ROLE) is not None]

    def accept_choice(self):
        self._choose_item(self.list.currentItem())

    def _choose_item(self, item):
        if item is None or item.data(NUMBER_ROLE) is None:
            return
        self.chosen = item.data(NUMBER_ROLE)
        self.accept()
