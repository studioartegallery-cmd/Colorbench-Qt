# rev 1.2
"""
colorbench/qt/color_dialog.py

New Color and Edit Color, one dialog. Sections as in the web modal: Identity,
Color Values, Calibration, Paint Information.

rev 1.1 (step 4o): Calibration records a reading for the color: a calibration photo, a Color Muse CSV (a
plain reading, or a standard/sample pair to choose from), or Delete to return to the electronic value. A
reading fills Hex, Lab and Munsell above, and Save keeps it. In New Color the first calibration action
creates the color as a provisional row (Cancel removes it again, leaving no trace); a new color's reading is
then offered a physical paint mix, which turns it into a measured card.

New Color inherits the Library's Brand and Medium (fixed while the dialog is
open) and suggests a hex, family and, for a known Golden name, the paint data,
as you type the name -- a field you have typed in yourself is never overwritten
by a suggestion. Nothing is written until Save; Cancel leaves no trace.
"""

import sqlite3

from pathlib import Path

from PySide6.QtCore import QRectF, QTimer, QVariantAnimation, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from colorbench.core import color_edit, database, library, measurement, mixing
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.core.validation import normalize_hex
from colorbench.qt.color_inspector import format_when

COMBO_FIELDS = ("brand", "family", "medium")
TEXT_FIELDS = ("name", "pigment_code", "hex_value", "munsell", "undertone", "item_number", "series", "opacity",
               "lightfastness", "tinting_strength", "gloss", "viscosity")
LABELS = {
    "name": "Name", "pigment_code": "Pigment code", "brand": "Brand", "family": "Family", "medium": "Medium", "hex_value": "Hex",
    "munsell": "Munsell", "undertone": "Undertone", "item_number": "Item number", "series": "Series",
    "opacity": "Opacity", "lightfastness": "Lightfastness", "tinting_strength": "Tint strength",
    "gloss": "Gloss", "viscosity": "Viscosity",
}
SUGGESTED = ("hex_value", "family", "opacity", "lightfastness", "tinting_strength", "pigment_code",
             "item_number", "series", "munsell", "gloss", "viscosity")


def _fmt(value):
    if value is None:
        return ""
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)


PHOTO_FILTER = "Photos (*.jpg *.jpeg *.png *.webp *.tif *.tiff)"
CSV_FILTER = "Color Muse exports (*.csv);;All files (*)"
SLOTS = 5


NAME_FIRST = "Name is required before the color can be created."


class NameEdit(QLineEdit):
    """The Name box. In New Color nothing can be created until it is filled, so a ring pulses around it until the
    first letter is typed (as the web version did)."""

    PERIOD_MS = 1000

    def __init__(self):
        super().__init__()
        self.pulse = QVariantAnimation(self)
        self.pulse.setDuration(self.PERIOD_MS)
        self.pulse.setStartValue(0.0)
        self.pulse.setKeyValueAt(0.5, 1.0)
        self.pulse.setEndValue(0.0)
        self.pulse.setLoopCount(-1)
        self.pulse.valueChanged.connect(lambda _v: self.update())
        self.textChanged.connect(self._stop_when_typed)

    def call_attention(self):
        self.pulse.start()

    def calling_attention(self):
        return self.pulse.state() == QVariantAnimation.State.Running

    def _stop_when_typed(self, text):
        if text and self.calling_attention():
            self.pulse.stop()
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.calling_attention():
            return
        level = float(self.pulse.currentValue() or 0.0)
        color = QColor(self.palette().color(QPalette.ColorRole.Highlight)).lighter(130)
        color.setAlphaF(0.45 + 0.55 * level)
        width = 2.0 + 2.0 * level
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, width))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(width / 2, width / 2, -width / 2, -width / 2), 4, 4)


