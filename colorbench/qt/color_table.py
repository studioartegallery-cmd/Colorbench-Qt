# rev 1.2
"""
colorbench/qt/color_table.py

The color table used by the Library (and later Palette and Search): a model
over a list of color dicts, a delegate that paints the swatch with its badges
and the two-line name cell, and the QTableView that ties them together.
"""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QTableView

from colorbench.core import library
from colorbench.qt import gamut

COLUMNS = ["Color", "#", "Name / Pigment", "Family", "Hex", "Munsell", "VFY"]
SORT_KEY_BY_COLUMN = {1: "number", 2: "name", 3: "family", 4: "hex", 5: "munsell"}
COLUMN_WIDTHS = [64, 70, 300, 110, 90, 110, 50]
ROW_HEIGHT = 52
COLOR_ROLE = Qt.ItemDataRole.UserRole + 1

BADGE_TIPS = {
    "✓": "Calibration verified",
    "M": "Custom mix, not a manufacturer color",
    "E": "Extracted from an image, not a manufacturer color",
}


def _qcolor(hex_value):
    c = QColor(hex_value or "#808080")
    return c if c.isValid() else QColor("#808080")


class ColorTableModel(QAbstractTableModel):
    def __init__(self, colors=None):
        super().__init__()
        self.colors = list(colors or [])

    def set_colors(self, colors):
        self.beginResetModel()
        self.colors = list(colors)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.colors)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        c = self.colors[index.row()]
        col = index.column()
        if role == COLOR_ROLE:
            return c
        if role == Qt.ItemDataRole.DisplayRole:
            return {
                0: "", 1: c["number"], 2: c["name"], 3: c.get("family") or "—",
                4: c.get("hex_value") or "", 5: c.get("munsell") or "—",
                6: library.status_letter(c),
            }[col]
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 0:
                return "\n".join(BADGE_TIPS[b] for b in self._badges(c)) or None
            if col == 6:
                return BADGE_TIPS.get(library.status_letter(c))
        if role == Qt.ItemDataRole.TextAlignmentRole and col == 6:
            return int(Qt.AlignmentFlag.AlignCenter)
        return None

    @staticmethod
    def _badges(c):
        out = []
        if c.get("is_custom_mix"):
            out.append("M")
        if c.get("is_extracted"):
            out.append("E")
        if c.get("verified_at"):
            out.append("✓")
        return out

    def row_of(self, number):
        for i, c in enumerate(self.colors):
            if c["number"] == number:
                return i
        return -1


class ColorDelegate(QStyledItemDelegate):
    # what the second line of the Name cell shows: the pigment code (Library)
    # or "number · hex" (Palette, where there are no separate columns for them)
    subline = "pigment"

    def sizeHint(self, option, index):
        return QSize(COLUMN_WIDTHS[index.column()], ROW_HEIGHT)

    def paint(self, painter, option, index):
        col = index.column()
        if col not in (0, 2):
            if col in (1, 4):
                option.font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
            super().paint(painter, option, index)
            return
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if selected:
            painter.fillRect(option.rect, option.palette.highlight())
        c = index.data(COLOR_ROLE)
        if col == 0:
            r = QRectF(option.rect.adjusted(12, 6, -12, -6))
            side = min(r.width(), r.height())
            sw = QRectF(r.center().x() - side / 2, r.center().y() - side / 2, side, side)
            painter.setPen(QPen(option.palette.mid().color(), 1))
            painter.setBrush(_qcolor(gamut.display_hex(c)))
            painter.drawRoundedRect(sw, 5, 5)
            badges = ColorTableModel._badges(c)
            if badges:
                font = QFont(option.font)
                font.setPointSizeF(max(6.0, font.pointSizeF() - 3))
                font.setBold(True)
                painter.setFont(font)
                for i, b in enumerate(badges[:2]):
                    chip = QRectF(sw.right() - 11 - i * 12, sw.bottom() - 11, 12, 12)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor("#2e7d32") if b == "✓" else QColor("#6a4bb3"))
                    painter.drawEllipse(chip)
                    painter.setPen(QColor("white"))
                    painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), b)
        else:
            text = option.palette.highlightedText().color() if selected else option.palette.text().color()
            sub = text if selected else option.palette.placeholderText().color()
            rect = option.rect.adjusted(8, 0, -8, 0)
            fm = option.fontMetrics
            name = fm.elidedText(c["name"], Qt.TextElideMode.ElideRight, rect.width())
            small = QFont(option.font)
            small.setPointSizeF(max(7.0, small.pointSizeF() - 2))
            painter.setFont(option.font)
            painter.setPen(text)
            painter.drawText(rect.adjusted(0, 8, 0, 0), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), name)
            painter.setFont(small)
            painter.setPen(sub)
            painter.drawText(rect.adjusted(0, 0, 0, -8), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom),
                             (f"{c['number']} · {c.get('hex_value') or ''}" if self.subline == "meta"
                              else (c.get("pigment_code") or "—")))
        painter.restore()


class ColorTableView(QTableView):
    def __init__(self, subline="pigment"):
        super().__init__()
        self.setObjectName("colorTable")
        self.table_model = ColorTableModel()
        self.setModel(self.table_model)
        delegate = ColorDelegate(self)
        delegate.subline = subline
        self.setItemDelegate(delegate)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        header = self.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        for i, w in enumerate(COLUMN_WIDTHS):
            self.setColumnWidth(i, w)

    def selected_number(self):
        rows = self.selectionModel().selectedRows()
        return self.table_model.colors[rows[0].row()]["number"] if rows else None

    def select_number(self, number):
        row = self.table_model.row_of(number)
        if row < 0:
            self.clearSelection()
            return False
        self.selectRow(row)
        self.scrollTo(self.table_model.index(row, 0))
        return True
