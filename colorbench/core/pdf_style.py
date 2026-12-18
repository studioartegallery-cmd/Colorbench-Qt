# rev 1.0
"""
colorbench/core/pdf_style.py

Qt migration step 4h. The look shared by every exported PDF: the palette the web
app's CSS uses (so an exported page reads as the same object as the one on screen)
and the Tenor Sans font the app's own heading uses, registered once.
"""

from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from colorbench.core.mixing import hex_to_rgb

FONT_FILE = Path(__file__).resolve().parents[2] / "static" / "fonts" / "TenorSans-Regular.ttf"


def pdf_color(hexcolor):
    """(r, g, b) as fractions, the form reportlab takes."""
    r, g, b = hex_to_rgb(hexcolor)
    return (r / 255, g / 255, b / 255)


PDF_INK = pdf_color("#2b2620")
PDF_LINE = pdf_color("#ddd4c0")
PDF_ACCENT = pdf_color("#8a3b23")
PDF_MUTED = pdf_color("#6b6455")
PDF_MUTED_LIGHT = pdf_color("#a89f8c")


def register_fonts():
    """Make "TenorSans" available to reportlab (once; calling again is harmless)."""
    if "TenorSans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("TenorSans", str(FONT_FILE)))


register_fonts()
