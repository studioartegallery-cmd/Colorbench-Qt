# rev 1.5
"""
colorbench/qt/library_page.py

The Library page (step 4a: browse, filter, sort, inspect). Medium and Brand
are the remembered working context; Family and the search box are transient
(Reset clears only those). Adding, editing and deleting colors, and the actions
that need other pages (compare, project, card), arrive in the next sub-steps.
"""

import sqlite3

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
    QSplitter, QStackedLayout, QVBoxLayout, QWidget,
)

from colorbench.core import color_edit, colors as core_colors, database, library
from colorbench.qt.color_dialog import ColorDialog
from colorbench.qt.color_actions import ColorActions
from colorbench.qt.color_inspector import ColorInspector
from colorbench.qt.color_table import SORT_KEY_BY_COLUMN, ColorTableView


class LibraryPage(QWidget):
    color_selected = Signal(str)

    def __init__(self, context):
        super().__init__()
        self.context = context
        self.all_colors = []
        self.index = library.LibraryIndex()
        self.medium = ""
        self.brand = ""
        self.sort_key = "number"
        self.sort_desc = False
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 8)

        bar = QHBoxLayout()
        self.medium_combo = QComboBox()
        self.brand_combo = QComboBox()
        self.family_combo = QComboBox()
        for combo, tip in ((self.medium_combo, "Medium"), (self.brand_combo, "Brand"), (self.family_combo, "Family")):
            combo.setToolTip(tip)
            combo.setAccessibleName(tip)
            combo.setMinimumWidth(150)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, number, pigment, hex…")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search colors")
        self.new_button = QPushButton("New Color…")
        self.reset_button = QPushButton("Reset")
        self.reset_button.setToolTip("Clear the search and Family. Medium and Brand are your working context and stay.")
        bar.addWidget(self.medium_combo)
        bar.addWidget(self.brand_combo)
        bar.addWidget(self.family_combo)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.reset_button)
        bar.addWidget(self.new_button)
        root.addLayout(bar)

        toolbar = QHBoxLayout()
        self.ignore_custom = QCheckBox("Ignore Custom Colors")
        self.ignore_custom.setChecked(context.state.ignore_custom_colors)
        note = QLabel("Shared working-context setting · Mixer / Shades / Projects / Prediction")
        note.setEnabled(False)
        toolbar.addWidget(self.ignore_custom)
        toolbar.addStretch(1)
        toolbar.addWidget(note)
        root.addLayout(toolbar)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        holder = QWidget()
        self.stack = QStackedLayout(holder)
        self.table = ColorTableView()
        self.message = QLabel()
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setEnabled(False)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.message)
        left_layout.addWidget(holder, 1)
        foot = QHBoxLayout()
        self.count_label = QLabel()
        self.top_button = QPushButton("Go to Top")
        self.bottom_button = QPushButton("Go to Bottom")
        foot.addWidget(self.count_label, 1)
        foot.addWidget(self.top_button)
        foot.addWidget(self.bottom_button)
        left_layout.addLayout(foot)
        self.inspector = ColorInspector()
        self.edit_button = self.inspector.add_action("Edit Color…", self.edit_selected)
        self.delete_button = self.inspector.add_action("Delete…", self.delete_selected)
        self.card_button = self.inspector.add_action(
            "View Color Card", self.view_card, lambda c: c.get("recipe_count"),
            "A Color Card is available after a physical mix has been recorded.")
        self.actions = ColorActions(self, self.inspector, self.selected_color)
        split.addWidget(left)
        split.addWidget(self.inspector)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([900, 320])
        root.addWidget(split, 1)

        self.medium_combo.currentTextChanged.connect(self._on_medium_changed)
        self.brand_combo.currentTextChanged.connect(self._on_brand_changed)
        self.family_combo.currentTextChanged.connect(lambda _t: self._apply())
        self.search.textChanged.connect(lambda _t: self._apply())
        self.reset_button.clicked.connect(self.reset_filters)
        self.new_button.clicked.connect(self.new_color)
        self.top_button.clicked.connect(self.go_to_top)
        self.bottom_button.clicked.connect(self.go_to_bottom)
        self.table.activated.connect(lambda _index: self.edit_selected())
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.ignore_custom.toggled.connect(self._on_ignore_toggled)
        context.state.ignore_custom_colors_changed.connect(self._on_state_ignore_changed)
        self.table.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._on_selection())

    # ----- loading -----------------------------------------------------
    def refresh(self):
        """Re-read the database (called each time the page is shown)."""
        keep = self.table.selected_number()
        try:
            with database.connection(self.context.db_path) as conn:
                self.all_colors = library.load_colors(conn)
                index = library.LibraryIndex.build(self.all_colors)
                context = library.working_context(conn, index)
        except sqlite3.Error as exc:
            self.all_colors = []
            self.table.table_model.set_colors([])
            self.inspector.clear()
            self.message.setText(f"The library could not be read.\n{exc}")
            self.stack.setCurrentIndex(1)
            self.count_label.setText("")
            self._enable_jumps(False)
            return
        self.index = index
        self._loading = True
        try:
            self.medium, self.brand = context
            mediums, brands = self.index.mediums, self.index.brands_for(self.medium)
            if self.medium and self.medium not in mediums:          # the working brand has no colors left
                mediums = sorted(mediums + [self.medium])
            if self.brand and self.brand not in brands:
                brands = sorted(brands + [self.brand])
            self._fill(self.medium_combo, mediums, self.medium)
            self._fill(self.brand_combo, brands, self.brand)
            family = self.family_combo.currentText() or library.ALL_FAMILIES
            families = [library.ALL_FAMILIES] + self.index.families
            self._fill(self.family_combo, families, family if family in families else library.ALL_FAMILIES)
        finally:
            self._loading = False
        self._apply(select=keep, save=False)

    @staticmethod
    def _fill(combo, items, current):
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(items)
        if current in items:
            combo.setCurrentText(current)
        combo.blockSignals(False)

    # ----- filtering ---------------------------------------------------
    def _apply(self, select=None, save=True):
        if self._loading:
            return
        keep = select if select is not None else self.table.selected_number()
        self.medium = self.medium_combo.currentText()
        self.brand = self.brand_combo.currentText()
        if save:
            self._save_context()
        shown = library.filter_colors(self.all_colors, self.medium, self.brand,
                                      self.family_combo.currentText() or library.ALL_FAMILIES,
                                      self.search.text())
        shown = library.sort_colors(shown, self.sort_key, self.sort_desc)
        self.table.table_model.set_colors(shown)
        self.table.horizontalHeader().setSortIndicator(
            next((c for c, k in SORT_KEY_BY_COLUMN.items() if k == self.sort_key), 1),
            Qt.SortOrder.DescendingOrder if self.sort_desc else Qt.SortOrder.AscendingOrder)
        if not self.all_colors:
            self.message.setText("The library is empty. Add a color with New Color.")
        elif not shown:
            self.message.setText("No colors match the current filters.")
        self.stack.setCurrentIndex(0 if shown else 1)
        self.count_label.setText(f"Showing {len(shown)} of {len(self.all_colors)} colors")
        self._enable_jumps(bool(shown))
        if shown:
            if not (keep and self.table.select_number(keep)):
                self.table.selectRow(0)
        else:
            self.inspector.clear()

    def _save_context(self):
        try:
            with database.connection(self.context.db_path) as conn:
                library.save_context(conn, self.medium, self.brand)
        except Exception:
            pass   # a failed remember must never stop browsing

    def _on_medium_changed(self, medium):
        if self._loading or not medium:
            return
        brands = self.index.brands_for(medium)
        previous = self.brand_combo.currentText()
        self._fill(self.brand_combo, brands, previous if previous in brands else (brands[0] if brands else ""))
        self._apply()

    def _on_brand_changed(self, _brand):
        self._apply()

    def reset_filters(self):
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.family_combo.blockSignals(True)
        self.family_combo.setCurrentText(library.ALL_FAMILIES)
        self.family_combo.blockSignals(False)
        self._apply()

    # ----- sorting / selection ----------------------------------------
    def go_to_top(self):
        self._go_to_row(0)

    def go_to_bottom(self):
        self._go_to_row(self.table.table_model.rowCount() - 1)

    def _go_to_row(self, row):
        """Select the row, so the inspector follows, and scroll it into view."""
        if not 0 <= row < self.table.table_model.rowCount():
            return
        self.table.selectRow(row)
        self.table.scrollTo(self.table.table_model.index(row, 0), QAbstractItemView.ScrollHint.EnsureVisible)
        self.table.setFocus()

    def _enable_jumps(self, on):
        self.top_button.setEnabled(on)
        self.bottom_button.setEnabled(on)

    def _on_header_clicked(self, column):
        key = SORT_KEY_BY_COLUMN.get(column)
        if key is None:
            return
        if key == self.sort_key:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key, self.sort_desc = key, False
        self._apply()

    def _on_selection(self):
        number = self.table.selected_number()
        if number is None:
            self.inspector.clear()
            return
        color = next(c for c in self.table.table_model.colors if c["number"] == number)
        self.inspector.show_color(color)
        self.color_selected.emit(number)

    def selected_color(self):
        return self.inspector.color

    def view_card(self):
        color = self.inspector.color
        if color and color.get("recipe_count") and self.context.navigator:
            self.context.navigator("card", number=color["number"])

    # ----- shared flag -------------------------------------------------
    def _on_ignore_toggled(self, checked):
        self.context.state.ignore_custom_colors = checked

    def _on_state_ignore_changed(self, value):
        if self.ignore_custom.isChecked() != value:
            self.ignore_custom.setChecked(value)

    # ----- add / edit / delete ----------------------------------------------
    def _run_dialog(self, dialog):
        """Seam for tests: show a dialog and say whether it was accepted."""
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _confirm(self, title, text, detail=""):
        box = QMessageBox(QMessageBox.Icon.Warning, title, text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, self)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if detail:
            box.setInformativeText(detail)
        return box.exec() == QMessageBox.StandardButton.Yes

    def show_color(self, number):
        """Make `number` visible and selected, clearing the transient filters (a
        search or Family could be hiding it). A color of another Medium or Brand
        is not shown: only the person changes those."""
        row = next((c for c in self.all_colors if c["number"] == number), None)
        if row is None or row["medium_effective"] != self.medium_combo.currentText() \
                or (row.get("brand") or "") != self.brand_combo.currentText():
            return False
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.family_combo.blockSignals(True)
        self.family_combo.setCurrentText(library.ALL_FAMILIES)
        self.family_combo.blockSignals(False)
        self._apply(select=number)
        return self.table.selected_number() == number

    def new_color(self):
        dialog = ColorDialog(self.context, None, default_brand=self.brand, default_medium=self.medium, parent=self)
        if self._run_dialog(dialog) and dialog.saved_number:
            self.refresh()
            self.show_color(dialog.saved_number)

    def edit_selected(self):
        number = self.table.selected_number()
        if number is None:
            return
        try:
            dialog = ColorDialog(self.context, number, parent=self)
        except color_edit.NotFound:
            QMessageBox.information(self, "Color not found", "That color no longer exists.")
            self.refresh()
            return
        if self._run_dialog(dialog) and dialog.saved_number:
            self.refresh()
            if not self.show_color(dialog.saved_number):
                self._say_moved(dialog.saved_number)

    def _say_moved(self, number):
        row = next((c for c in self.all_colors if c["number"] == number), None)
        if row is not None:
            self._tell("Saved", f"{row['name']} is now under {row.get('brand') or 'no brand'} · {row['medium_effective']}. "
                                f"Choose that on the Library to see it.")

    def _tell(self, title, text):
        QMessageBox.information(self, title, text)

    def delete_selected(self):
        color = self.inspector.color
        if color is None:
            return
        number = color["number"]
        with database.connection(self.context.db_path) as conn:
            places = core_colors.uses_of(conn, [number]).get(str(number))
            counts = core_colors.dependents_of(conn, [number])
        if places:
            self._say_in_use(color, places)
            return
        removed, kept = core_colors.describe_dependents(counts)
        detail = ""
        if removed:
            detail += "This also removes:\n  • " + "\n  • ".join(removed)
        if kept:
            detail += ("\n\n" if detail else "") + "Kept:\n  • " + "\n  • ".join(kept)
        if not self._confirm("Delete color", f"Delete {color['name']} ({number}) from the library?", detail):
            return
        position = self.table.currentIndex().row()
        try:
            with database.connection(self.context.db_path) as conn:
                color_edit.delete_color(conn, number)
        except color_edit.NotFound:
            pass
        except color_edit.InUse as exc:
            self._say_in_use(color, exc.places)
            return
        except sqlite3.Error as exc:
            QMessageBox.warning(self, "Could not delete", str(exc))
            return
        self.refresh()
        rows = self.table.table_model.rowCount()
        if rows:
            self.table.selectRow(min(position, rows - 1))

    def _say_in_use(self, color, places):
        self._tell("Cannot delete", f"{color['name']} (#{color['number']}) is in use, so it cannot be deleted. "
                                    f"It is in:\n{core_colors.describe_uses(places)}\n\nTake it out of these first.")

    def _context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        self.table.selectRow(index.row())
        menu = QMenu(self)
        menu.addAction("Edit Color…", self.edit_selected)
        menu.addAction("Open swatch view", self.actions.swatch_view)
        menu.addAction("Show Image Position", self.actions.image_position)
        menu.addAction("Save to Project", self.actions.save_to_project)
        menu.addAction("Compare as Color 1", lambda: self.actions.compare_slot(1))
        menu.addAction("Compare as Color 2", lambda: self.actions.compare_slot(2))
        menu.addAction("Reset compare", self.actions.reset_compare)
        menu.addAction("Copy hex", self.inspector.copy_button.click)
        menu.addSeparator()
        menu.addAction("Delete…", self.delete_selected)
        menu.exec(self.table.viewport().mapToGlobal(pos))
