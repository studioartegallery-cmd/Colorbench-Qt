# rev 1.3
"""
colorbench/qt/munsell_page.py

The Munsell page: browse the reference colors as in the Munsell book and ask Prediction for the mix that comes
closest. Pick a hue (strip, list or arrows), then a chip in its grid of value (light at the top) and chroma (dull at
the left), or type a notation such as "5R 4/12". One click shows the chip large; Find mix, a double click or Enter
opens Prediction, which searches at once with the working Medium and Brand.

The page draws for the active screen in Settings: a wide-gamut screen shows more chips than a standard one. A chip the
setting cannot show is drawn in the nearest color, marked ≈ with the RGB values painted; Find mix still aims at the
real chip.
"""

import sqlite3

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout,
    QWidget,
)

from colorbench.core import palette as core_palette
from colorbench.core import database, library, munsell_chips
from colorbench.core import settings as core_settings
from colorbench.qt import gamut, panels

MIN_CHIP, MAX_CHIP = 64, 104        # a chip is never smaller than this; the grid scrolls instead
GAP = 4
LEFT, TOP = 34, 26                  # room for the value numbers and the chroma numbers
PREVIEW = 260
START_HUE = "5R"


def rgb_label(hex_value):
    """"#FFAFA8" as "(255,175,168)"."""
    return "({},{},{})".format(*(int(hex_value[i:i + 2], 16) for i in (1, 3, 5)))


def _fitted(font, text, width, largest=12, smallest=7):
    """`font` at the largest pixel size, within the limits, at which `text` fits in `width`."""
    out = QFont(font)
    for size in range(largest, smallest - 1, -1):
        out.setPixelSize(size)
        if QFontMetrics(out).horizontalAdvance(text) <= width:
            break
    return out


class HueStrip(QWidget):
    """The 40 hues side by side; click one to open its page."""
    picked = Signal(str)

    def __init__(self):
        super().__init__()
        self.current, self.mode = START_HUE, None
        self.setMinimumHeight(34)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def hue_at(self, x):
        index = int(x * len(munsell_chips.HUES) / max(1, self.width()))
        return munsell_chips.HUES[min(len(munsell_chips.HUES) - 1, max(0, index))]

    def set_current(self, hue):
        self.current = hue
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        step = self.width() / len(munsell_chips.HUES)
        for index, hue in enumerate(munsell_chips.HUES):
            chosen = hue == self.current
            box = QRectF(index * step, 0 if chosen else 6, step - 1, self.height() if chosen else self.height() - 12)
            painter.fillRect(box, QColor(munsell_chips.typical(hue, self.mode)))
            if chosen:
                painter.setPen(QPen(self.palette().text().color(), 2))
                painter.drawRect(box.adjusted(1, 1, -1, -1))

    def mousePressEvent(self, event):
        self.picked.emit(self.hue_at(event.position().x()))

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            QToolTip.showText(event.globalPos(), self.hue_at(event.pos().x()), self)
            return True
        return super().event(event)


