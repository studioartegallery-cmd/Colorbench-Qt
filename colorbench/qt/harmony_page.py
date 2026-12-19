# rev 1.5
"""
colorbench/qt/harmony_page.py

The Harmony page: choose an origin color, a scheme (complementary, split-complementary,
analogous, triadic, tetradic, rectangle, monochromatic) and a hue wheel (pure Lab hue or
Munsell), press Calculate, and see the theoretical color at each target angle with the
nearest real paints of the same brand. A theoretical color can be added to the library
(or straight to the open project).
"""

import math
import sqlite3

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget, QCheckBox,
)

from colorbench.core import palette as core_palette
from colorbench.core import database, harmony, library, projects as core_projects, settings as core_settings
from colorbench.qt import gamut, panels
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.qt.mixer_page import set_swatch, swatch


class RelationshipWheel(QWidget):
    """The origin and each target as marked points on a hue circle."""

    def __init__(self):
        super().__init__()
        self.points = []            # [{"angle", "hex", "origin"}]
        self.setMinimumSize(190, 190)

    def set_result(self, result):
        origin = result["origin"]
        pts = [{"angle": origin["hue"], "hex": origin["hex"], "origin": True}]
        for t in result["targets"]:
            if abs(float(t["angle"]) - float(origin["hue"])) <= .01:
                continue
            theo = t.get("theoretical")
            card = theo if theo and "tint" not in theo else origin
            pts.append({"angle": t["angle"], "hex": card["hex"], "origin": False})
        self.points = pts
        self.update()

    def marker_position(self, angle, rect):
        """Where a hue angle sits on the circle (0° at the top, increasing clockwise)."""
        rad = math.radians(float(angle) - 90)
        r = min(rect.width(), rect.height()) / 2 * 0.86
        return QPointF(rect.center().x() + r * math.cos(rad), rect.center().y() + r * math.sin(rad))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        p.setPen(QPen(QColor("#999999"), 1))
        r = min(rect.width(), rect.height()) / 2 * 0.86
        p.drawEllipse(rect.center(), r, r)
        origin = self.marker_position(self.points[0]["angle"], rect) if self.points else None
        for pt in self.points[1:]:
            p.setPen(QPen(QColor("#bbbbbb"), 1, Qt.PenStyle.DashLine))
            p.drawLine(rect.center(), self.marker_position(pt["angle"], rect))
        for pt in self.points:
            pos = self.marker_position(pt["angle"], rect)
            p.setPen(QPen(QColor("#222222" if pt["origin"] else "#777777"), 3 if pt["origin"] else 1))
            p.setBrush(QColor(pt["hex"]))
            p.drawEllipse(pos, 11 if pt["origin"] else 9, 11 if pt["origin"] else 9)
        p.end()


class ResultCard(QFrame):
    """One color of the result: a real paint or a theoretical one."""

    def __init__(self, page, card, label=None):
        super().__init__()
        self.card = card
        self.theoretical = label is not None
        panels.mark(self)
        row = QHBoxLayout(self)
        sw = swatch(56)
        set_swatch(sw, card["hex"], card.get("wide"))
        row.addWidget(sw)
        col = QVBoxLayout()
        title = label if self.theoretical else f"#{card['number']} — {card['name']}"
        self.title = QLabel(title)
        f = self.title.font(); f.setBold(True); self.title.setFont(f)
        badge = "  [Custom mix]" if card.get("custom") else "  [Extracted]" if card.get("extracted") else ""
        self.title.setText(title + badge)
        self.hex_label = QLabel(f"{card['hex']}   {card['munsell'] or 'no Munsell for this reading'}")
        lab = card["lab"]
        self.lab_label = QLabel(f"L {lab['L']}  a {lab['a']}  b {lab['b']}")
        self.lab_label.setEnabled(False)
        for w in (self.title, self.hex_label, self.lab_label):
            col.addWidget(w)
        buttons = QHBoxLayout()
        self.buttons = {}
        if self.theoretical:
            self.buttons["library"] = QPushButton("Add to Library…")
            self.buttons["project"] = QPushButton("Add to Project")
            self.buttons["library"].clicked.connect(lambda: page.add_to_library(card["hex"]))
            self.buttons["project"].clicked.connect(lambda: page.add_to_project(card["hex"]))
        else:
            self.buttons["show"] = QPushButton("Show in Library")
            self.buttons["show"].clicked.connect(lambda: page.show_in_library(card["number"]))
        for b in self.buttons.values():
            buttons.addWidget(b)
        buttons.addStretch(1)
        col.addLayout(buttons)
        row.addLayout(col, 1)


