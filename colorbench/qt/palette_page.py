# rev 1.4
"""
colorbench/qt/palette_page.py

The Palette page: your working set of colors for the current Medium and Brand
(chosen on the Library), in three columns by origin -- Regular (manufacturer),
Custom (your mixes) and Extracted (from images) -- with the capacity cap from
Settings, adding manufacturer colors by hand, and removing (un-flagging only:
the color stays in the library).
"""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QMessageBox, QProgressBar,
    QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from colorbench.qt import panels
from colorbench.core import color_edit, database, library, palette
from colorbench.qt.color_dialog import ColorDialog
from colorbench.qt.color_actions import ColorActions
from colorbench.qt.color_inspector import ColorInspector
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.qt.color_table import ColorTableView

NOTES = {
    "Regular": "Manufacturer colors you chose",
    "Custom": "Automatically added ColorBench mixes",
    "Extracted": "Automatically added from image extraction",
}
SHOWN_COLUMNS = (0, 2)            # swatch, name (number and hex are its second line)


class PalettePage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.medium = ""
        self.brand = ""
        self.maximum = 0
        self.visible_by_origin = {o: [] for o in palette.ORIGINS}
        self._selecting = False

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 8)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("Palette")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        sub = QLabel("Manufacturer colors you own, plus ColorBench-created working colors")
        sub.setEnabled(False)
        self.context_label = QLabel()
        titles.addWidget(title)
        titles.addWidget(sub)
        titles.addWidget(self.context_label)
        head.addLayout(titles, 1)
        self.pill = QLabel()
        pf = self.pill.font(); pf.setBold(True); self.pill.setFont(pf)
        self.pill.setFrameShape(QFrame.Shape.StyledPanel)
        self.pill.setContentsMargins(10, 4, 10, 4)
        head.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)

        self.ignore_custom = QCheckBox("Ignore Custom Colors")
        self.ignore_custom.setChecked(context.state.ignore_custom_colors)
        root.addWidget(self.ignore_custom)

        split = QSplitter(Qt.Orientation.Horizontal)
        columns = QWidget()
        cols = QHBoxLayout(columns)
        cols.setContentsMargins(0, 0, 0, 0)
        self.tables, self.count_labels, self.empty_labels = {}, {}, {}
        self.add_button = QPushButton("+ Add New")
        for origin in palette.ORIGINS:
            col = QVBoxLayout()
            top = QHBoxLayout()
            name = QLabel(origin)
            nf = name.font(); nf.setBold(True); nf.setPointSizeF(nf.pointSizeF() + 1); name.setFont(nf)
            top.addWidget(name)
            top.addStretch(1)
            if origin == "Regular":
                top.addWidget(self.add_button)
            count = QLabel()
            self.count_labels[origin] = count
            top.addWidget(count)
            note = QLabel(NOTES[origin])
            note.setEnabled(False)
            table = ColorTableView(subline="meta")
            table.setObjectName(f"paletteTable{origin}")
            for c in range(table.table_model.columnCount()):
                table.setColumnHidden(c, c not in SHOWN_COLUMNS)
            table.horizontalHeader().hide()
            table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            table.customContextMenuRequested.connect(lambda pos, t=table: self._context_menu(t, pos))
            table.selectionModel().selectionChanged.connect(lambda *_a, o=origin: self._on_selection(o))
            empty = QLabel(f"No {origin.lower()} colors in the Palette for this Medium and Brand yet.")
            empty.setWordWrap(True)
            empty.setEnabled(False)
            empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            self.tables[origin], self.empty_labels[origin] = table, empty
            col.addLayout(top)
            col.addWidget(note)
            col.addWidget(table, 1)
            col.addWidget(empty, 1)        # takes the table's room while the column is empty
            cols.addWidget(panels.boxed(col), 1)
        split.addWidget(columns)

        side = QWidget()
        side_l = QVBoxLayout(side)
        side_l.setContentsMargins(0, 0, 0, 0)
        stats = panels.mark(QFrame())
        grid = QGridLayout(stats)
        self.stat_labels = {}
        for i, (key, label) in enumerate((("visible", "Visible Colors"), ("max", "Maximum Basic Colors"),
                                          ("regular", "Regular"), ("generated", "Custom + Extracted"))):
            cap = QLabel(label); cap.setEnabled(False)
            val = QLabel("0"); vf = val.font(); vf.setBold(True); vf.setPointSizeF(vf.pointSizeF() + 2); val.setFont(vf)
            grid.addWidget(cap, (i // 2) * 2 + 1, i % 2)
            grid.addWidget(val, (i // 2) * 2 + 2, i % 2)
            self.stat_labels[key] = val
        grid.addWidget(QLabel("PALETTE INSPECTOR"), 0, 0, 1, 2)
        side_l.addWidget(stats)
        self.inspector = ColorInspector()
        self.inspector.setMaximumWidth(16777215)
        self.remove_button = self.inspector.add_action("Remove from Palette", self.remove_selected)
        self.edit_button = self.inspector.add_action("Edit Color…", self.edit_selected)
        self.library_button = self.inspector.add_action("Show in Library", self.show_in_library)
        self.card_button = self.inspector.add_action(
            "View Color Card", self.view_card, lambda c: c.get("recipe_count"),
            "A Color Card is available after a physical mix has been recorded.")
        self.actions = ColorActions(self, self.inspector, lambda: self.inspector.color)
        side_l.addWidget(self.inspector, 1)
        cap_box = panels.mark(QFrame())
        cap_l = QVBoxLayout(cap_box)
        self.capacity_copy = QLabel()
        self.capacity_bar = QProgressBar()
        self.capacity_bar.setTextVisible(False)
        self.capacity_bar.setRange(0, 100)
        self.capacity_remaining = QLabel()
        ro = QLabel("Maximum is controlled in Settings and is read-only here.")
        ro.setEnabled(False); ro.setWordWrap(True)
        for w in (QLabel("PALETTE CAPACITY"), self.capacity_copy, self.capacity_bar, self.capacity_remaining, ro):
            cap_l.addWidget(w)
        side_l.addWidget(cap_box)
        side.setMinimumWidth(300)
        side.setMaximumWidth(380)
        split.addWidget(side)
        split.setStretchFactor(0, 1)
        split.setSizes([900, 340])
        root.addWidget(split, 1)
        self.note_label = QLabel()
        self.note_label.setEnabled(False)
        root.addWidget(self.note_label)

        self.add_button.clicked.connect(self.add_new)
        self.ignore_custom.toggled.connect(self._on_ignore_toggled)
        context.state.ignore_custom_colors_changed.connect(self._on_state_ignore_changed)

    # ----- loading ------------------------------------------------------------
    def refresh(self):
        keep = self.selected_number()
        try:
            with database.connection(self.context.db_path) as conn:
                pal = palette.load_palette(conn)
                self.maximum = palette.read_max(conn)
                index = library.LibraryIndex.build(library.load_colors(conn))
                context = library.working_context(conn, index)
        except sqlite3.Error as exc:
            self.note_label.setText(f"The Palette could not be read: {exc}")
            return
        self.medium, self.brand = context
        shown = palette.in_context(pal, self.medium, self.brand)
        self.visible_by_origin = palette.split_by_origin(shown)
        self._selecting = True
        try:
            for origin, table in self.tables.items():
                rows = self.visible_by_origin[origin]
                table.table_model.set_colors(rows)
                table.setVisible(bool(rows))
                self.empty_labels[origin].setVisible(not rows)
                n = len(rows)
                self.count_labels[origin].setText(f"{n} COLOR{'' if n == 1 else 'S'}")
        finally:
            self._selecting = False
        self._update_summary(len(shown))
        if not (keep and self.select_number(keep)):
            self.inspector.clear()
            self._set_actions(False)

    def _update_summary(self, visible):
        cap = palette.capacity(visible, self.maximum)
        self.context_label.setText(f"Working in: {self.medium} · {self.brand} · change on Library")
        self.pill.setText(f"{visible} / {self.maximum} COLORS")
        regular = len(self.visible_by_origin["Regular"])
        self.stat_labels["visible"].setText(str(visible))
        self.stat_labels["max"].setText(str(self.maximum))
        self.stat_labels["regular"].setText(str(regular))
        self.stat_labels["generated"].setText(str(visible - regular))
        self.capacity_copy.setText(f"{visible} of {self.maximum} colors of this brand and medium.")
        self.capacity_bar.setValue(cap["percent"])
        self.capacity_remaining.setText("Palette is at capacity" if cap["at_limit"] else f"{cap['remaining']} place{'' if cap['remaining'] == 1 else 's'} available")
        self.add_button.setEnabled(not cap["at_limit"])
        self.add_button.setToolTip("This brand is at its configured maximum; remove one to add another."
                                   if cap["at_limit"] else "Add a manufacturer color")
        self.note_label.setText(f"{visible} of {self.maximum} {self.medium} colors in the Palette"
                                + (" -- remove one to add another." if cap["at_limit"] else "."))

    # ----- selection ------------------------------------------------------------
    def selected_number(self):
        for table in self.tables.values():
            n = table.selected_number()
            if n:
                return n
        return None

    def select_number(self, number):
        for origin, table in self.tables.items():
            if table.table_model.row_of(number) >= 0:
                return table.select_number(number)
        return False

    def _on_selection(self, origin):
        if self._selecting:
            return
        number = self.tables[origin].selected_number()
        if number is None:
            if self.selected_number() is None:
                self.inspector.clear()
                self._set_actions(False)
            return
        self._selecting = True
        try:
            for o, table in self.tables.items():
                if o != origin:
                    table.clearSelection()
        finally:
            self._selecting = False
        color = next(c for c in self.visible_by_origin[origin] if c["number"] == number)
        self.inspector.show_color(color)
        self._set_actions(True)

    def _set_actions(self, on):
        for b in (self.remove_button, self.edit_button, self.library_button):
            b.setEnabled(on)

    # ----- seams for tests ---------------------------------------------------------
    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _message(self, title, text):
        QMessageBox.information(self, title, text)

    # ----- actions ------------------------------------------------------------------
    def add_new(self):
        def search(text):
            with database.connection(self.context.db_path) as conn:
                return palette.addable(conn, self.medium, self.brand, text)
        dialog = ColorPickerDialog(
            search, title="Add to Palette",
            prompt=f"Manufacturer colors of {self.medium} · {self.brand} that are not in the Palette yet.",
            confirm_text="Add to Palette", parent=self)
        if not self._run_dialog(dialog) or not dialog.chosen:
            return
        self.add_number(dialog.chosen)

    def add_number(self, number):
        try:
            with database.connection(self.context.db_path) as conn:
                status = palette.add_to_palette(conn, number)
        except sqlite3.Error as exc:
            self._message("Could not add", str(exc))
            return None
        if status == palette.FULL:
            self._message("Palette is full",
                          f"This brand is at its configured maximum of {self.maximum} colors. Remove one to add another.")
        elif status == palette.MISSING:
            self._message("Color not found", "That color no longer exists.")
        self.refresh()
        if status in (palette.ADDED, palette.ALREADY):
            self.select_number(number)
        return status

    def remove_selected(self):
        number = self.selected_number()
        if number is None:
            return
        try:
            with database.connection(self.context.db_path) as conn:
                palette.remove_from_palette(conn, number)
        except sqlite3.Error as exc:
            self._message("Could not remove", str(exc))
            return
        self.refresh()

    def edit_selected(self):
        number = self.selected_number()
        if number is None:
            return
        try:
            dialog = ColorDialog(self.context, number, parent=self)
        except color_edit.NotFound:
            self._message("Color not found", "That color no longer exists.")
            self.refresh()
            return
        if self._run_dialog(dialog) and dialog.saved_number:
            self.refresh()
            self.select_number(dialog.saved_number)

    def view_card(self):
        color = self.inspector.color
        if color and color.get("recipe_count") and self.context.navigator:
            self.context.navigator("card", number=color["number"], return_to="palette")

    def show_in_library(self):
        number = self.selected_number()
        if number is not None and self.context.navigator:
            self.context.navigator("library", number=number)

    def _context_menu(self, table, pos):
        index = table.indexAt(pos)
        if not index.isValid():
            return
        table.selectRow(index.row())
        menu = QMenu(self)
        menu.addAction("Remove from Palette", self.remove_selected)
        menu.addAction("Edit Color…", self.edit_selected)
        menu.addAction("Show in Library", self.show_in_library)
        menu.addAction("Open swatch view", self.actions.swatch_view)
        menu.addAction("Show Image Position", self.actions.image_position)
        menu.addAction("Save to Project", self.actions.save_to_project)
        menu.addAction("Compare as Color 1", lambda: self.actions.compare_slot(1))
        menu.addAction("Compare as Color 2", lambda: self.actions.compare_slot(2))
        menu.addAction("Reset compare", self.actions.reset_compare)
        menu.addAction("Copy hex", self.inspector.copy_button.click)
        menu.exec(table.viewport().mapToGlobal(pos))

    # ----- shared flag -----------------------------------------------------------------
    def _on_ignore_toggled(self, checked):
        self.context.state.ignore_custom_colors = checked

    def _on_state_ignore_changed(self, value):
        if self.ignore_custom.isChecked() != value:
            self.ignore_custom.setChecked(value)

