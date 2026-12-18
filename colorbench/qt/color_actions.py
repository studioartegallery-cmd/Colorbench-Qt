# rev 1.1
"""
colorbench/qt/color_actions.py

The actions a selected color offers in the Library and the Palette (Qt migration step 4s): Open swatch view (with Copy Hex,
Show Measured / Show Electronic and Save Image), Image Position, Save to Project, and Quick Compare (Compare · 1,
Compare · 2, Reset Compare). One controller, `ColorActions`, adds the buttons to a page's inspector and does the work, so
the two pages behave identically.
"""

import sqlite3
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from colorbench.core import color_actions as core, compare, database, projects
from colorbench.qt.color_inspector import hex_to_rgb_tuple
from colorbench.qt.mixer_page import set_swatch, swatch
from color_guess import hex_to_lab

TOAST_MS = 2600
DE_BAR_MAX = 20            # the same scale as the Compare page's bar


def _bold(label, extra=0):
    f = label.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + extra); label.setFont(f)
    return label


class SwatchViewDialog(QDialog):
    """A color large: its swatch, RGB, Lab and hex, and (once measured) a toggle to the measured value."""

    def __init__(self, record, parent=None):
        super().__init__(parent)
        self.record = record
        self.showing_measured = False
        self.saved_path = None
        self.setWindowTitle(record["name"])
        layout = QVBoxLayout(self)
        self.capture = QWidget()                       # what Save Image takes a picture of (no buttons)
        cl = QVBoxLayout(self.capture)
        title = QHBoxLayout()
        self.name_label = _bold(QLabel(record["name"]), 4)
        self.brand_label = QLabel(record["brand"] or "")
        title.addWidget(self.name_label); title.addWidget(self.brand_label); title.addStretch(1)
        cl.addLayout(title)
        self.swatch = swatch(260)
        self.swatch.setMinimumSize(420, 220)
        cl.addWidget(self.swatch)
        self.caption = QLabel("")
        cl.addWidget(self.caption)
        self.measured_block = QWidget()
        ml = QHBoxLayout(self.measured_block)
        ml.setContentsMargins(0, 0, 0, 0)
        self.measured_swatch = swatch(48)
        ml.addWidget(self.measured_swatch)
        info = QVBoxLayout()
        info.addWidget(QLabel("Measured"))
        self.measured_hex = QLabel("")
        self.measured_date = QLabel("")
        info.addWidget(self.measured_hex); info.addWidget(self.measured_date)
        ml.addLayout(info); ml.addStretch(1)
        cl.addWidget(self.measured_block)
        grid = QGridLayout()
        self.rgb_label, self.lab_label, self.hex_label, self.created_label = QLabel(), QLabel(), QLabel(), QLabel()
        for i, (name, w) in enumerate((("RGB", self.rgb_label), ("L*a*b*", self.lab_label), ("Hex", self.hex_label),
                                       ("Created", self.created_label))):
            grid.addWidget(QLabel(name), i, 0)
            grid.addWidget(w, i, 1)
        cl.addLayout(grid)
        layout.addWidget(self.capture)
        row = QHBoxLayout()
        self.copy_button = QPushButton("Copy Hex")
        self.toggle_button = QPushButton("Show Measured")
        self.save_button = QPushButton("Save Image")
        self.close_button = QPushButton("Close")
        for b in (self.copy_button, self.toggle_button, self.save_button):
            row.addWidget(b)
        self.feedback = QLabel("")
        row.addWidget(self.feedback, 1); row.addWidget(self.close_button)
        layout.addLayout(row)
        self.measured_block.setVisible(bool(record["measured_hex"]))
        self.toggle_button.setVisible(bool(record["measured_hex"]))
        if record["measured_hex"]:
            set_swatch(self.measured_swatch, record["measured_hex"])
            self.measured_hex.setText(record["measured_hex"])
            self.measured_date.setText("Verified " + (record["verified_at"].split("T")[0] if record["verified_at"] else ""))
        self.created_label.setText(_when(record["created_at"]))
        self.copy_button.clicked.connect(self.copy_hex)
        self.toggle_button.clicked.connect(self.toggle)
        self.save_button.clicked.connect(self.save_image)
        self.close_button.clicked.connect(self.accept)
        self.render()

    def shown_hex(self):
        r = self.record
        return r["measured_hex"] if self.showing_measured and r["measured_hex"] else (r["hex_value"] or "#808080")

    def render(self):
        hex_value = self.shown_hex()
        r, g, b = hex_to_rgb_tuple(hex_value)
        L, a, bb = hex_to_lab(hex_value)
        set_swatch(self.swatch, hex_value)
        self.rgb_label.setText(f"{r}, {g}, {b}")
        self.lab_label.setText(f"{L:.1f}, {a:.1f}, {bb:.1f}")
        self.hex_label.setText(hex_value)
        self.caption.setText(f"Showing {'Measured' if self.showing_measured and self.record['measured_hex'] else 'Electronic'}: {hex_value}")
        self.toggle_button.setText("Show Electronic" if self.showing_measured else "Show Measured")

    def toggle(self):
        self.showing_measured = not self.showing_measured
        self.render()

    def copy_hex(self):
        QGuiApplication.clipboard().setText(self.hex_label.text())
        self.feedback.setText("Copied")
        QTimer.singleShot(1500, lambda: self.feedback.setText("") if self.feedback.text() == "Copied" else None)

    def save_image(self):
        """A picture of the view as it is (without its buttons) in the swatches folder, replacing any earlier one."""
        folder = self.swatches_dir
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / core.swatch_filename(self.record["number"], self.record["name"])
            if not self.capture.grab().save(str(path), "PNG"):
                raise OSError("the image could not be written")
        except OSError as exc:
            self.feedback.setText(f"Could not save the image -- {exc}")
            return
        self.saved_path = path
        self.feedback.setText(f"Saved as {path.name}")

    swatches_dir = Path(".")