class TheoreticalDialog(QDialog):
    """Name and family for a theoretical color about to join the library."""

    def __init__(self, hex_value, brand, families, project_name, save, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add to library")
        self._save = save
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        sw = swatch(60); set_swatch(sw, hex_value)
        top.addWidget(sw)
        top.addWidget(QLabel(f"{hex_value}\nBrand: {brand}"), 1)
        layout.addLayout(top)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Leave blank to auto-name")
        self.family = QComboBox()
        self.family.addItem("Auto", "")
        for fam in families:
            self.family.addItem(fam.capitalize(), fam)
        form.addRow("Name", self.name)
        form.addRow("Family", self.family)
        layout.addLayout(form)
        self.to_project = QCheckBox(f"Also save to {project_name}") if project_name else None
        if self.to_project:
            layout.addWidget(self.to_project)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #c0392b;")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        self.ok_button = buttons.addButton("Add to library", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return {"name": self.name.text().strip(), "family": self.family.currentData() or "",
                "to_project": bool(self.to_project and self.to_project.isChecked())}

    def accept(self):
        """Save; a refusal is shown here and the dialog stays open so the name can be changed."""
        message = self._save(self.values())
        if message:
            self.error.setText(message)
            return
        super().accept()


class HarmonyPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.medium, self.brand, self.basic_only = "Acrylic", "", False
        self.project = None
        self.families = []
        self.origin = None          # {"number", "name", "hex_value"}
        self.hue_mode = "pure"
        self.result = None
        self.cards = []

        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        left = QVBoxLayout()
        title = QLabel("Harmony")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        left.addWidget(title)
        self.context_label = QLabel()
        self.context_label.setWordWrap(True)
        left.addWidget(self.context_label)

        origin_box = QGroupBox("Origin color")
        ol = QHBoxLayout(origin_box)
        self.origin_swatch = swatch(48)
        info = QVBoxLayout()
        self.origin_name = QLabel("No color selected")
        nf = self.origin_name.font(); nf.setBold(True); self.origin_name.setFont(nf)
        self.origin_meta = QLabel("Choose an origin to begin")
        self.origin_meta.setEnabled(False)
        info.addWidget(self.origin_name); info.addWidget(self.origin_meta)
        self.choose_button = QPushButton("Choose color")
        ol.addWidget(self.origin_swatch); ol.addLayout(info, 1); ol.addWidget(self.choose_button)
        left.addWidget(origin_box)

        scheme_box = QGroupBox("Scheme")
        sl = QVBoxLayout(scheme_box)
        self.scheme = QComboBox()
        for key in harmony.SCHEMES:
            self.scheme.addItem(harmony.SCHEME_LABELS[key], key)
        self.scheme_note = QLabel()
        self.scheme_note.setWordWrap(True)
        self.scheme_note.setEnabled(False)
        sl.addWidget(self.scheme); sl.addWidget(self.scheme_note)
        left.addWidget(scheme_box)

        self.mono_box = QGroupBox("Tint / shade %")
        ml = QVBoxLayout(self.mono_box)
        self.mono_percent = QSpinBox()
        self.mono_percent.setRange(1, 99)
        self.mono_percent.setValue(harmony.HARMONY_MONO_DEFAULT_PERCENT)
        ml.addWidget(self.mono_percent)
        note = QLabel("How far toward white (tint) / black (shade) the theoretical pair is calculated, in Lab. "
                      "Monochromatic only.")
        note.setWordWrap(True); note.setEnabled(False)
        ml.addWidget(note)
        left.addWidget(self.mono_box)

        hue_box = QGroupBox("Hue mode")
        hl = QVBoxLayout(hue_box)
        row = QHBoxLayout()
        self.pure_button, self.munsell_button = QPushButton("Pure hue"), QPushButton("Munsell")
        for b in (self.pure_button, self.munsell_button):
            b.setCheckable(True)
            row.addWidget(b)
        self.pure_button.setChecked(True)
        group = QButtonGroup(self)
        group.setExclusive(True)
        group.addButton(self.pure_button); group.addButton(self.munsell_button)
        hl.addLayout(row)
        note = QLabel("Pure hue uses the same Lab-based wheel the mud detector already reads. Munsell uses the real "
                      "Munsell hue circle; colors outside its renotation coverage are left out.")
        note.setWordWrap(True); note.setEnabled(False)
        hl.addWidget(note)
        left.addWidget(hue_box)
        self.calculate_button = QPushButton("Calculate")
        self.calculate_button.setEnabled(False)
        left.addWidget(self.calculate_button)
        left.addStretch(1)
        left_holder = QWidget(); left_holder.setLayout(left); left_holder.setFixedWidth(330)
        outer.addWidget(left_holder)

        right = QVBoxLayout()
        self.empty_note = QLabel("Choose an origin color, then press Calculate to see its harmony matches.")
        self.empty_note.setEnabled(False)
        right.addWidget(self.empty_note)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #c0392b;")
        self.error.setWordWrap(True)
        right.addWidget(self.error)
        self.readout = QWidget()
        rl = QVBoxLayout(self.readout)
        rl.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.readout_swatch = swatch(40)
        self.readout_text = QLabel("")
        head.addWidget(self.readout_swatch); head.addWidget(self.readout_text, 1)
        rl.addLayout(head)
        self.pool_note = QLabel("")
        self.pool_note.setEnabled(False)
        self.pool_note.setWordWrap(True)
        rl.addWidget(self.pool_note)
        self.wheel = RelationshipWheel()
        self.relationship = QLabel("")
        rl.addWidget(self.relationship)
        rl.addWidget(self.wheel, 0, Qt.AlignmentFlag.AlignLeft)
        self.groups = QVBoxLayout()
        rl.addLayout(self.groups)
        self.readout.hide()
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget(); hv = QVBoxLayout(holder); hv.addWidget(self.readout); hv.addStretch(1)
        scroll.setWidget(holder)
        right.addWidget(scroll, 1)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        right.addWidget(self.message)
        outer.addWidget(panels.boxed(right), 1)

        self.choose_button.clicked.connect(self.choose)
        self.scheme.currentIndexChanged.connect(self._scheme_changed)
        self.pure_button.clicked.connect(lambda: self.set_hue_mode("pure"))
        self.munsell_button.clicked.connect(lambda: self.set_hue_mode("munsell"))
        self.calculate_button.clicked.connect(self.calculate)
        self._scheme_changed()

    # ----- loading -----------------------------------------------------------------------------------------
    def refresh(self):
        try:
            with database.connection(self.context.db_path) as conn:
                s = core_settings.get_settings(conn)
                index = library.LibraryIndex.build(library.load_colors(conn))
                self.medium, self.brand = library.working_context(conn, index)
                self.families = [f["name"] for f in core_settings.families(conn)]
                self.project = core_projects.active_project(conn)
                pool = core_palette.pool_label(conn, s["prediction_pool"], self.brand, palette_name="Basic set only")
            self.basic_only = s["prediction_pool"] == "basic"
        except sqlite3.Error as exc:
            self.error.setText(f"Could not read the database: {exc}")
            return
        self.context_label.setText(f"Working in: {self.brand}\nSearching: {pool}")

    def show_color(self, number):
        """Navigation hand-off: use this color as the origin."""
        self.set_origin(number)

    # ----- origin / options --------------------------------------------------------------------------------------------
    def choose(self):
        def search(text):
            try:
                with database.connection(self.context.db_path) as conn:
                    return harmony.origin_choices(conn, self.brand, self.basic_only, "", text)
            except sqlite3.Error:
                return []
        dialog = ColorPickerDialog(search, title="Choose an origin color", confirm_text="Use this color", parent=self)
        if self._run_dialog(dialog) and dialog.chosen:
            self.set_origin(dialog.chosen)

    def set_origin(self, number):
        try:
            with database.connection(self.context.db_path) as conn:
                row = conn.execute("SELECT number, name, brand, hex_value FROM colors WHERE number = ?", (number,)).fetchone()
        except sqlite3.Error:
            return
        if row is None:
            return
        self.origin = {"number": row["number"], "name": row["name"], "hex_value": row["hex_value"]}
        set_swatch(self.origin_swatch, row["hex_value"])
        self.origin_name.setText(row["name"])
        self.origin_meta.setText(f"#{row['number']} · {row['hex_value']}")
        self.calculate_button.setEnabled(True)
        self._clear_result()
        self.empty_note.setText("Press Calculate to see harmony matches for this color.")
        self.empty_note.show()

    def _scheme_changed(self):
        key = self.scheme.currentData()
        self.scheme_note.setText(harmony.SCHEME_NOTES[key])
        self.mono_box.setVisible(key == "monochromatic")

    def set_hue_mode(self, mode):
        self.hue_mode = mode
        self.pure_button.setChecked(mode == "pure")
        self.munsell_button.setChecked(mode == "munsell")

    # ----- calculating -------------------------------------------------------------------------------------------------------
    def _clear_result(self):
        self.result = None
        self.cards = []
        self.readout.hide()
        self.error.setText("")
        self.message.setText("")
        while self.groups.count():
            item = self.groups.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide(); w.setParent(None); w.deleteLater()

    def calculate(self):
        if self.origin is None:
            return
        self._clear_result()
        self.empty_note.hide()
        scheme = self.scheme.currentData()
        try:
            with database.connection(self.context.db_path) as conn:
                result = harmony.compute(conn, self.origin["number"], scheme, self.hue_mode, self.basic_only,
                                         float(self.mono_percent.value()) if scheme == "monochromatic" else None,
                                         wide=gamut.wide_function())
        except harmony.HarmonyError as exc:
            self.error.setText(str(exc))
            return
        except sqlite3.Error as exc:
            self.error.setText(f"Could not read the database: {exc}")
            return
        self.result = result
        self._show(result)

    def _group(self, title, angle_text, theoretical, theo_label, matches, unavailable=None, empty=None):
        box = QGroupBox(f"{title}    {angle_text}")
        lay = QVBoxLayout(box)
        if theoretical:
            card = ResultCard(self, theoretical, theo_label)
            lay.addWidget(card); self.cards.append(card)
        else:
            lay.addWidget(self._note(unavailable or "No theoretical color (outside Munsell renotation coverage)"))
        if not matches:
            lay.addWidget(self._note(empty or "No valid real matches found in this pool"))
        for m in matches:
            card = ResultCard(self, m)
            lay.addWidget(card); self.cards.append(card)
        self.groups.addWidget(box)
        return box

    @staticmethod
    def _note(text):
        label = QLabel(text)
        label.setEnabled(False)
        label.setWordWrap(True)
        return label

    def _show(self, d):
        o = d["origin"]
        set_swatch(self.readout_swatch, o["hex"])
        self.readout_text.setText(f"#{o['number']} — {o['name']}   {o['hex']}   {o['munsell'] or 'No Munsell for this reading'}"
                                  f"   hue {o['hue']}°")
        mode = "Munsell" if d["hue_mode"] == "munsell" else "pure hue"
        n = d["pool_size"]
        self.pool_note.setText(f"Matching pool: {n} other {o['brand']} color{'' if n == 1 else 's'} "
                               f"with a usable hue in {mode} mode.")
        self.relationship.setText("Hue relationship: " + " · ".join(f"{t['offset']}°" for t in d["targets"]))
        self.wheel.set_result(d)
        scheme = d["scheme"]
        if scheme == "complementary":
            t = d["targets"][0]
            self._group("Complementary target", f"{t['angle']}°", t["theoretical"], "Theoretical target",
                        t["sides"]["ccw"] + t["sides"]["cw"])
        elif scheme == "monochromatic":
            t = d["targets"][0]
            pct = t["mono_percent"]
            theo = t["theoretical"]
            self._group("Shade", f"{pct:g}% toward black", theo["shade"], "Theoretical shade", t["sides"]["shades"],
                        "No theoretical shade available", "No valid darker match found in this pool")
            self._group("Tint", f"{pct:g}% toward white", theo["tint"], "Theoretical tint", t["sides"]["tints"],
                        "No theoretical tint available", "No valid lighter match found in this pool")
        else:
            for i, t in enumerate(d["targets"], start=1):
                self._group(f"Target {i}", f"{t['angle']}° · offset {t['offset']}°", t["theoretical"],
                            "Theoretical target", t["matches"])
        self.readout.show()

    # ----- adding a theoretical color ---------------------------------------------------------------------------------------------
    def _save_theoretical(self, hex_value, values, save_to_project):
        """Add the color; returns a message to show in the dialog if it was refused, else None."""
        try:
            with database.connection(self.context.db_path) as conn:
                res = harmony.add_theoretical(conn, hex_value, brand=self.brand, medium=self.medium,
                                              family_override=values["family"], name_override=values["name"],
                                              save_to_project=save_to_project)
        except harmony.DuplicateName as exc:
            return str(exc)
        except harmony.HarmonyError as exc:
            return str(exc)
        except sqlite3.Error as exc:
            return f"Could not save this color: {exc}"
        self.message.setText(self._saved_text(res))
        return None

    @staticmethod
    def _saved_text(res):
        text = f"{'Already in the library as' if res.get('already_existed') else 'Saved as'} #{res['number']} — {res['name']}."
        if res.get("added_to_basic"):
            text += " Also added to the Palette."
        if res.get("added_to_project"):
            text += f" Added to {res['added_to_project']}."
        return text

    def add_to_library(self, hex_value):
        dialog = TheoreticalDialog(hex_value, self.brand, self.families, self.project["name"] if self.project else None,
                                   lambda values: self._save_theoretical(hex_value, values, values["to_project"]), self)
        self._run_dialog(dialog)

    def add_to_project(self, hex_value):
        if not self.project:
            self.message.setText("No active project -- press Make Active on the Projects page first.")
            return
        refused = self._save_theoretical(hex_value, {"family": "", "name": ""}, True)
        if refused:
            self.message.setText(refused)

    def show_in_library(self, number):
        if self.context.navigator:
            self.context.navigator("library", number=number)

    # ----- seam ----------------------------------------------------------------------------------------------------------------------
    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted
