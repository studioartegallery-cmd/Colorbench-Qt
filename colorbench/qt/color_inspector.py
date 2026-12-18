# rev 1.5
"""
colorbench/qt/color_inspector.py

The Color Inspector panel: a swatch, the identity of one color, and three
grids (Color values, Paint properties, Record). Same fields, same order and
same "leave out what is empty" rule as the web inspector. Actions are added
by the page that hosts it (see `add_action`).
"""

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from colorbench.core.library import effective_medium
from colorbench.qt import gamut, panels
from color_guess import hex_to_lab


def hex_to_rgb_tuple(hex_value):
    h = (hex_value or "#808080").lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def format_when(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)).strftime("%-d %b %Y, %H:%M")
    except ValueError:
        return str(value)


def fields_for(c):
    """(section title, [(label, value, monospace)]) for one color dict, with
    empty values already dropped."""
    rgb = hex_to_rgb_tuple(c.get("hex_value"))
    if c.get("lab_l") is not None:
        lab = (c["lab_l"], c["lab_a"], c["lab_b"])
    else:
        lab = hex_to_lab(c.get("hex_value") or "#808080")
    color_values = [
        ("Hex", c.get("hex_value"), True),
        ("RGB", ", ".join(str(v) for v in rgb), True),
        ("Lab (D65)", " · ".join(f"{v:.1f}" for v in lab), True),
        ("Munsell", c.get("munsell"), True),
        ("Measured", c.get("measured_hex"), True),
        ("Electronic", c.get("electronic_hex"), True),
    ]
    paint = [
        ("Pigment", c.get("pigment_code"), True), ("Family", c.get("family"), False),
        ("Opacity", c.get("opacity"), False), ("Undertone", c.get("undertone"), False),
        ("Lightfastness", c.get("lightfastness"), False), ("Tint strength", c.get("tinting_strength"), False),
        ("Gloss", c.get("gloss"), False), ("Viscosity", c.get("viscosity"), False),
        ("Series", c.get("series"), False), ("Item number", c.get("item_number"), True),
    ]
    source = ("Image extraction" if c.get("is_extracted")
              else "Custom mix" if c.get("is_custom_mix") else "Manufacturer")
    record = [
        ("Brand", c.get("brand"), False), ("Medium", effective_medium(c.get("medium")), False),
        ("Created", format_when(c.get("created_at")), False),
        ("Verified", format_when(c.get("verified_at")), False), ("Source", source, False),
    ]
    keep = lambda rows: [r for r in rows if r[1] not in (None, "")]
    return [("Color values", keep(color_values)), ("Paint properties", keep(paint)), ("Record", keep(record))]


def badges_for(c):
    out = []
    if c.get("verified_at"):
        out.append("Verified")
    if c.get("is_custom_mix"):
        out.append("Custom mix")
    if c.get("is_extracted"):
        out.append("Extracted")
    if c.get("is_basic"):
        out.append("Basic set")
    return out


def origin_for(c):
    return " · ".join(str(x) for x in (c.get("pigment_code"), c.get("brand"), effective_medium(c.get("medium"))) if x)


class ColorInspector(QFrame):
    copied = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("colorInspector")
        panels.mark(self)
        self.setMinimumWidth(280)
        self.setMaximumWidth(360)
        self.color = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        heading = QLabel("COLOR INSPECTOR")
        f = heading.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() - 1); heading.setFont(f)
        outer.addWidget(heading)
        self.empty = QLabel("Select a color to inspect its technical record and actions.")
        self.empty.setWordWrap(True)
        self.empty.setObjectName("inspectorEmpty")
        outer.addWidget(self.empty)

        self.content = QScrollArea()
        self.content.setWidgetResizable(True)
        self.content.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.swatch = QFrame()
        self.swatch.setObjectName("inspectorSwatch")
        self.swatch.setMinimumHeight(110)
        self.swatch.setFrameShape(QFrame.Shape.Box)
        self.number_label = QLabel()
        self.number_label.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.name_label = QLabel()
        self.name_label.setObjectName("inspectorName")
        nf = self.name_label.font(); nf.setBold(True); nf.setPointSizeF(nf.pointSizeF() + 3); self.name_label.setFont(nf)
        self.name_label.setWordWrap(True)
        self.origin_label = QLabel()
        self.origin_label.setWordWrap(True)
        self.badges_label = QLabel()
        self.badges_label.setObjectName("inspectorBadges")
        for w in (self.swatch, self.number_label, self.name_label, self.origin_label, self.badges_label):
            self.body_layout.addWidget(w)
        self.sections = QVBoxLayout()
        self.body_layout.addLayout(self.sections)
        self.body_layout.addStretch(1)
        self.content.setWidget(body)
        outer.addWidget(self.content, 1)
        # Actions stay visible below the scrolling record, never scrolled away.
        self.actions = QGridLayout()
        self._action_count = 0
        self._conditional = []
        outer.addLayout(self.actions)
        self.message = QLabel("")          # a short notice from an action ("Saved to ...")
        self.message.setWordWrap(True)
        outer.addWidget(self.message)

        self.copy_button = self.add_action("Copy hex", self._copy_hex)
        self.clear()

    def add_action(self, text, callback, enabled_when=None, disabled_tip=""):
        """A button below the record. With `enabled_when`, a function of the shown color's dict: the button is
        enabled only while it returns true (and always disabled when nothing is shown)."""
        button = QPushButton(text)
        if enabled_when is not None:
            self._conditional.append((button, enabled_when, disabled_tip))
            button.setEnabled(False)
        button.clicked.connect(lambda _=False: callback())
        self.actions.addWidget(button, self._action_count // 2, self._action_count % 2)
        self._action_count += 1
        return button

    def clear(self):
        self.color = None
        for button, _, tip in self._conditional:
            button.setEnabled(False)
            button.setToolTip(tip)
        self.empty.setVisible(True)
        self.content.setVisible(False)

    def show_color(self, c):
        self.color = c
        for button, enabled_when, tip in self._conditional:
            ok = bool(enabled_when(c))
            button.setEnabled(ok)
            button.setToolTip("" if ok else tip)
        self.empty.setVisible(False)
        self.content.setVisible(True)
        hex_value = gamut.display_hex(c) or "#808080"
        self.swatch.setStyleSheet(f"QFrame#inspectorSwatch {{ background: {hex_value}; border: 1px solid palette(mid); border-radius: 6px; }}")
        self.number_label.setText(c["number"])
        self.name_label.setText(c["name"])
        self.origin_label.setText(origin_for(c))
        badges = badges_for(c)
        self.badges_label.setText("  ".join(f"[{b}]" for b in badges))
        self.badges_label.setVisible(bool(badges))
        self._clear_layout(self.sections)
        for title, rows in fields_for(c):
            if not rows:
                continue
            head = QLabel(title.upper())
            hf = head.font(); hf.setBold(True); hf.setPointSizeF(hf.pointSizeF() - 1); head.setFont(hf)
            self.sections.addWidget(head)
            grid = QGridLayout()
            grid.setColumnStretch(1, 1)
            for i, (label, value, mono) in enumerate(rows):
                k = QLabel(label); k.setEnabled(False)
                v = QLabel(str(value)); v.setWordWrap(True)
                v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                if mono:
                    v.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
                grid.addWidget(k, i, 0, Qt.AlignmentFlag.AlignTop)
                grid.addWidget(v, i, 1)
            holder = QWidget(); holder.setLayout(grid)
            self.sections.addWidget(holder)

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # deleteLater() alone leaves the old widget painted until the
                # event loop runs; detach it now so it can never overlap.
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _copy_hex(self):
        if self.color:
            QGuiApplication.clipboard().setText(self.color.get("hex_value") or "")
            self.copied.emit(self.color.get("hex_value") or "")
