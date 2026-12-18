# rev 1.0
"""
colorbench/qt/manual.py

The user manual as a PDF. It is made from MANUAL.md at the moment it is asked for, so it never lags behind the text,
and saved in the data folder's exports/ where it can also be printed or copied.

  build_pdf(target)   A4, each chapter on a new page, page numbers, pictures fitted to the page, ruled tables and a
                      clickable list of contents. Always black on white, whatever theme the application shows.
"""
import re
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import (
    QAbstractTextDocumentLayout, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPageLayout, QPageSize,
    QPainter, QPalette, QPdfWriter, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextFrameFormat, QTextLength, QTextTable,
)

from colorbench.core.paths import PROJECT_DIR

MANUAL_PATH = PROJECT_DIR / "MANUAL.md"
PDF_NAME = "ColorBench Manual.pdf"

_DPI = 96                  # the unit the layout works in; text and lines stay vectors in the PDF
_FOOTER = 34               # room under the text for the page number
_KEEP_WITH_NEXT = 110      # a heading closer than this to the foot of a page starts the next one


def anchor_for(heading):
    """The name a heading is linked by in MANUAL.md, as GitHub makes it."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def _blocks(doc):
    block = doc.begin()
    while block.isValid():
        yield block
        block = block.next()


def _fragments(doc):
    for block in _blocks(doc):
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            if fragment.isValid():
                yield fragment.position(), fragment.length(), fragment.charFormat()
            it += 1


def _select(doc, position, length):
    cursor = QTextCursor(doc)
    cursor.setPosition(position)
    cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
    return cursor


def _fit_images(doc, folder, width, height):
    for position, length, fmt in list(_fragments(doc)):
        if not fmt.isImageFormat():
            continue
        picture = fmt.toImageFormat()
        image = QImage(str(folder / picture.name()))
        if image.isNull():
            continue
        doc.addResource(QTextDocument.ResourceType.ImageResource.value, QUrl(picture.name()), image)
        scale = min(1.0, width / image.width(), height / image.height())
        picture.setWidth(image.width() * scale)
        picture.setHeight(image.height() * scale)
        _select(doc, position, length).setCharFormat(picture)


def _fix_links(doc):
    """Links within the manual and to the web stay; links to other files would lead nowhere, so they become text."""
    for position, length, fmt in list(_fragments(doc)):
        href = fmt.anchorHref()
        if href and not href.startswith(("#", "http://", "https://")):
            plain = QTextCharFormat(fmt)
            plain.setAnchor(False)
            plain.setAnchorHref("")
            plain.setFontUnderline(False)
            plain.clearForeground()
            _select(doc, position, length).setCharFormat(plain)


def _fit_code(doc, width):
    """Command lines keep their columns: smaller type until the longest fits, wrapping rather than cut off if not."""
    code = [b for b in _blocks(doc) if b.blockFormat().nonBreakableLines()]
    if not code:
        return
    font = QFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    longest = max((b.text() for b in code), key=len)
    for size in (9.0, 8.5, 8.0, 7.5, 7.0):
        font.setPointSizeF(size)
        if QFontMetricsF(font, doc.documentLayout().paintDevice()).horizontalAdvance(longest) <= width - 12:
            break
    for block in code:
        cursor = _select(doc, block.position(), len(block.text()))
        small = QTextCharFormat()
        small.setFontPointSize(size)
        cursor.mergeCharFormat(small)
        fmt = block.blockFormat()
        fmt.setNonBreakableLines(False)
        cursor.setBlockFormat(fmt)


def _rule_tables(frame):
    for child in frame.childFrames():
        if isinstance(child, QTextTable):
            fmt = child.format()
            fmt.setBorder(0.8)
            fmt.setBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
            fmt.setBorderBrush(QColor("#999999"))
            fmt.setBorderCollapse(True)
            fmt.setCellPadding(4)
            fmt.setCellSpacing(0)
            fmt.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
            child.setFormat(fmt)
        _rule_tables(child)


def _relayout(doc):
    """Lay the whole document out again. After changes made in place, Qt's own update leaves paragraphs that are never
    drawn (every paragraph under some headings went missing from the PDF)."""
    doc.markContentsDirty(0, doc.characterCount())


def _start_new_page(block):
    fmt = block.blockFormat()
    fmt.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
    QTextCursor(block).setBlockFormat(fmt)


def _lay_out_headings(doc, page_height):
    headings = [b for b in _blocks(doc) if b.blockFormat().headingLevel()]
    for block in headings:                              # name every heading so the contents list can jump to it
        named = QTextCharFormat()
        named.setAnchor(True)
        named.setAnchorNames([anchor_for(block.text())])
        _select(doc, block.position(), len(block.text())).mergeCharFormat(named)
    for block in headings:
        if block.blockFormat().headingLevel() == 2 and block.text() != "Contents":
            _start_new_page(block)
    _relayout(doc)
    for block in headings:                              # in order: moving one shifts those after it
        if block.blockFormat().headingLevel() > 2:
            top = doc.documentLayout().blockBoundingRect(block).top()
            if page_height - (top % page_height) < _KEEP_WITH_NEXT:
                _start_new_page(block)
                _relayout(doc)


def build_pdf(target, manual_path=MANUAL_PATH):
    """Write the manual to `target` and return its path. OSError if the text cannot be read or the PDF written."""
    manual_path, target = Path(manual_path), Path(target)
    text = manual_path.read_text(encoding="utf-8")
    text = re.sub(r"(?m)^---\s*$\n?", "", text)          # chapters start on a new page; their rules are not needed
    target.parent.mkdir(parents=True, exist_ok=True)

    writer = QPdfWriter(str(target))
    writer.setResolution(_DPI)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(17, 15, 17, 15), QPageLayout.Unit.Millimeter)
    writer.setTitle("ColorBench User Manual")
    width, body = writer.width(), writer.height() - _FOOTER

    doc = QTextDocument()
    doc.documentLayout().setPaintDevice(writer)
    font = QFont()
    font.setPointSizeF(10)
    doc.setDefaultFont(font)
    doc.setBaseUrl(QUrl.fromLocalFile(str(manual_path.parent) + "/"))
    features = QTextDocument.MarkdownFeature
    doc.setMarkdown(text, features.MarkdownDialectGitHub | features.MarkdownNoHTML)     # <project name> is text
    doc.setPageSize(QSizeF(width, body))
    _fit_images(doc, manual_path.parent, width - 10, body - 40)
    _fix_links(doc)
    _rule_tables(doc.rootFrame())
    _fit_code(doc, width)
    _relayout(doc)
    _lay_out_headings(doc, body)
    _relayout(doc)

    painter = QPainter(writer)
    if not painter.isActive():
        raise OSError(f"could not write {target}")
    try:
        context = QAbstractTextDocumentLayout.PaintContext()
        palette = context.palette
        palette.setColor(QPalette.ColorRole.Text, QColor("black"))
        palette.setColor(QPalette.ColorRole.Link, QColor("#1d4f9c"))
        context.palette = palette
        for page in range(doc.pageCount()):
            if page:
                writer.newPage()
            painter.save()
            painter.translate(0, -page * body)
            context.clip = QRectF(0, page * body, width, body)
            painter.setClipRect(context.clip)
            doc.documentLayout().draw(painter, context)
            painter.restore()
            painter.setPen(QColor("#555555"))
            painter.drawText(QRectF(0, body, width, _FOOTER),
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, str(page + 1))
    finally:
        painter.end()
    return target