def _when(value):
    if not value:
        return ""
    from colorbench.qt.color_inspector import format_when
    return format_when(value) or ""


class PositionDialog(QDialog):
    def __init__(self, data=None, error=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Show Image Position")
        layout = QVBoxLayout(self)
        self.title_label = _bold(QLabel(data["family"] if data else "Show Image Position"), 4)
        self.subtitle = QLabel(f"{data['medium']} — lightest to darkest" if data else "")
        layout.addWidget(self.title_label); layout.addWidget(self.subtitle)
        self.empty = QLabel("")
        layout.addWidget(self.empty)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        self.selected_row = None
        if error:
            self.empty.setText(error)
            self.list.hide()
        elif not data["colors"]:
            self.empty.setText("No colors found in this family.")
            self.list.hide()
        else:
            self.empty.hide()
            for i, c in enumerate(data["colors"]):
                brand = f" ({c['brand']})" if c["brand"] else ""
                item = QListWidgetItem(f"#{c['number']} {c['name']}{brand}    L {c['lightness']}")
                from PySide6.QtGui import QColor, QPixmap, QIcon
                pix = QPixmap(18, 18); pix.fill(QColor(c["hex"]))
                item.setIcon(QIcon(pix))
                if c["number"] == data["selected_number"]:
                    f = item.font(); f.setBold(True); item.setFont(f)
                    self.selected_row = i
                self.list.addItem(item)
            if self.selected_row is not None:
                self.list.setCurrentRow(self.selected_row)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.accept)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignRight)
        self.resize(480, 520)


class QuickCompareDialog(QDialog):
    """Two colors side by side with their ΔE. Closing it clears both Quick Compare slots (the caller does that)."""

    def __init__(self, slot1, slot2, result, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compare colors")
        layout = QVBoxLayout(self)
        layout.addWidget(_bold(QLabel("Compare colors"), 3))
        row = QHBoxLayout()
        self.swatches, self.munsell = [], []
        for caption, slot, key in (("Color 1", slot1, "color1"), ("Color 2", slot2, "color2")):
            col = QVBoxLayout()
            box = swatch(120)
            set_swatch(box, slot["hex"])
            self.swatches.append(box)
            col.addWidget(box)
            col.addWidget(QLabel(caption))
            m = QLabel(result[key]["munsell"] or "No Munsell for this reading")
            self.munsell.append(m)
            col.addWidget(m)
            row.addLayout(col)
        layout.addLayout(row)
        layout.addWidget(QLabel("ΔE 2000   ·   D65 | 10°"))
        self.de_label = _bold(QLabel(f"{result['delta_e']:.2f}"), 8)
        layout.addWidget(self.de_label)
        self.de_dot_percent = max(0.0, min(100.0, result["delta_e"] / DE_BAR_MAX * 100))
        grid = QGridLayout()
        for c, h in enumerate(("", "Color 1", "Color 2", "Δ")):
            grid.addWidget(_bold(QLabel(h)), 0, c)
        self.cells = {}
        for r, k in enumerate(("L", "a", "b"), start=1):
            v1, v2 = result["color1"][k], result["color2"][k]
            for c, text in enumerate((k, str(v1), str(v2), f"{abs(v1 - v2):.2f}")):
                label = QLabel(text)
                grid.addWidget(label, r, c)
                self.cells[(k, c)] = label
        layout.addLayout(grid)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.accept)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignRight)


