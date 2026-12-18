# rev 1.0
"""
colorbench/qt/panels.py

Visible borders around the parts of a page, so it is clear what belongs to what. The system and Fusion styles draw
frames so faintly (invisible on the dark theme) that the parts of a page ran into each other.

  mark(frame)     give a QFrame the border
  boxed(layout)   put a layout inside a new bordered frame
  stylesheet(c)   the rules; the main window applies them (again after every theme change) and its dialogs inherit them
  line_color(p)   a border color that stands out against the window color of palette `p`, light or dark
"""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QFrame


def mark(frame):
    frame.setProperty("panel", True)
    return frame


def boxed(layout):
    frame = mark(QFrame())
    frame.setLayout(layout)
    layout.setContentsMargins(10, 8, 10, 10)
    return frame


def line_color(palette):
    back = palette.color(QPalette.ColorRole.Window)
    ink = palette.color(QPalette.ColorRole.WindowText)
    mixed = (round(b * 0.7 + i * 0.3) for b, i in
             zip((back.red(), back.green(), back.blue()), (ink.red(), ink.green(), ink.blue())))
    return QColor(*mixed).name()


def stylesheet(color):
    return (
        f'QFrame[panel="true"] {{ border: 1px solid {color}; border-radius: 6px; }} '
        f"QGroupBox {{ border: 1px solid {color}; border-radius: 6px; margin-top: 1.6em; padding-top: 4px; }} "
        "QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 4px; padding: 0 2px; } "
        f"QTableView, QListView, QPlainTextEdit {{ border: 1px solid {color}; }} "
        # inside a box the box is the border; a second one would only add noise
        'QFrame[panel="true"] QTableView { border: none; }'
    )
