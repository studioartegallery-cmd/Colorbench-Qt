# rev 1.2
"""
colorbench/qt/compare_page.py

The Compare page: any two colors head to head, from any brand or medium, library,
custom or extracted, or a typed hex. Shows both swatches with their Munsell
notation, Lab values with their differences, and the CIEDE2000 distance on a
0-20 scale. The two "Compare as Color 1 / 2" choices made elsewhere in the app
are picked up when the page is shown.
"""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from colorbench.core import palette as core_palette
from colorbench.core import compare as core_compare
from colorbench.core import database, settings as core_settings
from colorbench.qt import gamut
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.qt.mixer_page import set_swatch, swatch

DE_BAR_MAX = 20


class CompareColorPicker(ColorPickerDialog):
    """The shared searchable picker, with Brand and Family filters above the list."""

    def __init__(self, search, brands, families, brand="", parent=None):
        self._initial_brand = brand

        def run_search(text):
            # called once by the base class before the filters exist
            if hasattr(self, "brand_filter"):
                return search(text, self.brand_filter.currentData() or "", self.family_filter.currentData() or "")
            return search(text, self._initial_brand, "")
        super().__init__(run_search, title="Choose a color", confirm_text="Use this color", parent=parent)
        self.brand_filter = QComboBox()
        self.family_filter = QComboBox()
        self.brand_filter.addItem("All brands", "")
        for b in brands:
            self.brand_filter.addItem(b, b)
        self.family_filter.addItem("All families", "")
        for f in families:
            self.family_filter.addItem(f.capitalize(), f)
        self.brand_filter.setCurrentIndex(max(0, self.brand_filter.findData(brand)))
        row = QHBoxLayout()
        row.addWidget(self.brand_filter, 1)
        row.addWidget(self.family_filter, 1)
        self.layout().insertLayout(0, row)
        self.brand_filter.currentIndexChanged.connect(lambda _i: self.reload())
        self.family_filter.currentIndexChanged.connect(lambda _i: self.reload())
        self.reload()