class ChipGrid(QWidget):
    """One hue page: value down, chroma across."""
    selected = Signal(object)        # a Chip
    activated = Signal(object)       # a Chip the person wants mixed

    def __init__(self):
        super().__init__()
        self.hue, self.columns, self.current, self.mode = START_HUE, (0,), None, None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def show_hue(self, hue, current=None):
        self.hue, self.columns, self.current = hue, munsell_chips.chromas(hue), current
        self.updateGeometry()
        self.setMinimumSize(self.minimumSizeHint())
        self.update()

    def minimumSizeHint(self):
        return QSize(LEFT + len(self.columns) * MIN_CHIP, TOP + len(munsell_chips.VALUES) * MIN_CHIP)

    def cell(self):
        return max(MIN_CHIP, min(MAX_CHIP, (self.width() - LEFT) // max(1, len(self.columns)),
                                 (self.height() - TOP) // len(munsell_chips.VALUES)))

    def rect_of(self, value, chroma):
        size = self.cell()
        x = LEFT + self.columns.index(chroma) * size
        y = TOP + munsell_chips.VALUES.index(value) * size
        return QRectF(x, y, size - GAP, size - GAP)

    def chip_at(self, point):
        size = self.cell()
        column, row = int((point.x() - LEFT) // size), int((point.y() - TOP) // size)
        if not (0 <= column < len(self.columns) and 0 <= row < len(munsell_chips.VALUES)):
            return None
        return munsell_chips.page(self.hue).get((munsell_chips.VALUES[row], self.columns[column]))

    def paintEvent(self, _event):
        painter = QPainter(self)
        size = self.cell()
        text, dim = self.palette().text().color(), self.palette().placeholderText().color()
        painter.setPen(text)
        for index, chroma in enumerate(self.columns):
            painter.drawText(QRectF(LEFT + index * size, 0, size - GAP, TOP - 4), Qt.AlignmentFlag.AlignCenter,
                             "N" if chroma == 0 else f"/{chroma}")
        for index, value in enumerate(munsell_chips.VALUES):
            painter.drawText(QRectF(0, TOP + index * size, LEFT - 8, size - GAP),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{value}/")
        for (value, chroma), chip in munsell_chips.page(self.hue).items():
            if chroma not in self.columns:
                continue
            box = self.rect_of(value, chroma)
            color, approximate = munsell_chips.drawn(chip, self.mode)
            painter.fillRect(box, QColor(color))
            painter.setPen(QPen(dim, 1))                # keeps the darkest chips visible on a dark window
            painter.drawRect(box.adjusted(0, 0, -1, -1))
            if approximate:                             # marked, so it is not taken for the real color
                ink = QColor("black" if chip.lab[0] > 55 else "white")
                painter.setPen(QPen(ink, 1, Qt.PenStyle.DashLine))
                painter.drawRect(box.adjusted(3, 3, -4, -4))
                painter.setPen(ink)
                upper, lower = box.adjusted(0, 0, 0, -box.height() / 2), box.adjusted(0, box.height() / 2, 0, 0)
                painter.drawText(upper, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, "≈")
                values, plain = rgb_label(color), painter.font()
                painter.setFont(_fitted(plain, values, box.width() - 7))
                painter.drawText(lower, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, values)
                painter.setFont(plain)
        if self.current is not None and self.current.hue == self.hue and self.current.chroma in self.columns:
            box = self.rect_of(self.current.value, self.current.chroma)
            painter.setPen(QPen(QColor("black"), 2))
            painter.drawRect(box.adjusted(2, 2, -2, -2))
            painter.setPen(QPen(QColor("white"), 2))
            painter.drawRect(box.adjusted(4, 4, -4, -4))
            painter.setPen(QPen(self.palette().text().color(), 2))
            painter.drawRect(box.adjusted(-1, -1, 1, 1))

    def choose(self, chip):
        if chip is None:
            return
        self.current = chip
        self.update()
        self.selected.emit(chip)

    def mousePressEvent(self, event):
        self.choose(self.chip_at(event.position()))

    def mouseDoubleClickEvent(self, event):
        chip = self.chip_at(event.position())
        if chip is not None:
            self.choose(chip)
            self.activated.emit(chip)

    def keyPressEvent(self, event):
        moves = {Qt.Key.Key_Left: (0, -1), Qt.Key.Key_Right: (0, 1), Qt.Key.Key_Up: (-1, 0), Qt.Key.Key_Down: (1, 0)}
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.current is not None:
            self.activated.emit(self.current)
        elif event.key() in moves:
            if self.current is None:
                return self.choose(munsell_chips.page(self.hue).get((5, 0)))
            down, across = moves[event.key()]
            row = munsell_chips.VALUES.index(self.current.value) + down
            column = self.columns.index(self.current.chroma) + across
            if 0 <= row < len(munsell_chips.VALUES) and 0 <= column < len(self.columns):
                self.choose(munsell_chips.page(self.hue).get((munsell_chips.VALUES[row], self.columns[column])))
        else:
            super().keyPressEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            chip = self.chip_at(event.pos())
            if chip is not None:
                note = " — approximate on your screen setting" if munsell_chips.drawn(chip, self.mode)[1] else ""
                QToolTip.showText(event.globalPos(), chip.notation + note, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)


def _hue_icon(hue, mode=None):
    pix = QPixmap(14, 14)
    pix.fill(QColor(munsell_chips.typical(hue, mode)))
    return QIcon(pix)


class MunsellPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.chip = None                 # the chip shown large
        self.mode = None                 # the active screen's gamut; None = standard
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 8)
        title = QLabel("Munsell")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        root.addWidget(title)
        self.context_label = QLabel("")
        root.addWidget(self.context_label)

        bar = QHBoxLayout()
        self.previous_button, self.next_button = QPushButton("◀"), QPushButton("▶")
        self.previous_button.setToolTip("Previous hue")
        self.next_button.setToolTip("Next hue")
        self.hue_box = QComboBox()
        for hue in munsell_chips.HUES:
            self.hue_box.addItem(_hue_icon(hue), hue, hue)
        self.go_input = QLineEdit()
        self.go_input.setPlaceholderText("5R 4/12")
        self.go_input.setMaximumWidth(170)
        self.go_button = QPushButton("Go")
        for widget in (QLabel("Hue"), self.previous_button, self.hue_box, self.next_button):
            bar.addWidget(widget)
        bar.addSpacing(24)
        bar.addWidget(QLabel("Go to"))
        bar.addWidget(self.go_input)
        bar.addWidget(self.go_button)
        self.go_message = QLabel("")
        bar.addWidget(self.go_message, 1)
        root.addLayout(bar)
        self.strip = HueStrip()
        root.addWidget(self.strip)

        body = QHBoxLayout()
        self.grid = ChipGrid()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidget(self.grid)
        body.addWidget(self.scroll, 1)

        side = QVBoxLayout()
        self.preview = QLabel("")
        self.preview.setFixedSize(PREVIEW, PREVIEW)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setWordWrap(True)
        side.addWidget(self.preview)
        self.name_label = QLabel("")
        nf = self.name_label.font(); nf.setBold(True); nf.setPointSizeF(nf.pointSizeF() + 5); self.name_label.setFont(nf)
        side.addWidget(self.name_label)
        self.hex_label = QLabel("")
        self.hex_label.setWordWrap(True)
        side.addWidget(self.hex_label)
        self.find_button = QPushButton("Find mix")
        self.find_button.setMinimumHeight(38)
        side.addWidget(self.find_button)
        note = QLabel("A screen only approximates a painted chip. Squares marked ≈ are colors your screen setting "
                      "(Settings → Screens) cannot show: you see the nearest one, and Find mix aims at the real chip.")
        note.setWordWrap(True)
        note.setEnabled(False)
        side.addWidget(note)
        side.addStretch(1)
        holder = panels.boxed(side)
        holder.setFixedWidth(PREVIEW + 24)
        body.addWidget(holder)
        root.addLayout(body, 1)

        self.strip.picked.connect(self.show_hue)
        self.hue_box.currentIndexChanged.connect(lambda i: self.show_hue(munsell_chips.HUES[i]))
        self.previous_button.clicked.connect(lambda: self.step_hue(-1))
        self.next_button.clicked.connect(lambda: self.step_hue(1))
        self.go_button.clicked.connect(self.go_to)
        self.go_input.returnPressed.connect(self.go_to)
        self.grid.selected.connect(self._show_chip)
        self.grid.activated.connect(lambda _chip: self.find_mix())
        self.find_button.clicked.connect(self.find_mix)
        self._show_chip(None)
        self.show_hue(START_HUE)

    def refresh(self):
        self._set_screen(gamut.mode())
        try:
            with database.connection(self.context.db_path) as conn:
                medium, brand = library.read_context(conn)
                pool = core_palette.pool_label(conn, core_settings.get_settings(conn)["prediction_pool"], brand, medium,
                                               self.context.state.ignore_custom_colors)
        except sqlite3.Error as exc:
            self.context_label.setText(f"Could not read the database: {exc}")
            return
        screen = core_settings.GAMUT_LABELS.get(self.mode, "standard")
        self.context_label.setText(f"Working in: {medium} · {brand}   |   Searching: {pool}   |   Screen: {screen}   |   "
                                   f"change on Library / Settings")

    def _set_screen(self, mode):
        if mode == self.mode:
            return
        self.mode = self.grid.mode = self.strip.mode = mode
        for index, hue in enumerate(munsell_chips.HUES):
            self.hue_box.setItemIcon(index, _hue_icon(hue, mode))
        self._show_chip(self.chip)
        self.grid.show_hue(self.grid.hue, self.chip)
        self.strip.update()

    # ----- browsing ----------------------------------------------------------------------------------
    @property
    def hue(self):
        return self.grid.hue

    def show_hue(self, hue):
        self.hue_box.blockSignals(True)
        self.hue_box.setCurrentIndex(munsell_chips.HUES.index(hue))
        self.hue_box.blockSignals(False)
        self.strip.set_current(hue)
        self.go_message.setText("")
        self.grid.show_hue(hue, self.chip)

    def step_hue(self, direction):
        self.show_hue(munsell_chips.HUES[(munsell_chips.HUES.index(self.hue) + direction) % len(munsell_chips.HUES)])

    def go_to(self):
        chip = munsell_chips.nearest(self.go_input.text(), self.hue)
        if chip is None:
            self.go_message.setText("Write it like 5R 4/12, or N5 for a grey.")
            return
        self.show_hue(chip.hue)
        approximate = munsell_chips.drawn(chip, self.mode)[1]
        self.go_message.setText(f"Showing {chip.notation}{' (approximate on this screen)' if approximate else ''}.")
        self.grid.choose(chip)
        box = self.grid.rect_of(chip.value, chip.chroma).center()
        self.scroll.ensureVisible(int(box.x()), int(box.y()), MAX_CHIP, MAX_CHIP)

    def _show_chip(self, chip):
        self.chip = chip
        self.find_button.setEnabled(chip is not None)
        if chip is None:
            self.preview.setText("Click a chip to see it here.")
            self.preview.setStyleSheet("border: 1px dashed gray;")
            self.name_label.setText("")
            self.hex_label.setText("")
            return
        color, approximate = munsell_chips.drawn(chip, self.mode)
        self.preview.setText("")
        self.preview.setStyleSheet(f"background-color: {color}; border: 1px {'dashed' if approximate else 'solid'} gray;")
        self.name_label.setText(f"{chip.notation} ≈" if approximate else chip.notation)
        if approximate:
            space = core_settings.GAMUT_LABELS.get(self.mode, "sRGB") if self.mode not in (None, "srgb") else "sRGB"
            self.hex_label.setText(f"Approximate: the nearest color your screen setting can show\n"
                                   f"{space} {rgb_label(color)}  {color}")
        else:
            self.hex_label.setText(f"Hex {chip.hex}" if chip.hex else "Beyond the standard screen range")

    # ----- the mix -----------------------------------------------------------------------------------
    def find_mix(self):
        chip = self.chip
        if chip is None or not self.context.navigator:
            return
        note = f"Munsell {chip.notation}"
        if chip.hex is None:
            note += (" — beyond the standard screen range: the swatches here show the nearest color, "
                     "and ΔE is measured to the real chip")
        self.context.navigator("prediction", target_hex=chip.target_hex, note=note, run=True,
                               target_lab=None if chip.hex else chip.lab)
