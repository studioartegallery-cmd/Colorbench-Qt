# rev 1.9
"""
colorbench/qt/mixer_page.py

The Mixer page: five slots (a color and a percentage each), mixed with real
pigment math. The Medium and Brand come from the Library; the picker offers the
Palette or the whole library as chosen in Settings. The mud check updates as you
change a slot. Mix shows the result; Add to library saves it as a Custom color
with its recipe (and into the Palette if there is room, and the open Project if
you ask). Pin, beside Mix, puts what is in the slots into one of two
panels, side by side with a grayscale check, where it can be kept (saved).

Prediction's Try in Mixer hands over a recipe and its target (receive()): the target is pinned as Mix 1, and while it
is shown, the ΔE and the L*a*b* differences from it follow every change of a slot.
"""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSplitter, QToolButton, QVBoxLayout, QWidget,
)

import color_guess
from colorbench.qt import panels
from colorbench.core import palette as core_palette
from colorbench.core import database, library, mixing, prediction, projects as core_projects, settings as core_settings
from colorbench.core.library import effective_medium
from colorbench.qt.color_picker import ColorPickerDialog
from solver import delta_e_to_lab

SLOT_COUNT = mixing.SLOT_COUNT
MUD_COLORS = {"none": "#3c9a5f", "caution": "#d9a21b", "strong": "#c0392b", "idle": "#8a8a8a"}


def swatch(size=34):
    frame = QFrame()
    frame.setFixedSize(size, size)
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    set_swatch(frame, None)
    return frame


def set_swatch(frame, hex_value, wide=None):
    """Paint a swatch. `wide` (see colorbench.qt.gamut) is the color in the screen's own space and wins when given."""
    frame.setStyleSheet(f"background: {wide or hex_value or '#e8e8e8'}; border: 1px solid #888;")


def rgb_text(hex_value):
    return ", ".join(str(c) for c in mixing.hex_to_rgb(hex_value))


def lab_values(hex_value):
    return color_guess.hex_to_lab(hex_value)


