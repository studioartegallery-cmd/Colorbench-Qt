# rev 1.1
"""
colorbench/qt/reference_page.py

The Web Colors and Ridgway pages: browse named reference colors as large swatches, group by group (a plate of the book
for Ridgway), or find one by name. One click shows it large; Find mix, a double click or Enter opens Prediction, which
searches at once with the working Medium and Brand.
"""

import sqlite3

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QToolTip, QVBoxLayout, QWidget,
)

from colorbench.core import palette as core_palette
from colorbench.core import database, library, reference_colors
from colorbench.core import gamut as core_gamut
from colorbench.core import settings as core_settings
from colorbench.qt import gamut, panels

MIN_WIDTH, MAX_WIDTH = 170, 260     # one swatch with its name
SWATCH, NAME = 84, 24
GAP = 8
PREVIEW = 260


def drawn(hex_value, mode):
    """What to paint so the color looks right on a screen in gamut `mode`."""
    return core_gamut.wide_hex(hex_value, mode) or hex_value


class SwatchGrid(QWidget):
    """Swatches with their names. Either fixed columns (a Ridgway plate) or as many as fit."""
    selected = Signal(object)        # a Ref
    activated = Signal(object)

    def __init__(self):
        super().__init__()
        self.columns, self.refs, self.current, self.mode = (), (), None, None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumWidth(MIN_WIDTH)

    def show_refs(self, refs, columns=(), current=None):
        self.refs, self.columns, self.current = refs, columns, current
        self.setMinimumWidth(MIN_WIDTH * max(1, len(columns)))
        self._fit()
        self.update()

    def across(self):
        return len(self.columns) or max(1, self.width() // MIN_WIDTH)

    def cell_width(self):
        return max(MIN_WIDTH, min(MAX_WIDTH, self.width() // self.across()))

    def places(self):
        """{(row, column): Ref}"""
        if self.columns:
            return {(row, column): ref for column, refs in enumerate(self.columns) for row, ref in enumerate(refs)}
        across = self.across()
        return {divmod(index, across): ref for index, ref in enumerate(self.refs)}

    def rect_of(self, ref):
        row, column = next(place for place, other in self.places().items() if other == ref)
        width = self.cell_width()
        return QRectF(column * width, row * (SWATCH + NAME + GAP), width - GAP, SWATCH + NAME)

    def ref_at(self, point):
        row, column = int(point.y() // (SWATCH + NAME + GAP)), int(point.x() // self.cell_width())
        return self.places().get((row, column))

    def _fit(self):
        rows = max((row for row, _column in self.places()), default=-1) + 1
        self.setMinimumHeight(rows * (SWATCH + NAME + GAP))

    def resizeEvent(self, event):
        self._fit()
        super().resizeEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        text, dim = self.palette().text().color(), self.palette().placeholderText().color()
        width = self.cell_width()
        for (row, column), ref in self.places().items():
            x, y = column * width, row * (SWATCH + NAME + GAP)
            box = QRectF(x, y, width - GAP, SWATCH)
            painter.fillRect(box, QColor(drawn(ref.hex, self.mode)))
            painter.setPen(QPen(dim, 1))
            painter.drawRect(box.adjusted(0, 0, -1, -1))
            if ref == self.current:
                painter.setPen(QPen(QColor("black"), 2))
                painter.drawRect(box.adjusted(2, 2, -2, -2))
                painter.setPen(QPen(QColor("white"), 2))
                painter.drawRect(box.adjusted(4, 4, -4, -4))
                painter.setPen(QPen(text, 2))
                painter.drawRect(box.adjusted(-1, -1, 1, 1))
            painter.setPen(text)
            painter.drawText(QRectF(x, y + SWATCH, width - GAP, NAME), Qt.AlignmentFlag.AlignCenter,
                             painter.fontMetrics().elidedText(ref.name, Qt.TextElideMode.ElideRight, width - GAP))

    def choose(self, ref):
        if ref is None:
            return
        self.current = ref
        self.update()
        self.selected.emit(ref)

    def mousePressEvent(self, event):
        self.choose(self.ref_at(event.position()))

    def mouseDoubleClickEvent(self, event):
        ref = self.ref_at(event.position())
        if ref is not None:
            self.choose(ref)
            self.activated.emit(ref)

    def keyPressEvent(self, event):
        moves = {Qt.Key.Key_Left: (0, -1), Qt.Key.Key_Right: (0, 1), Qt.Key.Key_Up: (-1, 0), Qt.Key.Key_Down: (1, 0)}
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.current is not None:
            self.activated.emit(self.current)
        elif event.key() in moves:
            places = self.places()
            here = next((place for place, ref in places.items() if ref == self.current), None)
            if here is None:
                return self.choose(places.get((0, 0)))
            down, right = moves[event.key()]
            self.choose(places.get((here[0] + down, here[1] + right)))
        else:
            super().keyPressEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            ref = self.ref_at(event.pos())
            if ref is not None:
                QToolTip.showText(event.globalPos(), f"{ref.name}  {ref.hex}", self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)


def _icon(hex_value, mode):
    pix = QPixmap(14, 14)
    pix.fill(QColor(drawn(hex_value, mode)))
    return QIcon(pix)


class ReferencePage(QWidget):
    title = ""
    group_word = "Group"
    note_prefix = ""          # how Prediction names the target
    about = ""

    def __init__(self, context):
        super().__init__()
        self.context = context
        self.groups = self.load()
        self.ref = None
        self.mode = None
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 8)
        title = QLabel(self.title)
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        root.addWidget(title)
        self.context_label = QLabel("")
        root.addWidget(self.context_label)

        bar = QHBoxLayout()
        self.previous_button, self.next_button = QPushButton("◀"), QPushButton("▶")
        self.previous_button.setToolTip(f"Previous {self.group_word.lower()}")
        self.next_button.setToolTip(f"Next {self.group_word.lower()}")
        self.group_box = QComboBox()
        for group in self.groups:
            self.group_box.addItem(group.title)
        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText("Part of a name")
        self.find_input.setClearButtonEnabled(True)
        self.find_input.setMaximumWidth(220)
        for widget in (QLabel(self.group_word), self.previous_button, self.group_box, self.next_button):
            bar.addWidget(widget)
        bar.addSpacing(24)
        bar.addWidget(QLabel("Find by name"))
        bar.addWidget(self.find_input)
        self.find_message = QLabel("")
        bar.addWidget(self.find_message, 1)
        root.addLayout(bar)

        body = QHBoxLayout()
        self.grid = SwatchGrid()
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
        self.name_label.setWordWrap(True)
        nf = self.name_label.font(); nf.setBold(True); nf.setPointSizeF(nf.pointSizeF() + 5); self.name_label.setFont(nf)
        side.addWidget(self.name_label)
        self.hex_label = QLabel("")
        self.hex_label.setWordWrap(True)
        side.addWidget(self.hex_label)
        self.find_button = QPushButton("Find mix")
        self.find_button.setMinimumHeight(38)
        side.addWidget(self.find_button)
        note = QLabel(self.about)
        note.setWordWrap(True)
        note.setEnabled(False)
        side.addWidget(note)
        side.addStretch(1)
        holder = panels.boxed(side)
        holder.setFixedWidth(PREVIEW + 24)
        body.addWidget(holder)
        root.addLayout(body, 1)

        self.group_box.currentIndexChanged.connect(self.show_group)
        self.previous_button.clicked.connect(lambda: self.step(-1))
        self.next_button.clicked.connect(lambda: self.step(1))
        self.find_input.textChanged.connect(lambda _text: self._render())
        self.grid.selected.connect(self._show_ref)
        self.grid.activated.connect(lambda _ref: self.find_mix())
        self.find_button.clicked.connect(self.find_mix)
        self._show_ref(None)
        self._render()

    def load(self):
        raise NotImplementedError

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
        self.context_label.setText(f"Working in: {medium} · {brand}   |   Searching: {pool}   |   change on Library / Settings")

    def _set_screen(self, mode):
        if mode == self.mode:
            return
        self.mode = self.grid.mode = mode
        self.grid.update()
        self._show_ref(self.ref)

    # ----- browsing ----------------------------------------------------------------------------------
    def show_group(self, index):
        self.group_box.blockSignals(True)
        self.group_box.setCurrentIndex(index)
        self.group_box.blockSignals(False)
        self.find_input.blockSignals(True)
        self.find_input.clear()
        self.find_input.blockSignals(False)
        self._render()

    def step(self, direction):
        self.show_group((self.group_box.currentIndex() + direction) % len(self.groups))

    def _render(self):
        text = self.find_input.text().strip()
        if text:
            found = reference_colors.search(self.groups, text)
            self.find_message.setText(f"{len(found)} name{'' if len(found) == 1 else 's'} found" if found
                                      else "No name holds that.")
            self.grid.show_refs(found, (), self.ref)
        else:
            self.find_message.setText("")
            group = self.groups[self.group_box.currentIndex()]
            self.grid.show_refs(group.refs, group.columns, self.ref)
        self.scroll.verticalScrollBar().setValue(0)

    def _show_ref(self, ref):
        self.ref = ref
        self.find_button.setEnabled(ref is not None)
        if ref is None:
            self.preview.setText("Click a swatch to see it here.")
            self.preview.setStyleSheet("border: 1px dashed gray;")
            self.name_label.setText("")
            self.hex_label.setText("")
            return
        self.preview.setText("")
        self.preview.setStyleSheet(f"background-color: {drawn(ref.hex, self.mode)}; border: 1px solid gray;")
        self.name_label.setText(ref.name)
        self.hex_label.setText(f"Hex {ref.hex}" + (f"\n{ref.detail}" if ref.detail else ""))

    # ----- the mix -----------------------------------------------------------------------------------
    def find_mix(self):
        if self.ref is None or not self.context.navigator:
            return
        self.context.navigator("prediction", target_hex=self.ref.hex, note=f"{self.note_prefix} {self.ref.name}",
                               run=True)


class WebColorsPage(ReferencePage):
    title = "Web Colors"
    note_prefix = "Web color"
    about = ("The named colors of web pages (CSS). The four marked X11 are the names that the older X11 list gives "
             "a different color.")

    def load(self):
        return reference_colors.web_colors()


class RidgwayPage(ReferencePage):
    title = "Ridgway"
    group_word = "Plate"
    note_prefix = "Ridgway"
    about = ("Robert Ridgway, Color Standards and Color Nomenclature, 1912. The screen values come from scans of the "
             "book, so they are approximate.")

    def load(self):
        return reference_colors.ridgway()

    def __init__(self, context):
        super().__init__(context)
        self._icons()

    def _icons(self):
        for index, group in enumerate(self.groups):
            middle = group.columns[len(group.columns) // 2]
            self.group_box.setItemIcon(index, _icon(middle[len(middle) // 2].hex, self.mode))

    def _set_screen(self, mode):
        changed = mode != self.mode
        super()._set_screen(mode)
        if changed:
            self._icons()
