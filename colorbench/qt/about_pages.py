# rev 1.3
"""
colorbench/qt/about_pages.py

About, Tutorial and the Welcome screen (Qt migration step 4r).

  AboutPage      the application's identity and version, every revisioned source file (filterable), the installed
                 version of each dependency, and the license statement
  TutorialPage   a carousel: one picture and caption per slide, arrows, dots and the left/right keys
  WelcomeDialog  shown at launch (when the setting is on) and from Settings: a picture, a greeting, and the full activity
                 log with one filter chip per kind of event; "Don't show this at launch" is saved the moment it is ticked
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from colorbench.qt import panels
from colorbench.core import about, database, settings as core_settings, welcome
from tutorial_data import SLIDES

PROJECT_DIR = Path(__file__).resolve().parents[2]
TUTORIAL_DIR = PROJECT_DIR / "static" / "tutorial"


def _bold(label, extra=0):
    f = label.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + extra); label.setFont(f)
    return label


def picture_label(filename, width, height, missing_text="Image coming soon"):
    """A fixed-size area showing tutorial/<filename>, or a plain placeholder when the file is missing."""
    label = QLabel()
    label.setFixedSize(width, height)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    panels.mark(label)
    show_picture(label, filename, missing_text)
    return label


def show_picture(label, filename, missing_text="Image coming soon"):
    pixmap = QPixmap(str(TUTORIAL_DIR / filename)) if filename else QPixmap()
    if pixmap.isNull():
        label.setPixmap(QPixmap())
        label.setText(missing_text)
        label.shown_picture = False
    else:
        label.setText("")
        label.setPixmap(pixmap.scaled(label.width() - 4, label.height() - 4, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
        label.shown_picture = True


# ----- About ------------------------------------------------------------------------------------------------------------
class AboutPage(QWidget):
    def __init__(self, context, root=PROJECT_DIR):
        super().__init__()
        self.context = context
        self.root = root
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        title = _bold(QLabel("About"), 6)
        outer.addWidget(title)
        outer.addWidget(QLabel(about.SUBTITLE))

        hero = panels.mark(QFrame())
        hl = QHBoxLayout(hero)
        ident = QVBoxLayout()
        self.wordmark = _bold(QLabel(about.TITLE), 12)
        ident.addWidget(self.wordmark)
        ident.addWidget(QLabel("COLOR LABORATORY"))
        desc = QLabel(about.DESCRIPTION); desc.setWordWrap(True)
        ident.addWidget(desc)
        self.author_label = QLabel(about.AUTHOR)
        ident.addWidget(self.author_label)
        hl.addLayout(ident, 1)
        ver = QVBoxLayout()
        ver.addWidget(QLabel("Application version"))
        self.version_label = _bold(QLabel(""), 8)
        ver.addWidget(self.version_label)
        ver.addWidget(QLabel(about.COPYRIGHT))
        ver.addStretch(1)
        hl.addLayout(ver)
        outer.addWidget(hero)

        row = QHBoxLayout()
        left = QVBoxLayout()
        head = QHBoxLayout()
        head.addWidget(_bold(QLabel("Revisioned source files in use"), 2))
        self.source_count = QLabel("")
        head.addStretch(1); head.addWidget(self.source_count)
        left.addLayout(head)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter source files…")
        self.filter_edit.setClearButtonEnabled(True)
        left.addWidget(self.filter_edit)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["File", "Revision"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        left.addWidget(self.table, 1)
        self.no_results = QLabel("No revisioned source files match this filter.")
        self.no_results.hide()
        left.addWidget(self.no_results)
        row.addWidget(panels.boxed(left), 3)

        right = QVBoxLayout()
        right.addWidget(_bold(QLabel("Build summary"), 2))
        self.metrics = {}
        grid = QGridLayout()
        for i, (key, text) in enumerate((("application", "Application"), ("version", "Version"),
                                         ("files", "Revisioned source files"), ("deps", "Dependencies"))):
            grid.addWidget(QLabel(text), i, 0)
            value = _bold(QLabel(""))
            grid.addWidget(value, i, 1)
            self.metrics[key] = value
        right.addLayout(grid)
        right.addWidget(_bold(QLabel("Dependencies"), 2))
        self.deps_grid = QGridLayout()
        right.addLayout(self.deps_grid)
        right.addWidget(_bold(QLabel("License — MIT"), 2))
        self.license_name = _bold(QLabel(about.LICENSE_NAME))
        lic = QLabel(about.LICENSE_TEXT); lic.setWordWrap(True)
        right.addWidget(self.license_name); right.addWidget(lic)
        right.addStretch(1)
        row.addWidget(panels.boxed(right), 2)
        outer.addLayout(row, 1)

        self.filter_edit.textChanged.connect(self.apply_filter)
        self.revisions = []
        self.dep_labels = []

    def refresh(self):
        info = about.summary(self.root)
        self.revisions = info["revisions"]
        self.version_label.setText(info["version"])
        self.metrics["application"].setText(about.TITLE)
        self.metrics["version"].setText(info["version"])
        self.metrics["files"].setText(str(len(self.revisions)))
        self.metrics["deps"].setText(str(len(info["dependencies"])))
        while self.deps_grid.count():
            item = self.deps_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.dep_labels = []
        for i, dep in enumerate(info["dependencies"]):
            name, version = QLabel(dep["name"]), _bold(QLabel(dep["version"]))
            self.deps_grid.addWidget(name, i, 0); self.deps_grid.addWidget(version, i, 1)
            self.dep_labels.append((dep["name"], dep["version"]))
        self.table.setRowCount(len(self.revisions))
        for r, item in enumerate(self.revisions):
            self.table.setItem(r, 0, QTableWidgetItem(item["file"]))
            self.table.setItem(r, 1, QTableWidgetItem(f"rev {item['revision']}"))
        self.table.resizeColumnToContents(0)
        self.apply_filter()

    def apply_filter(self, *_):
        query = self.filter_edit.text().strip().lower()
        visible = 0
        for r, item in enumerate(self.revisions):
            match = not query or query in f"{item['file']} {item['revision']}".lower()
            self.table.setRowHidden(r, not match)
            visible += match
        self.source_count.setText(f"{visible} file{'' if visible == 1 else 's'}")
        self.no_results.setVisible(visible == 0)


# ----- Tutorial -----------------------------------------------------------------------------------------------------------
class TutorialPage(QWidget):
    def __init__(self, context, slides=None):
        super().__init__()
        self.context = context
        self.slides = list(SLIDES if slides is None else slides)
        self.current = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        outer.addWidget(_bold(QLabel("Tutorial"), 6))
        outer.addWidget(QLabel("A quick tour of ColorBench, section by section"))
        row = QHBoxLayout()
        self.prev_button = QPushButton("‹")
        self.next_button = QPushButton("›")
        for b in (self.prev_button, self.next_button):
            b.setFixedWidth(40); b.setMinimumHeight(80)
        self.image = picture_label("", 640, 360)
        row.addStretch(1); row.addWidget(self.prev_button); row.addWidget(self.image); row.addWidget(self.next_button); row.addStretch(1)
        outer.addLayout(row)
        self.caption = QLabel("")
        self.caption.setWordWrap(True)
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.caption)
        self.dots_row = QHBoxLayout()
        self.dots_row.addStretch(1)
        self.dots = []
        for i in range(len(self.slides)):
            dot = QPushButton("●")
            dot.setFlat(True); dot.setFixedWidth(22)
            dot.setToolTip(f"Go to slide {i + 1}")
            dot.clicked.connect(lambda _=False, i=i: self.show_slide(i))
            self.dots_row.addWidget(dot)
            self.dots.append(dot)
        self.dots_row.addStretch(1)
        outer.addLayout(self.dots_row)
        self.counter = QLabel("")
        self.counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.counter)
        outer.addStretch(1)
        self.prev_button.clicked.connect(lambda: self.show_slide(self.current - 1))
        self.next_button.clicked.connect(lambda: self.show_slide(self.current + 1))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.show_slide(0)

    def refresh(self):
        pass

    def show_slide(self, index):
        if not self.slides:
            return
        self.current = index % len(self.slides)
        slide = self.slides[self.current]
        show_picture(self.image, slide["image"])
        self.image.setToolTip(slide["caption"])
        self.caption.setText(slide["caption"])
        self.counter.setText(f"{self.current + 1} / {len(self.slides)}")
        for i, dot in enumerate(self.dots):
            dot.setStyleSheet("color: #8a3b23;" if i == self.current else "color: #b9b2a2;")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Left:
            self.show_slide(self.current - 1)
        elif event.key() == Qt.Key.Key_Right:
            self.show_slide(self.current + 1)
        else:
            super().keyPressEvent(event)

    def show_first(self):
        self.show_slide(0)


# ----- Welcome ----------------------------------------------------------------------------------------------------------------
class WelcomeDialog(QDialog):
    """The Welcome screen. `entries` is core.welcome.activity_entries (or None for no log yet); `on_dont_show(checked)`
    is called the moment the box is ticked or cleared; `on_manual()` when "Manual" is pressed."""

    def __init__(self, entries, on_dont_show=None, on_manual=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Welcome to ColorBench")
        self.entries = entries
        self.on_dont_show = on_dont_show
        self.on_manual = on_manual
        layout = QVBoxLayout(self)
        self.image = picture_label("welcome.png", 560, 220)
        layout.addWidget(self.image, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(_bold(QLabel("Welcome to ColorBench"), 6))
        blurb = QLabel("Your personal color library and mixing companion. See the About page for license and copyright.")
        blurb.setWordWrap(True)
        layout.addWidget(blurb)

        self.summary_box = QWidget()
        sl = QVBoxLayout(self.summary_box)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(_bold(QLabel("Activity log"), 2))
        self.chips = {}
        self.active = set()
        chip_row = QHBoxLayout()
        present = {e["event_type"] for e in entries or []}
        self.active = set(present)
        for key, name in welcome.CATEGORIES:
            if key not in present:
                continue
            chip = QPushButton(name)
            chip.setCheckable(True); chip.setChecked(True)
            chip.toggled.connect(lambda on, k=key: self._toggle(k, on))
            chip_row.addWidget(chip)
            self.chips[key] = chip
        chip_row.addStretch(1)
        sl.addLayout(chip_row)
        self.rows = QTableWidget(0, 3)
        self.rows.setHorizontalHeaderLabels(["Kind", "What", "When"])
        self.rows.verticalHeader().setVisible(False)
        self.rows.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.rows.horizontalHeader().setStretchLastSection(True)
        self.rows.setMinimumHeight(200)
        sl.addWidget(self.rows, 1)
        layout.addWidget(self.summary_box, 1)
        self._fill_rows()
        self.summary_box.setVisible(bool(entries))

        foot = QHBoxLayout()
        self.dont_show = QCheckBox("Don't show this at launch")
        self.manual_button = QPushButton("Manual")
        self.close_button = QPushButton("Close")
        foot.addWidget(self.dont_show); foot.addStretch(1); foot.addWidget(self.close_button); foot.addWidget(self.manual_button)
        layout.addLayout(foot)
        self.dont_show.toggled.connect(self._dont_show_toggled)
        self.manual_button.clicked.connect(self._manual)
        self.close_button.clicked.connect(self.accept)
        self.resize(720, 640)

    def _fill_rows(self):
        entries = self.entries or []
        self.rows.setRowCount(len(entries))
        for r, e in enumerate(entries):
            self.rows.setItem(r, 0, QTableWidgetItem(welcome.CATEGORY_NAMES.get(e["event_type"], e["event_type"])))
            self.rows.setItem(r, 1, QTableWidgetItem(e["label"]))
            self.rows.setItem(r, 2, QTableWidgetItem(e["at"]))
        self.rows.resizeColumnToContents(0)
        self.rows.setColumnWidth(1, 300)

    def _toggle(self, key, on):
        (self.active.add if on else self.active.discard)(key)
        for r, e in enumerate(self.entries or []):
            self.rows.setRowHidden(r, e["event_type"] not in self.active)

    def visible_rows(self):
        return [r for r in range(self.rows.rowCount()) if not self.rows.isRowHidden(r)]

    def _dont_show_toggled(self, checked):
        if self.on_dont_show:
            self.on_dont_show(checked)

    def _manual(self):
        self.accept()
        if self.on_manual:
            self.on_manual()