class SlotRow(QWidget):
    """One slot: percentage, family, color number with stepper and picker, preview."""

    def __init__(self, page, index):
        super().__init__()
        self.page, self.index = page, index
        self.family_list = []
        self.state = "empty"        # empty | found | notfound | wrongmedium | wrongbrand
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        num = QLabel(f"{index:02d}")
        num.setMinimumWidth(24)
        self.pct = QDoubleSpinBox()
        self.pct.setRange(0, 100000); self.pct.setDecimals(2); self.pct.setSingleStep(0.5)
        self.pct.setKeyboardTracking(False)
        self.pct.setSuffix(" %")
        self.pct.setMinimumWidth(95)
        self.family = QComboBox()
        self.family.addItem("All", "all")
        self.number = QLineEdit()
        self.number.setPlaceholderText("Color #")
        self.number.setMaximumWidth(90)
        up, down = QToolButton(), QToolButton()
        up.setText("▲"); down.setText("▼")
        up.setToolTip("Next color in this family"); down.setToolTip("Previous color in this family")
        self.up, self.down = up, down
        self.pick_button = QPushButton("Pick…")
        self.swatch = swatch()
        self.preview = QLabel("empty")
        self.preview.setEnabled(False)
        self.preview.setMinimumWidth(240)
        for w in (num, self.pct, self.family, self.number, up, down, self.pick_button, self.swatch):
            row.addWidget(w)
        row.addWidget(self.preview, 1)
        self.pct.valueChanged.connect(self._pct_changed)
        self.family.currentIndexChanged.connect(lambda _i: self.reload_family_list())
        self.number.editingFinished.connect(self._number_edited)
        up.clicked.connect(lambda: self.step(-1))
        down.clicked.connect(lambda: self.step(1))
        self.pick_button.clicked.connect(self.pick)

    # ----- values ---------------------------------------------------------------------
    def values(self):
        return self.number.text().strip(), repr(self.pct.value())

    def set_values(self, number, pct):
        self.number.setText("" if number is None else str(number))
        self.pct.blockSignals(True)
        self.pct.setValue(float(pct or 0))
        self.pct.blockSignals(False)
        self.load()

    def clear(self):
        self.number.clear()
        self.family.blockSignals(True)
        self.family.setCurrentIndex(0)
        self.family.blockSignals(False)
        self.reload_family_list()
        self.load()

    # ----- behaviour -------------------------------------------------------------------
    def _pct_changed(self, value):
        if value <= 0:
            self.clear()
        self.page.slots_changed(save_percentages=True)

    def _number_edited(self):
        self.load()
        self.page.slots_changed()

    def reload_family_list(self):
        self.family_list = self.page.family_list(self.family.currentData())

    def step(self, direction):
        if not self.family_list:
            return
        current = self.number.text().strip()
        numbers = [c["number"] for c in self.family_list]
        pos = numbers.index(current) if current in numbers else (-1 if direction > 0 else 0)
        nxt = (pos + direction) % len(numbers)
        self.number.setText(numbers[nxt])
        self.load()
        self.page.slots_changed()

    def pick(self):
        dialog = ColorPickerDialog(self.page.search_choices, title=f"Choose a color for slot {self.index}",
                                   confirm_text="Use this color", parent=self.page)
        if self.page._run_dialog(dialog) and dialog.chosen:
            self.number.setText(dialog.chosen)
            self.load()
            self.page.slots_changed()

    def load(self):
        number = self.number.text().strip()
        if not number:
            self.state = "empty"
            set_swatch(self.swatch, None)
            self.preview.setText("empty")
            self.preview.setEnabled(False)
            return
        color = self.page.color(number)
        self.preview.setEnabled(True)
        if color is None:
            self.state = "notfound"
            set_swatch(self.swatch, None)
            self.preview.setText(f"no color #{number}")
        elif effective_medium(color["medium"]).lower() != self.page.medium.lower():
            self.state = "wrongmedium"
            set_swatch(self.swatch, None)
            self.preview.setText(f"#{number} {color['name']} is {effective_medium(color['medium'])}, not {self.page.medium}")
        elif mixing.brand_refusal(number, color["name"], color["brand"], self.page.brand):
            self.state = "wrongbrand"
            set_swatch(self.swatch, None)
            self.preview.setText(f"#{number} {color['name']} is {color['brand'] or 'of no brand'}, not {self.page.brand}")
        else:
            self.state = "found"
            set_swatch(self.swatch, color["hex_value"])
            self.preview.setText(f"#{number} — {color['name']}\n{color['hex_value']}")


def difference_text(target_lab, mix_lab):
    """How the mix differs from the target, along L*, a* and b*."""
    parts = []
    for axis, more, less, wanted, got in zip(("L*", "a*", "b*"), ("lighter", "redder", "yellower"),
                                             ("darker", "greener", "bluer"), target_lab, mix_lab):
        d = round(got - wanted, 1)
        parts.append(f"{axis} same" if abs(d) < 0.5 else f"{axis} {d:+.1f} {more if d > 0 else less}")
    return "Your mix against the target:   " + "   ·   ".join(parts)