class PhysicalMixDialog(QDialog):
    """The paint mix that produced a new color's measured sample (up to five colors and percentages)."""

    def __init__(self, search, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Record the physical mix")
        self.search = search
        self.numbers = [""] * SLOTS
        layout = QVBoxLayout(self)
        note = QLabel("What did you mix to make this sample? Choose the colors and their percentages. "
                      "Skip if you would rather not record it — the color is kept either way.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.buttons, self.pcts = [], []
        for i in range(SLOTS):
            row = QHBoxLayout()
            button = QPushButton("Choose a color…")
            button.clicked.connect(lambda _c=False, i=i: self.pick(i))
            pct = QLineEdit(); pct.setPlaceholderText("%"); pct.setMaximumWidth(70)
            row.addWidget(button, 1); row.addWidget(pct)
            layout.addLayout(row)
            self.buttons.append(button); self.pcts.append(pct)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #c62828;")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        box = QDialogButtonBox()
        self.save_button = box.addButton("Save mix", QDialogButtonBox.ButtonRole.AcceptRole)
        self.skip_button = box.addButton("Skip", QDialogButtonBox.ButtonRole.RejectRole)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def pick(self, index):
        dialog = ColorPickerDialog(self.search, title=f"Choose a color for slot {index + 1}",
                                   confirm_text="Use this color", parent=self)
        if self._run_dialog(dialog) and dialog.chosen:
            self.set_color(index, dialog.chosen)

    def set_color(self, index, number):
        self.numbers[index] = number
        self.buttons[index].setText(f"#{number}")

    def slots(self):
        """(number, percentage) text pairs for the chosen colors."""
        return [(n, self.pcts[i].text().strip()) for i, n in enumerate(self.numbers) if n]

    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted


class ColorDialog(QDialog):
    saved = Signal(str)

    def __init__(self, context, number=None, default_brand="", default_medium="", parent=None):
        super().__init__(parent)
        self.context = context
        self.number = number
        self.is_new = number is None
        self.saved_number = None
        self.row = None
        self.guessed = None
        self.dirty = False
        self.touched = set()
        self._filling = False
        self.setModal(True)
        self.resize(760, 760)

        with database.connection(context.db_path) as conn:
            self.options = library.option_lists(conn)
            if not self.is_new:
                r = conn.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone()
                if r is None:
                    raise color_edit.NotFound(number)
                self.row = {k: r[k] for k in r.keys()}
        self.setWindowTitle("New color" if self.is_new else f"Edit color {number}")

        outer = QVBoxLayout(self)
        outer.addLayout(self._build_preview())
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        form = QVBoxLayout(body)
        form.addWidget(self._build_identity(default_brand, default_medium))
        form.addWidget(self._build_values())
        form.addWidget(self._build_calibration())
        form.addWidget(self._build_paint())
        form.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self.provisional = False          # New Color: a calibration action created the row ahead of Save
        self.error_label = QLabel()
        self.error_label.setObjectName("dialogError")
        self.error_label.setStyleSheet("color: #c62828;")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        outer.addWidget(self.error_label)
        buttons = QDialogButtonBox()
        self.save_button = buttons.addButton("Add color" if self.is_new else "Save changes",
                                             QDialogButtonBox.ButtonRole.AcceptRole)
        self.cancel_button = buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.save_button.setDefault(True)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self.suggest_timer = QTimer(self)
        self.suggest_timer.setSingleShot(True)
        self.suggest_timer.setInterval(250)
        self.suggest_timer.timeout.connect(self.apply_suggestions)

        self._load_values()
        self._connect_signals()
        self._update_state()
        if self.is_new:
            self.fields["name"].setFocus()
            self.fields["name"].call_attention()

    # ----- building ----------------------------------------------------------
    def _build_preview(self):
        row = QHBoxLayout()
        self.swatch = QFrame()
        self.swatch.setObjectName("dialogSwatch")
        self.swatch.setFixedSize(84, 84)
        col = QVBoxLayout()
        self.preview_name = QLabel("Untitled color")
        f = self.preview_name.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 3); self.preview_name.setFont(f)
        self.preview_hex = QLabel()
        self.preview_hex.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.preview_hint = QLabel()
        self.preview_hint.setEnabled(False)
        for w in (self.preview_name, self.preview_hex, self.preview_hint):
            col.addWidget(w)
        col.addStretch(1)
        row.addWidget(self.swatch)
        row.addLayout(col, 1)
        return row

    def _line(self, key):
        edit = QLineEdit()
        edit.setAccessibleName(LABELS.get(key, key))
        return edit

    def _combo(self, key, items):
        combo = QComboBox()
        combo.setAccessibleName(LABELS[key])
        combo.addItem("—", "")
        for item in items:
            combo.addItem(item, item)
        return combo

    def _build_identity(self, default_brand, default_medium):
        box = QGroupBox("Identity")
        form = QFormLayout(box)
        self.fields = {}
        self.fields["name"] = NameEdit()
        self.fields["name"].setAccessibleName(LABELS["name"])
        if self.is_new:
            self.fields["name"].setPlaceholderText(NAME_FIRST)
        self.fields["brand"] = self._combo("brand", self.options["brands"])
        self.fields["family"] = self._combo("family", self.options["families"])
        self.fields["medium"] = self._combo("medium", self.options["mediums"])
        self._default_brand, self._default_medium = default_brand, default_medium
        self.fields["pigment_code"] = self._line("pigment_code")
        self.fields["pigment_code"].setPlaceholderText("e.g. PV19")
        for key in ("name", "brand", "family", "medium", "pigment_code"):
            form.addRow(LABELS[key], self.fields[key])
        if self.is_new:
            hint = QLabel("A new color is added to the current Brand and Medium.")
            hint.setEnabled(False)
            form.addRow("", hint)
        return box

    def _build_values(self):
        box = QGroupBox("Color values")
        form = QFormLayout(box)
        self.fields["hex_value"] = self._line("hex_value")
        self.fields["hex_value"].setPlaceholderText("#RRGGBB")
        self.fields["hex_value"].setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.pick_button = QPushButton("Pick…")
        hex_row = QHBoxLayout()
        hex_row.addWidget(self.fields["hex_value"], 1)
        hex_row.addWidget(self.pick_button)
        form.addRow("Hex", hex_row)
        self.lab = [QLineEdit(), QLineEdit(), QLineEdit()]
        lab_row = QHBoxLayout()
        for edit, ph in zip(self.lab, ("L", "a", "b")):
            edit.setPlaceholderText(ph)
            edit.setAccessibleName(f"Lab {ph}")
            lab_row.addWidget(edit)
        form.addRow("L*a*b* (colorimeter)", lab_row)
        lab_note = QLabel("Type a reading to compute the hex.")
        lab_note.setEnabled(False)
        form.addRow("", lab_note)
        self.fields["munsell"] = self._line("munsell")
        self.munsell_button = QPushButton("From hex")
        m_row = QHBoxLayout()
        m_row.addWidget(self.fields["munsell"], 1)
        m_row.addWidget(self.munsell_button)
        form.addRow("Munsell", m_row)
        self.fields["undertone"] = self._line("undertone")
        form.addRow("Undertone", self.fields["undertone"])
        return box

    def _build_calibration(self):
        box = QGroupBox("Calibration")
        outer = QVBoxLayout(box)
        row = QHBoxLayout()
        r = self.row or {}
        self.cal = {"electronic_hex": r.get("electronic_hex"), "measured_hex": r.get("measured_hex"),
                    "verified_at": r.get("verified_at")}
        self.cal_swatches, self.cal_hex = {}, {}
        for title, key in (("Electronic", "electronic_hex"), ("Measured", "measured_hex")):
            col = QVBoxLayout()
            sw = QFrame(); sw.setFixedSize(56, 36)
            col.addWidget(sw)
            col.addWidget(QLabel(title))
            hx = QLabel("—")
            hx.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            col.addWidget(hx)
            row.addLayout(col)
            self.cal_swatches[key], self.cal_hex[key] = sw, hx
        status = QVBoxLayout()
        self.cal_status = QLabel("")
        status.addWidget(self.cal_status)
        status.addStretch(1)
        row.addLayout(status, 1)
        outer.addLayout(row)
        actions = QHBoxLayout()
        self.cal_upload_button = QPushButton("Upload photo…")
        self.cal_csv_button = QPushButton("Load colorimeter values…")
        self.cal_delete_button = QPushButton("Delete calibration")
        for b in (self.cal_upload_button, self.cal_csv_button, self.cal_delete_button):
            actions.addWidget(b)
        actions.addStretch(1)
        outer.addLayout(actions)
        self.cal_choice = QWidget()
        cl = QHBoxLayout(self.cal_choice)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(QLabel("This file holds two readings. Use:"))
        self.cal_std_button = QPushButton("Standard")
        self.cal_smp_button = QPushButton("Sample")
        cl.addWidget(self.cal_std_button); cl.addWidget(self.cal_smp_button); cl.addStretch(1)
        self.cal_choice.hide()
        outer.addWidget(self.cal_choice)
        self.cal_feedback = QLabel("")
        self.cal_feedback.setWordWrap(True)
        outer.addWidget(self.cal_feedback)
        self.cal_upload_button.clicked.connect(self.upload_photo)
        self.cal_csv_button.clicked.connect(self.load_csv)
        self.cal_delete_button.clicked.connect(self.delete_calibration)
        self.render_calibration()
        return box

    def _build_paint(self):
        box = QGroupBox("Paint information")
        form = QFormLayout(box)
        for key in ("item_number", "series", "opacity", "lightfastness", "tinting_strength", "gloss", "viscosity"):
            self.fields[key] = self._line(key)
            form.addRow(LABELS[key], self.fields[key])
        return box

    # ----- values ------------------------------------------------------------
    def _set_combo(self, key, value):
        combo = self.fields[key]
        value = value or ""
        if value and combo.findData(value) < 0:
            combo.addItem(value, value)       # a legacy value no longer in the managed list
        combo.setCurrentIndex(max(0, combo.findData(value)))

    def _load_values(self):
        self._filling = True
        try:
            if self.is_new:
                self._set_combo("brand", self._default_brand)
                self._set_combo("medium", self._default_medium)
                self.fields["brand"].setEnabled(False)
                self.fields["medium"].setEnabled(False)
            else:
                r = self.row
                for key in TEXT_FIELDS:
                    self.fields[key].setText(_fmt(r.get(key)))
                for key in COMBO_FIELDS:
                    self._set_combo(key, r.get(key) if key != "medium" else (r.get("medium") or ""))
        finally:
            self._filling = False
        self._refresh_preview()

    def values(self):
        out = {k: self.fields[k].text() for k in TEXT_FIELDS}
        for k in COMBO_FIELDS:
            out[k] = self.fields[k].currentData() or ""
        return out

    def _connect_signals(self):
        for key in TEXT_FIELDS:
            self.fields[key].textEdited.connect(lambda _t, k=key: self._on_user_edit(k))
        for key in COMBO_FIELDS:
            self.fields[key].activated.connect(lambda _i, k=key: self._on_user_edit(k))
        for edit in self.lab:
            edit.textEdited.connect(lambda _t: self._on_lab_edited())
        self.fields["name"].textChanged.connect(lambda _t: self._on_name_changed())
        self.fields["hex_value"].textChanged.connect(lambda _t: self._refresh_preview())
        self.pick_button.clicked.connect(self.pick_color)
        self.munsell_button.clicked.connect(self.munsell_from_hex)

    def _on_user_edit(self, key):
        if self._filling:
            return
        self.touched.add(key)
        self.dirty = True
        self._update_state()

    def _on_name_changed(self):
        if self._filling:
            return
        self.dirty = True
        self._refresh_preview()
        if self.is_new:
            self.suggest_timer.start()
        self._update_state()

    def _on_lab_edited(self):
        values = [e.text().strip() for e in self.lab]
        if not all(values):
            return
        try:
            hex_value = color_edit.hex_from_lab(*values)
        except ValueError:
            self._show_error("L must be 0 to 100 and a, b between -200 and 200.")
            return
        self._show_error("")
        self.set_field("hex_value", hex_value, user=True)

    def set_field(self, key, value, user=False):
        self._filling = not user
        try:
            if key in COMBO_FIELDS:
                self._set_combo(key, value)
            else:
                self.fields[key].setText(_fmt(value))
        finally:
            self._filling = False
        if user:
            self._on_user_edit(key)
        self._refresh_preview()

    def apply_suggestions(self):
        """New Color: fill every field the person has not typed in themselves
        with what the program guesses for this name."""
        if not self.is_new:
            return
        name = self.fields["name"].text().strip()
        self.guessed = color_edit.guess_defaults(name) if name else None
        g = self.guessed or {}
        for key in SUGGESTED:
            if key in self.touched or key not in self.fields:
                continue
            self.set_field(key, g.get(key) if g else "")
        if self.guessed:
            src = {"golden": "matched a Golden color", "keyword": "guessed from the name",
                   "fallback": "no match, neutral grey"}[self.guessed["source"]]
            self.preview_hint.setText(f"Suggestion: {src}. Every field can be changed.")
        else:
            self.preview_hint.setText("")
        self._update_state()

    def pick_color(self):
        current = QColor(normalize_hex(self.fields["hex_value"].text()) or "#808080")
        chosen = QColorDialog.getColor(current, self, "Choose color")
        if chosen.isValid():
            self.set_field("hex_value", chosen.name().upper(), user=True)

    def munsell_from_hex(self):
        text = color_edit.munsell_from_hex(self.fields["hex_value"].text())
        if text:
            self.set_field("munsell", text, user=True)
        else:
            self._show_error("Enter a valid hex first.")

    # ----- calibration -----------------------------------------------------------------
    def _calibration_dir(self):
        return Path(self.context.db_path).parent / "calibration"

    def _photos_dir(self):
        return Path(self.context.db_path).parent / "photos"

    def render_calibration(self):
        for key in ("electronic_hex", "measured_hex"):
            value = self.cal.get(key)
            sw = self.cal_swatches[key]
            sw.setStyleSheet(f"background: {value}; border: 1px solid palette(mid); border-radius: 4px;" if value
                             else "border: 1px dashed palette(mid); border-radius: 4px;")
            self.cal_hex[key].setText(value or "—")
        verified = self.cal.get("verified_at")
        self.cal_status.setText(f"Verified {format_when(verified)}" if verified else "Not verified")
        self.cal_delete_button.setEnabled(bool(self.cal.get("measured_hex") or self.cal.get("electronic_hex")))

    def _cal_message(self, text, error=False):
        self.cal_feedback.setText(text)
        self.cal_feedback.setStyleSheet("color: #c62828;" if error else "")

    def _ensure_number(self):
        """The color the reading is recorded on. A color being created does not exist yet: the first
        calibration action creates it (provisionally), once it has a name and valid values."""
        if self.number is not None:
            return True
        if not self.fields["name"].text().strip():
            self._cal_message("Give the color a name first, then record a reading.", error=True)
            return False
        parsed = color_edit.parse_form(self.values(), require_hex=True)
        if not parsed.ok:
            self._cal_message("\n".join(parsed.errors.values()), error=True)
            return False
        updates = parsed.updates
        updates["brand"] = self._default_brand or None
        updates["medium"] = self._default_medium or None
        try:
            with database.connection(self.context.db_path) as conn:
                self.number = color_edit.create_color(conn, updates, self.guessed, log=False)
        except sqlite3.Error as exc:
            self._cal_message(f"Could not create the color: {exc}", error=True)
            return False
        self.provisional = True
        return True

    def _record(self, action):
        """Run a measurement action on the color in one transaction; show its refusal. Returns the result or None."""
        if not self._ensure_number():
            return None
        try:
            with database.connection(self.context.db_path) as conn:
                return action(conn)
        except measurement.MeasurementError as exc:
            self._cal_message(str(exc), error=True)
        except (sqlite3.Error, OSError) as exc:
            self._cal_message(f"Could not record that: {exc}", error=True)
        return None

    def upload_photo(self):
        path = self._choose_photo()
        if not path:
            return
        self._cal_message("Measuring…")
        result = self._record(lambda conn: measurement.record_photo(conn, self.number, path, self._calibration_dir()))
        if result is not None:
            self._after_reading(result)

    def load_csv(self):
        path = self._choose_csv()
        if not path:
            return
        self.cal_choice.hide()
        self._cal_message("Reading…")
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            self._cal_message("Could not read that file.", error=True)
            return
        parsed = measurement.parse_colormuse_csv(text)
        if not parsed["ok"]:
            self._cal_message(parsed["error"], error=True)
            return
        if not parsed["compare"]:
            if not parsed["hex"]:
                self._cal_message("That file's hex value didn't look valid.", error=True)
                return
            self._cal_message("")
            self.commit_reading(parsed["hex"], (parsed["L"], parsed["a"], parsed["b"]))
            return
        if not parsed["std"]["hex"] or not parsed["smp"]["hex"]:
            self._cal_message("That file's hex values didn't look valid.", error=True)
            return
        self._cal_message("")
        self.csv_pair = parsed
        self.cal_std_button.setText(f"Standard {parsed['std']['hex']}")
        self.cal_smp_button.setText(f"Sample {parsed['smp']['hex']}")
        for button, which in ((self.cal_std_button, "std"), (self.cal_smp_button, "smp")):
            try:
                button.clicked.disconnect()
            except RuntimeError:
                pass
            button.clicked.connect(lambda _c=False, w=which: self._choose_reading(w))
        self.cal_choice.show()

    def _choose_reading(self, which):
        self.cal_choice.hide()
        reading = self.csv_pair[which]
        self.commit_reading(reading["hex"], (reading["L"], reading["a"], reading["b"]))

    def commit_reading(self, hex_value, lab):
        result = self._record(lambda conn: measurement.record_reading(conn, self.number, hex_value, lab))
        if result is not None:
            self._after_reading(result)

    def _after_reading(self, result):
        self._cal_message("")
        self.cal.update({"electronic_hex": result.get("electronic_hex"), "measured_hex": result["measured_hex"],
                         "verified_at": result["verified_at"]})
        self.render_calibration()
        lab = result["measured_lab"]
        self.apply_reading(result["measured_hex"], (lab["L"], lab["a"], lab["b"]), result["measured_munsell"])
        if self.is_new:
            self.offer_physical_mix()

    def apply_reading(self, hex_value, lab, munsell):
        """Show a reading in the top fields (Save keeps it)."""
        if hex_value:
            self.set_field("hex_value", hex_value, user=True)
        if lab:
            self._filling = True
            try:
                for edit, v in zip(self.lab, lab):
                    edit.setText(_fmt(v))
            finally:
                self._filling = False
        if munsell is not None:
            self.set_field("munsell", munsell, user=True)
        self._update_state()

    def delete_calibration(self):
        if self.number is None:
            return
        if not self._confirm("Delete calibration",
                             "Delete this color's calibration photo and measurement, and return to the electronic value?"):
            return
        result = self._record(lambda conn: measurement.delete_calibration(conn, self.number, self._calibration_dir()))
        if result is None:
            return
        self._cal_message("")
        self.cal.update({"electronic_hex": None, "measured_hex": None, "verified_at": None})
        self.render_calibration()
        self.apply_reading(result["hex_value"], None, result["munsell"])
        if result["hex_value"]:
            try:
                from color_guess import hex_to_lab
                lab = hex_to_lab(result["hex_value"])
                self.apply_reading(None, tuple(round(v, 2) for v in lab), None)
            except ValueError:
                pass

    def offer_physical_mix(self):
        def search(text=""):
            with database.connection(self.context.db_path) as conn:
                return mixing.slot_choices(conn, self._default_medium or "Acrylic", self._default_brand or "All", text=text)
        dialog = PhysicalMixDialog(search, self)
        self.mix_dialog = dialog
        while self._run_dialog(dialog):
            slots = dialog.slots()
            if not slots:
                return
            try:
                with database.connection(self.context.db_path) as conn:
                    measurement.set_physical_mix(conn, self.number, slots, self._calibration_dir(), self._photos_dir())
            except measurement.MeasurementError as exc:
                dialog.error.setText(str(exc))
                continue
            except (sqlite3.Error, OSError) as exc:
                dialog.error.setText(f"Could not save that mix: {exc}")
                continue
            return

    # ----- seams ---------------------------------------------------------------------------
    def _choose_photo(self):
        return QFileDialog.getOpenFileName(self, "Choose a calibration photo", "", PHOTO_FILTER)[0]

    def _choose_csv(self):
        return QFileDialog.getOpenFileName(self, "Choose a Color Muse file", "", CSV_FILTER)[0]

    def _confirm(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    # ----- state -------------------------------------------------------------
    def _refresh_preview(self):
        hex_value = normalize_hex(self.fields["hex_value"].text()) if hasattr(self, "fields") else None
        name = self.fields["name"].text().strip() if hasattr(self, "fields") else ""
        self.preview_name.setText(name or "Untitled color")
        self.preview_hex.setText(hex_value or ("—" if not self.fields["hex_value"].text() else "invalid hex"))
        shown = hex_value or (self.row.get("hex_value") if self.row else None)
        self.swatch.setStyleSheet(
            f"QFrame#dialogSwatch {{ background: {shown}; border: 1px solid palette(mid); border-radius: 6px; }}" if shown
            else "QFrame#dialogSwatch { border: 1px dashed palette(mid); border-radius: 6px; }")

    def _update_state(self):
        has_name = bool(self.fields["name"].text().strip())
        self.save_button.setEnabled(has_name and (self.is_new or self.dirty))
        # a reading needs a color to be recorded on: New Color creates it once it has a name
        for button in (self.cal_upload_button, self.cal_csv_button):
            button.setEnabled(has_name or self.number is not None)

    def _show_error(self, text):
        self.error_label.setText(text)
        self.error_label.setVisible(bool(text))

    # ----- save / close --------------------------------------------------------
    def save(self):
        """Validate and write. Returns True when saved (the dialog then closes)."""
        parsed = color_edit.parse_form(self.values(), require_hex=self.is_new)
        for key, w in self.fields.items():
            w.setStyleSheet("border: 1px solid #c62828;" if key in parsed.errors and isinstance(w, QLineEdit) else "")
        if not parsed.ok:
            self._show_error("\n".join(parsed.errors.values()))
            return False
        updates = parsed.updates
        if self.is_new:
            updates["brand"] = self._default_brand or None
            updates["medium"] = self._default_medium or None
        try:
            with database.connection(self.context.db_path) as conn:
                if self.provisional:
                    color_edit.update_color(conn, self.number, updates, log_new_color=True)
                    self.saved_number = self.number
                elif self.is_new:
                    self.saved_number = color_edit.create_color(conn, updates, self.guessed)
                else:
                    color_edit.update_color(conn, self.number, updates)
                    self.saved_number = self.number
        except color_edit.NotFound:
            self._show_error("This color no longer exists.")
            return False
        except sqlite3.Error as exc:
            self._show_error(f"Could not save: {exc}")
            return False
        self._show_error("")
        self.dirty = False
        self.saved.emit(self.saved_number)
        self.accept()
        return True

    def reject(self):
        if self.dirty and not self._confirm_discard():
            return
        self._discard_provisional()
        super().reject()

    def _discard_provisional(self):
        if self.provisional and self.number is not None:
            try:
                with database.connection(self.context.db_path) as conn:
                    color_edit.discard_provisional(conn, self.number)
            except sqlite3.Error:
                pass
            number = self.number
            for d in (self._calibration_dir(), self._photos_dir()):
                if d.exists():
                    for f in list(d.glob(f"{number}.*")) + list(d.glob(f"{number}_crop.*")):
                        f.unlink(missing_ok=True)
            self.provisional = False
            self.number = None

    def _confirm_discard(self):
        box = QMessageBox(QMessageBox.Icon.Question, "Discard changes?",
                          "You have unsaved changes. Close without saving?",
                          QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel, self)
        return box.exec() == QMessageBox.StandardButton.Discard
