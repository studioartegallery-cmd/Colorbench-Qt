# rev 1.0
"""The manual as a PDF: nothing of MANUAL.md may be lost on the way."""
import os
import re
import tempfile
import unicodedata
import unittest
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QTextDocument
from PySide6.QtPdf import QPdfDocument

from colorbench.qt import main as qt_main, manual


def _plain(text):
    """Text without the differences a PDF introduces: line breaks, hyphenation, joined letters."""
    return re.sub(r"[\s­\-￼￾\u0002]+", "", unicodedata.normalize("NFKC", text))


class ManualPdfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        qt_main.make_application(["colorbench-tests"])
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = manual.build_pdf(Path(cls.tmp.name) / "new folder" / manual.PDF_NAME)
        pdf = QPdfDocument()
        pdf.load(str(cls.path))
        cls.pages = [pdf.getAllText(i).text() for i in range(pdf.pageCount())]
        pdf.close()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_paragraph_of_the_manual_is_in_the_pdf(self):
        source = re.sub(r"(?m)^---\s*$\n?", "", manual.MANUAL_PATH.read_text(encoding="utf-8"))
        doc = QTextDocument()
        features = QTextDocument.MarkdownFeature
        doc.setMarkdown(source, features.MarkdownDialectGitHub | features.MarkdownNoHTML)
        have = _plain("".join(re.sub(r"(?m)^\d{1,2}\s*$", "", page) for page in self.pages))
        lost, block = [], doc.begin()
        while block.isValid():
            wanted = _plain(block.text())
            pieces = [wanted[i:i + 18] for i in range(0, len(wanted), 18)]
            if len(wanted) > 6 and not any(piece in have for piece in pieces if len(piece) > 6):
                lost.append(block.text()[:60])
            block = block.next()
        self.assertEqual(lost, [])

    def test_long_command_lines_are_not_cut_off(self):
        source = manual.MANUAL_PATH.read_text(encoding="utf-8")
        blocks = re.findall(r"(?ms)^```\w*\n(.*?)^```", source)
        self.assertTrue(blocks)
        have = _plain("".join(self.pages))
        for line in "".join(blocks).splitlines():
            self.assertIn(_plain(line), have)

    def test_each_chapter_starts_a_page_and_the_contents_links_are_there(self):
        for chapter in ("1. Introduction", "8. Prediction", "19. Glossary"):
            self.assertTrue(any(page.lstrip().startswith(chapter) for page in self.pages), chapter)
        self.assertIn(b"/Subtype /Link", self.path.read_bytes())

    def test_a_missing_manual_is_an_os_error(self):
        with self.assertRaises(OSError):
            manual.build_pdf(Path(self.tmp.name) / "x.pdf", Path(self.tmp.name) / "no such file.md")

    def test_anchor_names_match_the_contents_list(self):
        text = manual.MANUAL_PATH.read_text(encoding="utf-8")
        headings = {manual.anchor_for(h) for h in re.findall(r"(?m)^## (.+)$", text)}
        for link in re.findall(r"(?m)^\d+\. \[[^\]]+\]\(#([^)]+)\)", text):
            self.assertIn(link, headings)


if __name__ == "__main__":
    unittest.main()
