# rev 1.1
"""Default (follow the system), Light and Dark, as the web version offered."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

THEMES = ("default", "light", "dark")


def _palette(dark):
    p = QPalette()
    if dark:
        # neutral greys (red = green = blue): a tinted surround shifts how the swatches on it look
        window, base, text, mid = QColor(48, 48, 48), QColor(38, 38, 38), QColor(228, 228, 228), QColor(118, 118, 118)
        button, highlight, hint = QColor(62, 62, 62), QColor(70, 120, 200), QColor(160, 160, 160)
    else:
        window, base, text, mid = QColor(244, 244, 246), QColor(255, 255, 255), QColor(30, 30, 34), QColor(170, 170, 178)
        button, highlight, hint = QColor(232, 232, 236), QColor(50, 100, 190), QColor(115, 115, 122)
    p.setColor(QPalette.ColorRole.Window, window)
    p.setColor(QPalette.ColorRole.WindowText, text)
    p.setColor(QPalette.ColorRole.Base, base)
    p.setColor(QPalette.ColorRole.AlternateBase, window)
    p.setColor(QPalette.ColorRole.Text, text)
    p.setColor(QPalette.ColorRole.Button, button)
    p.setColor(QPalette.ColorRole.ButtonText, text)
    p.setColor(QPalette.ColorRole.ToolTipBase, base)
    p.setColor(QPalette.ColorRole.ToolTipText, text)
    p.setColor(QPalette.ColorRole.Highlight, highlight)
    p.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    p.setColor(QPalette.ColorRole.Mid, mid)
    p.setColor(QPalette.ColorRole.PlaceholderText, hint)      # not `mid`: an empty box must not look disabled
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, mid)
    return p


def apply_theme(app, theme):
    """Returns the theme actually applied (unknown values fall back to default)."""
    theme = theme if theme in THEMES else "default"
    if not hasattr(app, "_cb_system_style"):
        app._cb_system_style = app.style().objectName()
        app._cb_system_palette = QPalette(app.palette())
    if theme == "default":
        app.setStyle(app._cb_system_style)
        app.setPalette(app._cb_system_palette)
    else:
        app.setStyle("Fusion")
        app.setPalette(_palette(dark=theme == "dark"))
    return theme