class SidePanel(QGroupBox):
    """One of the two colors: swatch, name, details, Munsell, a Choose button and a hex box."""

    def __init__(self, caption):
        super().__init__(caption)
        self.color = None
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.swatch = swatch(64)
        info = QVBoxLayout()
        self.name = QLabel("Nothing chosen")
        nf = self.name.font(); nf.setBold(True); self.name.setFont(nf)
        self.meta = QLabel("Library color or direct Hex")
        self.meta.setEnabled(False)
        self.munsell = QLabel("")
        info.addWidget(self.name); info.addWidget(self.meta); info.addWidget(self.munsell); info.addStretch(1)
        self.choose_button = QPushButton("Choose Color")
        row.addWidget(self.swatch); row.addLayout(info, 1); row.addWidget(self.choose_button, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(row)
        hex_row = QHBoxLayout()
        self.hex_input = QLineEdit()
        self.hex_input.setPlaceholderText("#RRGGBB")
        self.hex_input.setMaximumWidth(130)
        self.use_button = QPushButton("Use")
        hex_row.addWidget(QLabel("or Hex"))
        hex_row.addWidget(self.hex_input)
        hex_row.addWidget(self.use_button)
        hex_row.addStretch(1)
        lay.addLayout(hex_row)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #c0392b;")
        lay.addWidget(self.error)

    def show_color(self, color):
        self.color = color
        set_swatch(self.swatch, color["hex_value"], gamut.display_hex(color) if color.get("number") else None)
        if color["number"] is None:
            self.name.setText("Custom hex")
            self.meta.setText(color["hex_value"])
        else:
            self.name.setText(color["name"])
            brand = f" · {color['brand']}" if color["brand"] else ""
            self.meta.setText(f"#{color['number']}{brand} · {color['hex_value']}")
        # the catalog's own notation when it has one, else computed from the hex
        self.munsell.setText(color["munsell"] or core_compare.munsell_of(color["hex_value"]) or "No Munsell for this reading")
        self.error.setText("")


class ComparePage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.basic_only = False
        self.report = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        head = QHBoxLayout()
        title = QLabel("Compare")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(QLabel("ΔE 2000 · D65 / 10°"))
        outer.addLayout(head)
        self.subtitle = QLabel()
        self.subtitle.setWordWrap(True)
        self.subtitle.setEnabled(False)
        outer.addWidget(self.subtitle)
        row = QHBoxLayout()
        self.sides = (SidePanel("Color 1"), SidePanel("Color 2"))
        row.addWidget(self.sides[0]); row.addWidget(self.sides[1])
        outer.addLayout(row)

        self.empty_note = QLabel("Choose two colors to compare them.")
        self.empty_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_note.setEnabled(False)
        outer.addWidget(self.empty_note)

        self.stage = QWidget()
        st = QVBoxLayout(self.stage)
        st.setContentsMargins(0, 0, 0, 0)
        split = QHBoxLayout()
        self.split_swatches, self.split_munsell = [], []
        for _ in range(2):
            col = QVBoxLayout()
            lab = QLabel("")
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sw = QFrame(); sw.setMinimumHeight(150)
            col.addWidget(lab); col.addWidget(sw, 1)
            split.addLayout(col, 1)
            self.split_swatches.append(sw); self.split_munsell.append(lab)
        card = QGroupBox("ΔE 2000   ·   D65 | 10°")
        cl = QVBoxLayout(card)
        self.de_value = QLabel("—")
        df = self.de_value.font(); df.setBold(True); df.setPointSizeF(df.pointSizeF() + 12); self.de_value.setFont(df)
        self.de_bar = QProgressBar()
        self.de_bar.setRange(0, 1000)
        self.de_bar.setTextVisible(False)
        self.de_bar.setFixedHeight(8)
        scale = QHBoxLayout(); scale.addWidget(QLabel("0")); scale.addStretch(1); scale.addWidget(QLabel(f"{DE_BAR_MAX}+"))
        cl.addWidget(self.de_value); cl.addWidget(self.de_bar); cl.addLayout(scale)
        card.setFixedWidth(230)
        split.addWidget(card)
        st.addLayout(split)
        grid = QGridLayout()
        self.cells = {}
        for c, head_text in enumerate(("", "Color 1", "Color 2", "Δ")):
            grid.addWidget(QLabel(head_text), 0, c)
        for r, key in enumerate(("L", "a", "b"), start=1):
            grid.addWidget(QLabel(key), r, 0)
            for c, which in enumerate(("c1", "c2", "d"), start=1):
                lab = QLabel("")
                grid.addWidget(lab, r, c)
                self.cells[(key, which)] = lab
        st.addLayout(grid)
        outer.addWidget(self.stage)
        outer.addStretch(1)
        self.stage.hide()

        for i, side in enumerate(self.sides):
            side.choose_button.clicked.connect(lambda _c=False, i=i: self.choose(i))
            side.use_button.clicked.connect(lambda _c=False, i=i: self.use_hex(i))
            side.hex_input.returnPressed.connect(lambda i=i: self.use_hex(i))

    # ----- loading -----------------------------------------------------------------------------------------
    def refresh(self):
        try:
            with database.connection(self.context.db_path) as conn:
                s = core_settings.get_settings(conn)
                self.basic_only = s["prediction_pool"] == "basic"
                if self.context.state.compare_brand is None:
                    from colorbench.core import library
                    brand = library.read_context(conn)[1]
                    self.context.state.compare_brand = "" if not brand or brand == "All" else brand
                slots = core_compare.get_slots(conn)
                pool = core_palette.pool_label(conn, s["prediction_pool"], palette_name="Basic set only")
        except sqlite3.Error as exc:
            self.subtitle.setText(f"Could not read the database: {exc}")
            return
        self.subtitle.setText("Compare any two colors across brands, mediums, library colors, custom colors, extracted colors "
                              f"or direct hex values.   Global color pool: {pool}")
        for i, key in enumerate(("slot1", "slot2")):
            if slots[key] is not None:
                self.set_number(i, slots[key]["number"])

    def set_number(self, index, number):
        """Put a library color on one side (used by the picker and by Compare as Color 1 / 2)."""
        try:
            with database.connection(self.context.db_path) as conn:
                record = core_compare.color_record(conn, number)
        except sqlite3.Error:
            return
        if record is not None:
            self.sides[index].show_color(record)
            self.update_stage()

    def show_color(self, number):
        """Navigation hand-off: put this color in the first empty side (side 2 if both are full)."""
        index = 0 if self.sides[0].color is None else 1 if self.sides[1].color is None else 1
        self.set_number(index, number)

    # ----- choosing ---------------------------------------------------------------------------------------------
    def choose(self, index):
        try:
            with database.connection(self.context.db_path) as conn:
                brands, families = core_compare.brands(conn), [f["name"] for f in core_settings.families(conn)]
        except sqlite3.Error:
            return

        def search(text, brand, family):
            self.context.state.compare_brand = brand
            try:
                with database.connection(self.context.db_path) as conn:
                    return core_compare.candidates(conn, brand, family, self.basic_only, text)
            except sqlite3.Error:
                return []
        dialog = CompareColorPicker(search, brands, families, self.context.state.compare_brand or "", self)
        if self._run_dialog(dialog) and dialog.chosen:
            self.set_number(index, dialog.chosen)

    def use_hex(self, index):
        side = self.sides[index]
        record = core_compare.typed_hex(side.hex_input.text())
        if record is None:
            side.error.setText("Enter a valid 6-digit hex, like #A3C29B.")
            return
        side.show_color(record)
        self.update_stage()

    # ----- the comparison ------------------------------------------------------------------------------------------------
    def update_stage(self):
        c1, c2 = self.sides[0].color, self.sides[1].color
        if c1 is None or c2 is None:
            return
        try:
            report = core_compare.compare_colors(c1["hex_value"], c2["hex_value"])
        except ValueError:
            return
        self.report = report
        self.empty_note.hide()
        self.stage.show()
        for i, (c, info) in enumerate(((c1, report["color1"]), (c2, report["color2"]))):
            set_swatch(self.split_swatches[i], c["hex_value"], gamut.display_hex(c) if c.get("number") else None)
            self.split_munsell[i].setText(info["munsell"] or "No Munsell for this reading")
        for key in ("L", "a", "b"):
            v1, v2 = report["color1"][key], report["color2"][key]
            self.cells[(key, "c1")].setText(str(v1))
            self.cells[(key, "c2")].setText(str(v2))
            self.cells[(key, "d")].setText(f"{abs(v1 - v2):.2f}")
        de = report["delta_e"]
        self.de_value.setText(f"{de:.2f}")
        self.de_bar.setValue(int(max(0, min(1, de / DE_BAR_MAX)) * 1000))
        # a completed pair uses up the "Compare as Color 1 / 2" choices, so the next pick starts fresh
        try:
            with database.connection(self.context.db_path) as conn:
                core_compare.reset_slots(conn)
        except sqlite3.Error:
            pass

    # ----- seam ----------------------------------------------------------------------------------------------------------------
    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted
