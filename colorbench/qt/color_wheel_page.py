# rev 1.3
"""
colorbench/qt/color_wheel_page.py

The Color Wheel page: a big HSV disc (hue around, saturation outward, the Brightness
control sets the value), a hex box that places a marker on it, click-to-read, mouse-wheel
zoom toward the cursor and drag to pan, and Add to Library, which creates the clicked color
with a predicted recipe from the working brand.
"""

import math
import sqlite3

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from colorbench.qt import panels
from colorbench.core import color_wheel, database, library
from colorbench.core import settings as core_settings
from colorbench.qt.mixer_page import set_swatch, swatch

MIN_RADIUS = 300 * 0.36        # the web page's 300 px minimum, 8000 px maximum
MAX_RADIUS = 8000 * 0.36
ZOOM_STEP = 1.12
DRAG_THRESHOLD = 3             # pixels; less than this is a click, not a pan


class WheelCanvas(QWidget):
    """The disc, its marker, zoom and pan. Emits nothing: the page reads `picked`."""

    def __init__(self, on_pick):
        super().__init__()
        self.on_pick = on_pick
        self.value = 1.0
        self.marker = None              # (hue, saturation) or None
        self.radius = 200.0
        self.center = QPointF(250, 250)
        self._fitted = False
        self._press = None              # {"pos", "center", "moved"}
        self.setMinimumSize(320, 320)
        self.setMouseTracking(False)
        self.setCursor(Qt.CursorShape.CrossCursor)

    # ----- view ---------------------------------------------------------------------------------------
    def fit(self):
        """Default size and position: the disc centred, filling the page."""
        self.radius = max(MIN_RADIUS, min(self.width(), self.height()) / 2 * 0.92)
        self.center = QPointF(self.width() / 2, self.height() / 2)
        self._fitted = True
        self.update()

    def resizeEvent(self, event):
        if not self._fitted:
            self.fit()
        else:
            delta = QPointF(event.size().width() - event.oldSize().width(),
                            event.size().height() - event.oldSize().height()) / 2
            if event.oldSize().width() > 0:
                self.center += delta
        super().resizeEvent(event)

    def zoom(self, factor, anchor=None):
        """Scale the disc, keeping the point under `anchor` where it is."""
        anchor = anchor if anchor is not None else self.center
        new_radius = min(max(self.radius * factor, MIN_RADIUS), MAX_RADIUS)
        ratio = new_radius / self.radius
        self.center = anchor - (anchor - self.center) * ratio
        self.radius = new_radius
        self.update()

    def set_value(self, value):
        self.value = value
        self.update()

    def set_marker(self, hs):
        self.marker = hs
        self.update()

    def marker_point(self):
        if self.marker is None:
            return None
        dx, dy = color_wheel.position_of(self.marker[0], self.marker[1], self.radius)
        return QPointF(self.center.x() + dx, self.center.y() + dy)

    def hs_at(self, point):
        return color_wheel.point_to_hs(point.x() - self.center.x(), point.y() - self.center.y(), self.radius)

    # ----- painting -----------------------------------------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, r = self.center, self.radius
        rect = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        # Hue runs clockwise from the top; Qt's conical gradient runs counter-clockwise from 3 o'clock.
        hue = QConicalGradient(c, 90)
        for k in range(7):
            hue.setColorAt(k / 6, QColor.fromHslF(((360 - 60 * k) % 360) / 360, 1.0, 0.5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(hue)
        p.drawEllipse(rect)
        sat = QRadialGradient(c, r)
        sat.setColorAt(0, QColor(255, 255, 255, 255))
        sat.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(sat)
        p.drawEllipse(rect)
        if self.value < 1:
            p.setBrush(QColor(0, 0, 0, round((1 - self.value) * 255)))
            p.drawEllipse(rect)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 38), 1))
        p.drawEllipse(rect)
        point = self.marker_point()
        if point is not None:
            p.setPen(QPen(QColor("white"), 3))
            p.drawEllipse(point, 9, 9)
            p.setPen(QPen(QColor("#222222"), 1.5))
            p.drawEllipse(point, 10.5, 10.5)
            p.drawEllipse(point, 7.5, 7.5)
        p.end()

    # ----- mouse --------------------------------------------------------------------------------------
    def wheelEvent(self, event):
        self.zoom(ZOOM_STEP if event.angleDelta().y() > 0 else 1 / ZOOM_STEP, event.position())
        event.accept()

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._press = {"pos": event.position(), "center": QPointF(self.center),
                           "moved": False, "ctrl": bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)}

    def mouseMoveEvent(self, event):
        if self._press is None:
            return
        delta = event.position() - self._press["pos"]
        if abs(delta.x()) > DRAG_THRESHOLD or abs(delta.y()) > DRAG_THRESHOLD:
            self._press["moved"] = True
        if self._press["moved"]:
            self.center = self._press["center"] + delta
            self.update()

    def mouseReleaseEvent(self, event):
        press, self._press = self._press, None
        if press is None or press["moved"] or press["ctrl"] or event.button() != Qt.MouseButton.LeftButton:
            return
        self.click_at(event.position())

    def click_at(self, point):
        hs = self.hs_at(point)
        if hs is not None:
            self.on_pick(*hs)


class ColorWheelPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.medium, self.brand = "Acrylic", ""
        self.value = 1.0                # HSV value, 0.01-1
        self.hs = None                  # (hue, saturation) placed by the hex box or a click
        self.original_hex = None
        self.added_number = None

        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        panel = QVBoxLayout()
        title = QLabel("Color Wheel")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        panel.addWidget(title)
        sub = QLabel("Every hue at a glance, and where a given Hex sits among them")
        sub.setEnabled(False)
        sub.setWordWrap(True)
        panel.addWidget(sub)

        self.swatch = swatch(150)
        panel.addWidget(self.swatch, 0, Qt.AlignmentFlag.AlignLeft)

        hexbox = QGroupBox("Hex color")
        hl = QVBoxLayout(hexbox)
        row = QHBoxLayout()
        self.hex_input = QLineEdit()
        self.hex_input.setPlaceholderText("#RRGGBB")
        self.hex_input.setMaxLength(7)
        row.addWidget(self.hex_input, 1)
        hl.addLayout(row)
        row = QHBoxLayout()
        self.add_button = QPushButton("Add to Library")
        self.add_button.setEnabled(False)
        self.reset_view_button = QPushButton("Reset size && position")
        row.addWidget(self.add_button); row.addWidget(self.reset_view_button)
        hl.addLayout(row)
        self.hex_error = QLabel("")
        self.hex_error.setStyleSheet("color: #c85850;")
        self.hex_error.setWordWrap(True)
        self.add_status = QLabel("")
        self.add_status.setStyleSheet("color: #43a967;")
        self.add_status.setWordWrap(True)
        self.view_button = QPushButton("Show in Library")
        self.view_button.hide()
        self.card_button = QPushButton("View Color Card")
        self.card_button.hide()
        for w in (self.hex_error, self.add_status, self.view_button, self.card_button):
            hl.addWidget(w)
        panel.addWidget(hexbox)

        bright = QGroupBox("Brightness · HSV Value")
        bl = QHBoxLayout(bright)
        self.brightness = QComboBox()
        for pct in color_wheel.BRIGHTNESS_PRESETS:
            self.brightness.addItem(f"{pct}%", pct)
        self.brightness.addItem("Custom…", "custom")
        self.custom = QSpinBox()
        self.custom.setRange(1, 100)
        self.custom.setValue(100)
        self.custom.hide()
        self.pct_sign = QLabel("%")
        self.pct_sign.hide()
        self.reset_hex_button = QPushButton("↩ Reset to original hex")
        self.reset_hex_button.hide()
        for w in (self.brightness, self.custom, self.pct_sign, self.reset_hex_button):
            bl.addWidget(w)
        panel.addWidget(bright)

        about_wheel = QVBoxLayout()
        self.readout = QLabel("Click anywhere on the wheel to read its Hex, hue, and saturation.")
        self.readout.setWordWrap(True)
        about_wheel.addWidget(self.readout)
        note = QLabel(
            "This disc plots hue (the angle) and saturation (the distance from the center); brightness is the third "
            "dimension a flat disc can't show, which is what the control above is for. This is HSV's \"Value\", not "
            "colorimetric lightness. At 100% the disc can only reach colors where red, green or blue is maxed out; "
            "lowering the brightness reaches colors like navy and dark olive, though any one setting is still a 2D "
            "slice, not the whole cube.\n\nMouse wheel: zoom toward the cursor · drag (or Ctrl+drag): move.")
        note.setWordWrap(True)
        note.setEnabled(False)
        about_wheel.addWidget(note)
        panel.addWidget(panels.boxed(about_wheel))
        panel.addStretch(1)
        holder = QWidget(); holder.setLayout(panel)
        side = QScrollArea()                 # a short window scrolls the column instead of squashing its text
        side.setWidgetResizable(True)
        side.setFrameShape(QFrame.Shape.NoFrame)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side.setWidget(holder)
        side.setFixedWidth(340 + side.verticalScrollBar().sizeHint().width())
        outer.addWidget(side)

        self.canvas = WheelCanvas(self.pick)
        frame = panels.mark(QFrame())
        fl = QVBoxLayout(frame); fl.setContentsMargins(0, 0, 0, 0); fl.addWidget(self.canvas)
        outer.addWidget(frame, 1)

        self.hex_input.textEdited.connect(self._hex_edited)
        self.brightness.currentIndexChanged.connect(self._brightness_changed)
        self.custom.valueChanged.connect(self._custom_changed)
        self.reset_hex_button.clicked.connect(self.reset_hex)
        self.reset_view_button.clicked.connect(self.canvas.fit)
        self.add_button.clicked.connect(self.add_to_library)
        self.view_button.clicked.connect(self._show_in_library)
        self.card_button.clicked.connect(self._view_card)
        set_swatch(self.swatch, None)

    # ----- loading ------------------------------------------------------------------------------------
    def refresh(self):
        try:
            with database.connection(self.context.db_path) as conn:
                index = library.LibraryIndex.build(library.load_colors(conn))
                self.medium, self.brand = library.working_context(conn, index)
        except sqlite3.Error as exc:
            self.hex_error.setText(f"Could not read the database: {exc}")

    def show_color(self, number):
        """Navigation hand-off: place this library color's hex on the wheel."""
        try:
            with database.connection(self.context.db_path) as conn:
                row = conn.execute("SELECT hex_value FROM colors WHERE number = ?", (number,)).fetchone()
        except sqlite3.Error:
            return
        if row and row["hex_value"]:
            self.use_hex(row["hex_value"])

    # ----- hex box and brightness -----------------------------------------------------------------------------
    def use_hex(self, text):
        self.hex_input.setText(text)
        self._hex_edited(text)

    def _hex_edited(self, raw):
        self.added_number = None
        self.add_status.setText("")
        self.view_button.hide()
        self.card_button.hide()
        if raw.strip() == "":
            self.hex_error.setText("")
            self.hs = None
            self.original_hex = None
            self.reset_hex_button.hide()
            self.canvas.set_marker(None)
            set_swatch(self.swatch, None)
            self.add_button.setEnabled(False)
            return
        norm = color_wheel.normalise_hex(raw)
        if norm is None:
            self.hex_error.setText("Enter a hex color like #3A7CB4.")
            self.add_button.setEnabled(False)
            return
        self.hex_error.setText("")
        self.hex_input.setText(norm)
        h, s, v = color_wheel.hex_to_hsv(norm)
        self.hs = (h, s)
        self.original_hex = norm
        self.reset_hex_button.hide()
        self._sync_brightness_from_value(v)
        self.canvas.set_marker(self.hs)
        set_swatch(self.swatch, norm)
        self.add_button.setEnabled(True)

    def _sync_brightness_from_value(self, v):
        """Show a typed color's own brightness in the control, then apply it."""
        exact = color_wheel.clamp_value(v)
        kind, pct = color_wheel.brightness_choice(exact)
        self.brightness.blockSignals(True)
        self.custom.blockSignals(True)
        self.brightness.setCurrentIndex(self.brightness.findData(pct if kind == "preset" else "custom"))
        self.custom.setVisible(kind == "custom")
        self.pct_sign.setVisible(kind == "custom")
        if kind == "custom":
            self.custom.setValue(pct)
        self.brightness.blockSignals(False)
        self.custom.blockSignals(False)
        self._apply_brightness(exact)

    def _apply_brightness(self, fraction):
        self.value = color_wheel.clamp_value(fraction)
        self.canvas.set_value(self.value)
        if self.hs is not None:
            new_hex = color_wheel.hsv_to_hex(self.hs[0], self.hs[1], self.value)
            self.hex_input.setText(new_hex)
            set_swatch(self.swatch, new_hex)
            self.reset_hex_button.setVisible(bool(self.original_hex) and new_hex != self.original_hex)
            self.add_button.setEnabled(True)

    def _brightness_changed(self):
        data = self.brightness.currentData()
        custom = data == "custom"
        self.custom.setVisible(custom)
        self.pct_sign.setVisible(custom)
        self._apply_brightness((self.custom.value() if custom else data) / 100)

    def _custom_changed(self, pct):
        self._apply_brightness(pct / 100)

    def reset_hex(self):
        if self.original_hex:
            self.use_hex(self.original_hex)

    # ----- picking from the disc ------------------------------------------------------------------------------------
    def pick(self, hue, sat):
        hex_value = color_wheel.hsv_to_hex(hue, sat, self.value)
        self.readout.setText(f"Clicked: {hex_value}  (hue {round(hue) % 360}°, saturation {round(sat * 100)}%)")
        self.hex_input.setText(hex_value)
        self.hex_error.setText("")
        self.added_number = None
        self.add_status.setText("")
        self.view_button.hide()
        self.card_button.hide()
        self.hs = (hue, sat)
        self.original_hex = hex_value
        self.reset_hex_button.hide()
        self.canvas.set_marker(self.hs)
        set_swatch(self.swatch, hex_value)
        self.add_button.setEnabled(True)

    # ----- Add to Library --------------------------------------------------------------------------------------------------
    def add_to_library(self):
        hex_value = color_wheel.normalise_hex(self.hex_input.text())
        if hex_value is None:
            return
        self.add_status.setText("")
        self.hex_error.setText("")
        self.view_button.hide()
        self.card_button.hide()
        try:
            with database.connection(self.context.db_path) as conn:
                s = core_settings.get_settings(conn)
                result = color_wheel.add_to_library(
                    conn, hex_value, self.brand, self.medium, ignore_custom=self.context.state.ignore_custom_colors,
                    basic_only=s["prediction_pool"] == "basic")
        except color_wheel.WheelError as exc:
            self.hex_error.setText(str(exc))
            return
        except sqlite3.Error as exc:
            self.hex_error.setText(f"Could not save this color: {exc}")
            return
        self.added_number = result["number"]
        self.add_status.setText(f"Added #{result['number']} — {result['name']} to the library. "
                                f"Its recipe mixes to {result['hex']}, the closest the brand's paints get.")
        self.view_button.show()
        self.card_button.show()

    def _view_card(self):
        if self.added_number and self.context.navigator:
            self.context.navigator("card", number=self.added_number)

    def _show_in_library(self):
        if self.added_number and self.context.navigator:
            self.context.navigator("library", number=self.added_number)