class ColorActions:
    """Adds the shared actions to a page's ColorInspector and runs them. `page` provides context (db path, navigator) and,
    through `inspector.message`, a place for short notices."""

    def __init__(self, page, inspector, color_of):
        self.page = page
        self.inspector = inspector
        self.color_of = color_of              # () -> the selected color's dict, or None
        self.db_path = page.context.db_path
        self.swatches_dir = Path(self.db_path).parent / "swatches"
        self.dialogs = []
        self.timer = QTimer(inspector)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: inspector.message.setText(""))
        has = lambda c: True
        self.view_button = inspector.add_action("Open swatch view", self.swatch_view, has)
        self.project_button = inspector.add_action("Save to Project", self.save_to_project, has)
        self.position_button = inspector.add_action("Image Position", self.image_position, has)
        self.compare1_button = inspector.add_action("Compare · 1", lambda: self.compare_slot(1), has)
        self.compare2_button = inspector.add_action("Compare · 2", lambda: self.compare_slot(2), has)
        self.reset_button = inspector.add_action("Reset Compare", self.reset_compare)

    # ----- helpers ---------------------------------------------------------------------------------------------
    def toast(self, text):
        self.inspector.message.setText(text)
        self.timer.start(TOAST_MS)

    def number(self):
        color = self.color_of()
        return color["number"] if color else None

    def _db(self):
        return database.connection(self.db_path)

    # ----- the actions -----------------------------------------------------------------------------------------
    def swatch_view(self, number=None):
        number = number or self.number()
        if number is None:
            return
        try:
            with self._db() as conn:
                record = core.view_record(conn, number)
        except core.ActionError as exc:
            self.toast(str(exc))
            return
        dialog = SwatchViewDialog(record, self.page)
        dialog.swatches_dir = self.swatches_dir
        self.dialogs.append(dialog)
        self._run_dialog(dialog)
        dialog.deleteLater()

    def image_position(self, number=None):
        number = number or self.number()
        if number is None:
            return
        try:
            with self._db() as conn:
                data, error = core.family_position(conn, number), None
        except core.ActionError as exc:
            data, error = None, str(exc)
        dialog = PositionDialog(data, error, self.page)
        self.dialogs.append(dialog)
        self._run_dialog(dialog)
        dialog.deleteLater()

    def save_to_project(self, number=None):
        number = number or self.number()
        if number is None:
            return
        try:
            with self._db() as conn:
                data = core.project_choices(conn, number)
        except core.ActionError as exc:
            self.toast(str(exc))
            return
        active = next((p for p in data["projects"] if p["is_open"]), None)
        if active is None:
            self.toast("No active project -- press Make Active on the Projects page first.")
        elif active["already_in"]:
            self.toast(f"Already in {active['name']}.")
        else:
            self._add_to_project(number, active["id"], active["name"])

    def _add_to_project(self, number, project_id, name):
        try:
            with self._db() as conn:
                result = projects.add_color(conn, project_id, number)
        except (projects.ProjectError, sqlite3.Error) as exc:
            self.toast(str(exc) or "Could not save to that project.")
            return
        self.toast(f"Saved to {name}." if result["added"] else f"Already in {name}.")

    def compare_slot(self, slot, number=None):
        number = number or self.number()
        if number is None:
            return
        try:
            with self._db() as conn:
                slots, both = compare.set_slot(conn, slot, number)
                result = compare.compare_colors(slots["slot1"]["hex"], slots["slot2"]["hex"]) if both else None
        except (compare.CompareError, ValueError, sqlite3.Error) as exc:
            self.toast(str(exc) or "Could not set that slot.")
            return
        if not both:
            self.toast(f"Set as Color {slot}.")
            return
        dialog = QuickCompareDialog(slots["slot1"], slots["slot2"], result, self.page)
        self.dialogs.append(dialog)
        self._run_dialog(dialog)
        dialog.deleteLater()
        self._reset()                      # closing it, either way, starts the next pick fresh

    def reset_compare(self):
        self._reset()
        self.toast("Compare reset.")

    def _reset(self):
        with self._db() as conn:
            compare.reset_slots(conn)

    # ----- seam ----------------------------------------------------------------------------------------------------
    def _run_dialog(self, dialog):
        return self.page._run_dialog(dialog)