class PinPanel(QGroupBox):
    def __init__(self, page, slot):
        super().__init__(f"Mix {slot}")
        self.page, self.slot, self.pin = page, slot, None
        self.holds_target = False
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.swatch = swatch(54)
        self.gray = swatch(54)
        self.hex_label = QLabel("")
        self.l_label = QLabel("")
        info = QVBoxLayout()
        info.addWidget(self.hex_label)
        info.addWidget(self.l_label)
        row.addWidget(self.swatch)
        row.addWidget(self.gray)
        row.addLayout(info, 1)
        layout.addLayout(row)
        self.empty = QLabel("Nothing pinned yet.")
        self.empty.setEnabled(False)
        layout.addWidget(self.empty)
        self.keep_button = QPushButton("Keep")
        self.keep_button.setEnabled(False)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        layout.addWidget(self.keep_button)
        layout.addWidget(self.message)
        self.keep_button.clicked.connect(lambda: page.keep_pin(slot))

    def show_pin(self, pin):
        self.pin, self.holds_target = pin, False
        self.setTitle(f"Mix {self.slot}")
        self._show_color(pin["name"], pin["hex"], lab_values(pin["hex"]))
        self.keep_button.setEnabled(True)

    def show_target(self, hex_value, lab):
        """Hold the color being aimed for. There is no recipe to keep."""
        self.pin, self.holds_target = None, True
        self.setTitle(f"Mix {self.slot} — Target")
        self._show_color("Target", hex_value, lab)
        self.keep_button.setEnabled(False)

    def _show_color(self, name, hex_value, lab):
        L, a, b = lab
        set_swatch(self.swatch, hex_value)
        set_swatch(self.gray, color_guess.lab_to_hex(L, 0, 0))
        self.hex_label.setText(f"{name}   {hex_value}")
        self.l_label.setText(f"L* {L:.1f}    a* {a:.1f}    b* {b:.1f}")
        self.empty.hide()
        self.keep_button.setText("Keep")
        self.message.setText("")

    def clear(self):
        self.pin, self.holds_target = None, False
        self.setTitle(f"Mix {self.slot}")
        set_swatch(self.swatch, None)
        set_swatch(self.gray, None)
        self.hex_label.setText("")
        self.l_label.setText("")
        self.empty.show()
        self.keep_button.setEnabled(False)
        self.keep_button.setText("Keep")
        self.message.setText("")


class MixerPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.medium, self.brand = "Acrylic", ""
        self.basic_only = True
        self.families, self.presets = [], []
        self.project = None
        self.last_result = None          # the preview currently on show
        self.mixed_ignore_custom = True  # the Ignore Custom setting it was mixed with
        self.pins = {1: None, 2: None}
        self.target = None               # (hex, lab) handed over by Prediction
        self.start_delta = None          # the ΔE of the recipe as it arrived
        self.delta = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        title = QLabel("Mixer")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        outer.addWidget(title)
        self.context_label = QLabel()
        outer.addWidget(self.context_label)
        flags = QHBoxLayout()
        self.ignore_custom = QCheckBox("Ignore Custom Colors")
        self.ignore_custom.setChecked(context.state.ignore_custom_colors)
        self.project_label = QLabel()
        flags.addWidget(self.ignore_custom)
        flags.addStretch(1)
        flags.addWidget(self.project_label)
        outer.addLayout(flags)

        split = QSplitter(Qt.Orientation.Horizontal)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        left = QWidget(); scroll.setWidget(left)
        col = QVBoxLayout(left)

        recipe = QGroupBox("5-Color Recipe")
        rl = QVBoxLayout(recipe)
        self.target_row = QWidget()
        target_column = QVBoxLayout(self.target_row)
        target_column.setContentsMargins(0, 0, 0, 4)
        tr = QHBoxLayout()
        target_column.addLayout(tr)
        self.target_note = QLabel("")
        self.target_swatch, self.now_swatch = swatch(54), swatch(54)
        self.delta_label = QLabel("")
        df = self.delta_label.font(); df.setBold(True); self.delta_label.setFont(df)
        self.clear_target_button = QPushButton("Clear target")
        for w in (self.target_note, self.target_swatch, QLabel("Your mix"), self.now_swatch, self.delta_label):
            tr.addWidget(w)
        tr.addStretch(1)
        tr.addWidget(self.clear_target_button)
        self.difference_label = QLabel("")
        self.difference_label.setWordWrap(True)
        target_column.addWidget(self.difference_label)
        self.target_row.hide()
        rl.addWidget(self.target_row)
        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Load preset"))
        self.preset_combo = QComboBox()
        preset_row.addWidget(self.preset_combo, 1)
        rl.addLayout(preset_row)
        self.slot_rows = [SlotRow(self, i) for i in range(1, SLOT_COUNT + 1)]
        for r in self.slot_rows:
            rl.addWidget(r)
        mud_row = QHBoxLayout()
        self.mud_dot = QLabel("●")
        self.mud_label = QLabel("Waiting for an active recipe")
        self.mud_label.setWordWrap(True)
        mud_row.addWidget(self.mud_dot)
        mud_row.addWidget(self.mud_label, 1)
        rl.addLayout(mud_row)
        self.mix_button = QPushButton("Mix")
        self.mix_error = QLabel("")
        self.mix_error.setWordWrap(True)
        self.mix_error.setStyleSheet("color: #c0392b;")
        self.pin_buttons = [QPushButton("Pin to Mix 1"), QPushButton("Pin to Mix 2")]
        mix_row = QHBoxLayout()
        mix_row.addWidget(self.mix_button, 1)
        for b in self.pin_buttons:
            mix_row.addWidget(b)
        self.batch_button = QPushButton("Prepare batch")
        mix_row.addWidget(self.batch_button)
        rl.addLayout(mix_row)
        rl.addWidget(self.mix_error)
        col.addWidget(recipe)

        self.result_box = QGroupBox("Result")
        rb = QGridLayout(self.result_box)
        self.result_swatch = swatch(72)
        self.result_name = QLineEdit()
        self.result_hex = QLabel("")
        self.result_brand = QLabel("")
        self.result_medium = QLabel("")
        self.result_family = QComboBox()
        self.save_to_project = QCheckBox()
        self.add_button = QPushButton("Add to library")
        self.discard_button = QPushButton("Discard")
        rb.addWidget(self.result_swatch, 0, 0, 4, 1)
        rb.addWidget(self.result_name, 0, 1, 1, 3)
        rb.addWidget(self.result_hex, 1, 1)
        rb.addWidget(QLabel("Brand"), 2, 1); rb.addWidget(self.result_brand, 2, 2)
        rb.addWidget(QLabel("Medium"), 3, 1); rb.addWidget(self.result_medium, 3, 2)
        rb.addWidget(QLabel("Family"), 1, 2); rb.addWidget(self.result_family, 1, 3)
        rb.addWidget(self.save_to_project, 4, 0, 1, 4)
        btns = QHBoxLayout()
        for b in (self.add_button, self.discard_button):
            btns.addWidget(b)
        rb.addLayout(btns, 5, 0, 1, 4)
        self.saved_label = QLabel("")
        self.saved_label.setWordWrap(True)
        rb.addWidget(self.saved_label, 6, 0, 1, 4)
        self.show_in_library_button = QPushButton("Show in Library")
        self.show_in_library_button.hide()
        rb.addWidget(self.show_in_library_button, 7, 0, 1, 2)
        self.view_card_button = QPushButton("View Color Card")
        self.view_card_button.hide()
        rb.addWidget(self.view_card_button, 7, 2, 1, 2)
        self.result_box.hide()
        col.addWidget(self.result_box)

        pin_box = QGroupBox("Pinned mixes")
        pl = QVBoxLayout(pin_box)
        pl.addWidget(QLabel("Pin up to two results to compare them side by side, including a grayscale (L* only) check."))
        row = QHBoxLayout()
        self.pin_panels = {1: PinPanel(self, 1), 2: PinPanel(self, 2)}
        row.addWidget(self.pin_panels[1]); row.addWidget(self.pin_panels[2])
        pl.addLayout(row)
        col.addWidget(pin_box)
        self.scroll, self.pin_box = scroll, pin_box
        col.addStretch(1)
        split.addWidget(scroll)

        side = panels.mark(QFrame())
        sl = QVBoxLayout(side)
        sl.addWidget(QLabel("MIX INSPECTOR"))
        self.insp_recipe = QLabel("Choose colors to build a recipe.")
        self.insp_recipe.setWordWrap(True)
        self.insp_result = QLabel("Press Mix to calculate a result.")
        self.insp_result.setWordWrap(True)
        self.insp_mud = QLabel("Waiting for an active recipe.")
        self.insp_mud.setWordWrap(True)
        for head, w in (("Current Recipe", self.insp_recipe), ("Calculated Result", self.insp_result), ("Mud Check", self.insp_mud)):
            box = QGroupBox(head); bl = QVBoxLayout(box); bl.addWidget(w); sl.addWidget(box)
        sl.addStretch(1)
        side.setMinimumWidth(260); side.setMaximumWidth(340)
        split.addWidget(side)
        split.setStretchFactor(0, 1)
        split.setSizes([850, 300])
        outer.addWidget(split, 1)

        self.mix_button.clicked.connect(self.mix)
        self.clear_target_button.clicked.connect(self.clear_target)
        self.batch_button.clicked.connect(self.prepare_batch)
        self.add_button.clicked.connect(self.add_to_library)
        self.discard_button.clicked.connect(self.discard)
        self.view_card_button.clicked.connect(self._view_card)
        self.pin_buttons[0].clicked.connect(lambda: self.pin(1))
        self.pin_buttons[1].clicked.connect(lambda: self.pin(2))
        self.preset_combo.activated.connect(self._preset_chosen)
        self.show_in_library_button.clicked.connect(self._show_saved)
        self.ignore_custom.toggled.connect(self._on_ignore_toggled)
        context.state.ignore_custom_colors_changed.connect(self._on_state_ignore_changed)
        self._saved_number = None

    # ----- data access -------------------------------------------------------------------------
    def _read(self, fn, default=None):
        try:
            with database.connection(self.context.db_path) as conn:
                return fn(conn)
        except sqlite3.Error as exc:
            self.mix_error.setText(f"Could not read the database: {exc}")
            return default

    def color(self, number):
        return self._read(lambda conn: conn.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone())

    def family_list(self, family):
        return self._read(lambda conn: mixing.colors_by_family(conn, family, self.medium, self.brand), [])

    def search_choices(self, text):
        return self._read(lambda conn: mixing.slot_choices(
            conn, self.medium, self.brand, basic_only=self.basic_only,
            ignore_custom=self.context.state.ignore_custom_colors, text=text), [])

    def slots(self):
        return [r.values() for r in self.slot_rows]

    # ----- loading ---------------------------------------------------------------------------------
    def refresh(self):
        def load(conn):
            s = core_settings.get_settings(conn)
            index = library.LibraryIndex.build(library.load_colors(conn))
            medium, brand = library.working_context(conn, index)
            return (s, medium, brand, [f["name"] for f in core_settings.families(conn)],
                    core_settings.presets(conn), core_projects.active_project(conn))
        loaded = self._read(load)
        if loaded is None:
            return
        s, self.medium, self.brand, self.families, self.presets, self.project = loaded
        self.basic_only = s["prediction_pool"] == "basic"
        first = not getattr(self, "_loaded_once", False)
        self._loaded_once = True
        self._show_context()
        self.project_label.setText(f"Active project: {self.project['name']}" if self.project else "Active project: None")
        for r in self.slot_rows:
            keep = r.family.currentData()
            r.family.blockSignals(True)
            r.family.clear()
            r.family.addItem("All", "all")
            for name in self.families:
                r.family.addItem(name.capitalize(), name)
            r.family.setCurrentIndex(max(0, r.family.findData(keep)))
            r.family.blockSignals(False)
            r.reload_family_list()
        if first:
            for r, pct in zip(self.slot_rows, s["percentages"]):
                r.pct.blockSignals(True); r.pct.setValue(float(pct or 0)); r.pct.blockSignals(False)
        for r in self.slot_rows:
            r.load()
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItem("— choose a container —", None)
        for p in self.presets:
            self.preset_combo.addItem(p["name"], p["id"])
        self.preset_combo.blockSignals(False)
        self.result_brand.setText(self.brand)
        self.result_medium.setText(self.medium)
        self.result_family.clear()
        for name in self.families:
            self.result_family.addItem(name.capitalize(), name)
        self.save_to_project.setVisible(self.project is not None)
        if self.project:
            self.save_to_project.setText(f"Also save to {self.project['name']}")
        self.update_inspector()

    # ----- slots ---------------------------------------------------------------------------------------
    def slots_changed(self, save_percentages=False):
        if save_percentages:
            values = [r.pct.value() for r in self.slot_rows]
            try:
                with database.connection(self.context.db_path) as conn:
                    core_settings.save_slot_percentages(conn, values)
            except sqlite3.Error as exc:
                self.mix_error.setText(f"Could not save the percentages: {exc}")
        self.update_inspector()

    def _preset_chosen(self, index):
        preset = next((p for p in self.presets if p["id"] == self.preset_combo.itemData(index)), None)
        if preset is None:
            return
        for i, r in enumerate(self.slot_rows, start=1):
            r.number.setText(preset.get(f"slot{i}_num") or "")
            r.pct.blockSignals(True)
            r.pct.setValue(float(preset.get(f"slot{i}_pct") or 0))
            r.pct.blockSignals(False)
            if r.pct.value() <= 0:
                r.clear()
            r.load()
        self.slots_changed(save_percentages=True)

    def update_inspector(self):
        slots = self.slots()
        ingredients = self._read(lambda conn: self._ingredients_or_none(conn, slots))
        if ingredients:
            total = sum(i["percentage"] for i in ingredients) or 1
            self.insp_recipe.setText("\n".join(
                f"#{i['number']} {i['name']} — {i['percentage']:g}%  ({i['percentage'] / total * 100:.0f}% of the mix)"
                for i in ingredients))
        else:
            self.insp_recipe.setText("Choose colors to build a recipe.")
        mud = self._read(lambda conn: mixing.mud_check(conn, slots, self.medium, self.context.state.ignore_custom_colors,
                                                       brand=self.brand))
        if mud is None:
            self.mud_dot.setStyleSheet(f"color: {MUD_COLORS['idle']};")
            text = "Waiting for an active recipe"
        else:
            self.mud_dot.setStyleSheet(f"color: {MUD_COLORS[mud['level']]};")
            text = mud["message"] or "No mud warning"
        self.mud_label.setText(text)
        self.insp_mud.setText(text if mud is not None else "Waiting for an active recipe.")
        self.mud_level = mud["level"] if mud else None
        self.update_target()

    # ----- a recipe and target from Prediction ---------------------------------------------------------
    def receive(self, recipe=None, target_hex=None, target_lab=None, note=""):
        """Fill the slots with `recipe`, [(number, percentage)], and show how close it is to the target."""
        self.discard()
        self.mix_error.setText("")
        self.saved_label.setText("")
        self.preset_combo.setCurrentIndex(0)
        recipe = list(recipe or [])[:SLOT_COUNT]
        for i, r in enumerate(self.slot_rows):
            number, pct = recipe[i] if i < len(recipe) else (None, 0)
            r.clear()
            r.set_values(number, pct)
        self.target = (target_hex, tuple(target_lab or color_guess.hex_to_lab(target_hex))) if target_hex else None
        if self.target:
            self.target_note.setText(f"Target: {note or target_hex}")
            set_swatch(self.target_swatch, target_hex)
            self.pins[1] = None
            self.pin_panels[1].show_target(target_hex, self.target[1])
        self.start_delta = None
        self.update_inspector()
        self.start_delta = self.delta
        self.update_target()

    def clear_target(self):
        self.target = self.start_delta = None
        if self.pin_panels[1].holds_target:
            self.pin_panels[1].clear()
        self.update_target()

    def update_target(self):
        self.target_row.setVisible(self.target is not None)
        self.delta = None
        if self.target is None:
            return
        ignore_custom = self.context.state.ignore_custom_colors
        try:
            with database.connection(self.context.db_path) as conn:
                mixed = mixing.preview_mix(conn, self.slots(), self.medium, ignore_custom, brand=self.brand)["hex"]
        except (mixing.MixError, sqlite3.Error):
            set_swatch(self.now_swatch, None)
            self.delta_label.setText("ΔE —")
            self.difference_label.setText("")
            self.delta_label.setStyleSheet("")
            return
        set_swatch(self.now_swatch, mixed)
        self.difference_label.setText(difference_text(self.target[1], lab_values(mixed)))
        self.delta = round(delta_e_to_lab(self.target[1], mixed), 1)
        tier, words = prediction.match_tier(self.delta)
        started = "" if self.start_delta is None else f"   (started at {self.start_delta})"
        self.delta_label.setText(f"{words} — ΔE {self.delta}{started}")
        self.delta_label.setStyleSheet(f"color: { {'good': '#3c9a5f', 'fair': '#d9a21b', 'rough': '#c0392b'}[tier]};")

    def _ingredients_or_none(self, conn, slots):
        """The filled slots as ingredients, or None when one cannot be resolved yet."""
        try:
            return mixing.slots_to_ingredients(conn, slots, self.medium,
                                               ignore_custom=self.context.state.ignore_custom_colors,
                                               brand=self.brand)[0]
        except mixing.MixError:
            return None

    def prepare_batch(self):
        """The grams of each paint in the slots, for a batch of a chosen weight."""
        self.mix_error.setText("")
        try:
            with database.connection(self.context.db_path) as conn:
                ingredients = mixing.slots_to_ingredients(conn, self.slots(), self.medium,
                                                          ignore_custom=self.context.state.ignore_custom_colors,
                                                          brand=self.brand)[0]
        except mixing.MixError as exc:
            self.mix_error.setText(str(exc))
            return
        except sqlite3.Error as exc:
            self.mix_error.setText(f"Could not read the database: {exc}")
            return
        if not ingredients:
            self.mix_error.setText("No slots filled in -- nothing to prepare.")
            return
        from colorbench.qt.batch_dialog import BatchDialog      # it takes its swatches from this module
        self._run_dialog(BatchDialog(ingredients, self))

    # ----- mix ---------------------------------------------------------------------------------------------
    def mix(self):
        self.mix_error.setText("")
        self.saved_label.setText("")
        self.show_in_library_button.hide()
        self.view_card_button.hide()
        try:
            ignore_custom = self.context.state.ignore_custom_colors
            with database.connection(self.context.db_path) as conn:
                result = mixing.preview_mix(conn, self.slots(), self.medium, ignore_custom, brand=self.brand)
        except mixing.MixError as exc:
            self.mix_error.setText(str(exc))
            self.result_box.hide()
            self.last_result = None
            self.insp_result.setText("Press Mix to calculate a result.")
            return None
        except sqlite3.Error as exc:
            self.mix_error.setText(f"Could not read the database: {exc}")
            return None
        self.last_result = result
        self.mixed_slots = self.slots()
        self.mixed_ignore_custom = ignore_custom     # Save must recompute the way the shown result was
        set_swatch(self.result_swatch, result["hex"])
        self.result_name.setText(result["name"])
        self.result_hex.setText(result["hex"])
        i = self.result_family.findData(result["family"])
        if i >= 0:
            self.result_family.setCurrentIndex(i)
        L, a, b = lab_values(result["hex"])
        self.insp_result.setText(f"Hex  {result['hex']}\nRGB  {rgb_text(result['hex'])}\n"
                                 f"Lab  {L:.1f} · {a:.1f} · {b:.1f}\nL*  {L:.1f}")
        for w in (self.result_name, self.result_family, self.add_button, self.save_to_project):
            w.setEnabled(True)
        self.save_to_project.setChecked(False)
        self.result_box.show()
        return result

    def discard(self):
        self.result_box.hide()
        self.last_result = None
        self.insp_result.setText("Press Mix to calculate a result.")

    # ----- save -----------------------------------------------------------------------------------------------
    def _save(self, slots, name, family, to_project, ignore_custom):
        """Save through the core. Returns the result dict, or None (message shown by the caller via exception)."""
        with database.connection(self.context.db_path) as conn:
            return mixing.save_mix(conn, slots, self.medium, self.brand, name_override=name,
                                   family_override=family, save_to_project=to_project,
                                   ignore_custom=ignore_custom)

    @staticmethod
    def _saved_text(res):
        extra = ""
        if res["added_to_basic"]:
            extra += " Also added to the Palette."
        if res["added_to_project"]:
            extra += f" Also saved to {res['added_to_project']}."
        return f"Saved as #{res['number']} — {res['name']}. You can rename or edit it any time from the Library.{extra}"

    def add_to_library(self):
        self.mix_error.setText("")
        if self.last_result is None:
            return None
        try:
            res = self._save(self.slots(), self.result_name.text().strip(), self.result_family.currentData() or "",
                             self.save_to_project.isChecked(), self.mixed_ignore_custom)
        except mixing.MixError as exc:
            self.mix_error.setText(str(exc))
            return None
        except sqlite3.Error as exc:
            self.mix_error.setText(f"The mix was not saved: {exc}")
            return None
        self.result_name.setText(res["name"])
        for w in (self.result_name, self.result_family, self.add_button, self.save_to_project):
            w.setEnabled(False)
        self.saved_label.setText(self._saved_text(res))
        self._saved_number = res["number"]
        self.show_in_library_button.show()
        self.view_card_button.show()
        return res

    def _view_card(self):
        if self._saved_number and self.context.navigator:
            self.context.navigator("card", number=self._saved_number)

    def _show_saved(self):
        if self._saved_number and self.context.navigator:
            self.context.navigator("library", number=self._saved_number)

    # ----- pin / keep -----------------------------------------------------------------------------------------------
    def pin(self, slot):
        """Pin what is in the slots now, mixing it first unless the result on show is already that."""
        if self.last_result is None or self.mixed_slots != self.slots() \
                or self.mixed_ignore_custom != self.context.state.ignore_custom_colors:
            if self.mix() is None:
                return
        pin = {"slot": slot, "hex": self.last_result["hex"], "name": self.result_name.text().strip() or self.last_result["name"],
               "family": self.result_family.currentData() or "", "slots": self.slots(), "saved": False,
               "ignore_custom": self.mixed_ignore_custom}
        self.pins[slot] = pin
        self.pin_panels[slot].show_pin(pin)
        QApplication.processEvents()                  # let the panel take its size before scrolling to it
        self.scroll.ensureWidgetVisible(self.pin_box)

    def _ask_project(self, project_name):
        """True = also save to the project, False = just the library, None = cancel."""
        box = QMessageBox(QMessageBox.Icon.Question, "Also save to project?",
                          f"Also save this color to {project_name}?", QMessageBox.StandardButton.NoButton, self)
        yes = box.addButton("Yes, also save", QMessageBox.ButtonRole.YesRole)
        no = box.addButton("No, just the library", QMessageBox.ButtonRole.NoRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        clicked = box.clickedButton()
        return True if clicked is yes else False if clicked is no else None

    def keep_pin(self, slot):
        pin, panel = self.pins.get(slot), self.pin_panels[slot]
        if pin is None or pin["saved"]:
            return None
        to_project = False
        if self.project:
            to_project = self._ask_project(self.project["name"])
            if to_project is None:
                return None
        try:
            res = self._save(pin["slots"], pin["name"], pin["family"], to_project, pin["ignore_custom"])
        except mixing.MixError as exc:
            panel.message.setText(str(exc))
            return None
        except sqlite3.Error as exc:
            panel.message.setText(f"This mix was not saved: {exc}")
            return None
        pin["saved"], pin["name"] = True, res["name"]
        panel.keep_button.setText("Kept")
        panel.keep_button.setEnabled(False)
        panel.message.setText(self._saved_text(res))
        return res

    # ----- seams, shared flag -----------------------------------------------------------------------------------------
    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _show_context(self):
        setting = "basic" if self.basic_only else "library"
        try:
            with database.connection(self.context.db_path) as conn:
                pool = core_palette.pool_label(conn, setting, self.brand, self.medium,
                                               self.context.state.ignore_custom_colors)
        except sqlite3.Error:
            return
        self.context_label.setText(f"Working in: {self.medium} · {self.brand}   |   Searching: {pool}   |   change on Library / Settings")

    def _on_ignore_toggled(self, checked):
        self.context.state.ignore_custom_colors = checked

    def _on_state_ignore_changed(self, value):
        if self.ignore_custom.isChecked() != value:
            self.ignore_custom.setChecked(value)
        self._show_context()
        self.update_inspector()              # the correction behind the mud check follows the checkbox
