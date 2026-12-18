# rev 1.1
"""
colorbench/qt/search_page.py

The Search page: one box searches the whole app -- Library, Custom and
Extracted colors, Recipes, Shades and Projects (or one area of them), within the
working Brand: choose another on the Library to search it. Enter or
the Search button runs it; opening a result (double-click or Enter) takes you to
the color on the Library, or to the Project or saved Shades it belongs to.
A term starting with # searches hex values only.
"""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from colorbench.core import database, library, search

AREA_LABELS = {"all": "All", "library": "Library", "custom": "Custom", "extracted": "Extracted",
               "recipes": "Recipes", "shades": "Shades", "projects": "Projects"}
TARGET_ROLE = Qt.ItemDataRole.UserRole


def _icon(hex_value):
    pix = QPixmap(26, 26)
    if hex_value:
        pix.fill(QColor(hex_value))
    else:
        pix.fill(Qt.GlobalColor.transparent)
    return QIcon(pix)


class SearchPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 8)
        title = QLabel("Search")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        sub = QLabel("Search colors, recipes, shades and projects. Start with # to search hex values.")
        sub.setEnabled(False)
        root.addWidget(title)
        root.addWidget(sub)
        self.context_label = QLabel("")
        root.addWidget(self.context_label)
        self.working = (None, None)          # the (medium, brand) being searched
        bar = QHBoxLayout()
        self.box = QLineEdit()
        self.box.setPlaceholderText("Search ColorBench…")
        self.box.setClearButtonEnabled(True)
        self.area = QComboBox()
        for key, label in AREA_LABELS.items():
            self.area.addItem(label, key)
        self.button = QPushButton("Search")
        bar.addWidget(self.box, 1)
        bar.addWidget(self.area)
        bar.addWidget(self.button)
        root.addLayout(bar)
        self.message = QLabel("")
        self.message.setEnabled(False)
        root.addWidget(self.message)
        self.results = QListWidget()
        self.results.setIconSize(self.results.iconSize() * 1.4)
        root.addWidget(self.results, 1)
        self.last = {}

        self.button.clicked.connect(self.run)
        self.box.returnPressed.connect(self.run)
        self.results.itemActivated.connect(self._activate)
        self.results.itemDoubleClicked.connect(self._activate)

    def refresh(self):
        before = self.working
        self._read_context()
        if self.working != before and self.last:      # results of the other brand must not stay on screen
            self.run()
        self.box.setFocus()

    def _read_context(self):
        try:
            with database.connection(self.context.db_path) as conn:
                self.working = library.read_context(conn)
        except sqlite3.Error:
            return
        medium, brand = self.working
        self.context_label.setText(f"Searching: {medium} · {brand}   |   change on Library" if brand else "")

    def area_key(self):
        return self.area.currentData()

    def run(self):
        term = self.box.text().strip()
        self.results.clear()
        self.last = {}
        if not term:
            self.message.setText("Type something to search.")
            return
        self._read_context()
        try:
            with database.connection(self.context.db_path) as conn:
                medium, brand = self.working
                self.last = search.run_search(conn, term, self.area_key(), medium=medium, brand=brand)
        except sqlite3.Error as exc:
            self.message.setText(f"Could not search: {exc}")
            return
        total = sum(len(v) for v in self.last.values())
        self.message.setText("No results." if total == 0 else f"{total} result{'' if total == 1 else 's'}.")
        single = self.area_key() != "all"
        for cat in search.CATEGORIES:
            rows = self.last.get(cat) or []
            if not rows:
                continue
            if not single:
                head = QListWidgetItem(AREA_LABELS[cat])
                head.setFlags(Qt.ItemFlag.NoItemFlags)
                hf = head.font(); hf.setBold(True); head.setFont(hf)
                self.results.addItem(head)
            for r in rows:
                text = r["label"] + (f"\n{r['subtitle']}" if r["subtitle"] else "")
                item = QListWidgetItem(_icon(r["hex"]), text)
                item.setData(TARGET_ROLE, r["target"])
                self.results.addItem(item)
        for i in range(self.results.count()):
            if self.results.item(i).data(TARGET_ROLE) is not None:
                self.results.setCurrentRow(i)
                break

    def result_labels(self):
        return [self.results.item(i).text().split("\n")[0] for i in range(self.results.count())
                if self.results.item(i).data(TARGET_ROLE) is not None]

    def _activate(self, item):
        target = item.data(TARGET_ROLE)
        if target is None or not self.context.navigator:
            return
        if target["page"] == "library":
            self.context.navigator("library", number=target["number"])
        else:
            self.context.navigator(target["page"], id=target["id"])
