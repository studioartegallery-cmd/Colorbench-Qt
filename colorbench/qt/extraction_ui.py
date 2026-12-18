# rev 1.2
"""
colorbench/qt/extraction_ui.py

Palette extraction from an image, the Qt pieces (migration step 4m). The logic lives in
colorbench.core.extraction; this module has the two worker threads (reading an image is slow, and so is
solving a recipe for every swatch), the dialogs, and the "Extracted Palette" panel the Projects page shows
while a project has unreviewed swatches.
"""

import sqlite3
from pathlib import Path

from PySide6.QtCore import QEvent, QThread, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget,
)

from colorbench.qt import panels
from colorbench.core import database, extraction
from colorbench.qt.mixer_page import set_swatch, swatch

IMAGE_FILTER = "Images (*.jpg *.jpeg *.png *.webp *.tif *.tiff)"
CARD_WIDTH = 210


class ExtractWorker(QThread):
    """Reads the image, clusters it and stages the swatches (extraction.run) on its own connection."""
    succeeded = Signal(dict)
    needs_confirmation = Signal(int, int)
    failed = Signal(str)

    def __init__(self, db_path, photos_dir, project_id, image_path, k, confirm_replace, ignore_custom, basic_only):
        super().__init__()
        self.args = (db_path, photos_dir, project_id, image_path, k, confirm_replace, ignore_custom, basic_only)

    def run(self):
        db_path, photos_dir, project_id, image_path, k, confirm, ignore_custom, basic_only = self.args
        try:
            with open(image_path, "rb") as stream, database.connection(db_path) as conn:
                result = extraction.run(conn, project_id, stream, Path(image_path).name, k, confirm,
                                        ignore_custom, basic_only, photos_dir)
            self.succeeded.emit(result)
        except extraction.NeedsConfirmation as exc:
            self.needs_confirmation.emit(exc.unreviewed_count, exc.kept_count)
        except extraction.ExtractionError as exc:
            self.failed.emit(str(exc))
        except OSError as exc:
            self.failed.emit(f"could not read that image -- {exc}")
        except sqlite3.Error as exc:
            self.failed.emit(f"Could not read the database: {exc}")
        except Exception as exc:                     # never leave the page waiting on a dead thread
            self.failed.emit(f"The extraction failed: {exc}")


class CommitWorker(QThread):
    """Adds the chosen swatches to the library (extraction.commit_batch), each in its own transaction."""
    progressed = Signal(int, int)
    succeeded = Signal(dict)
    failed = Signal(str)

    def __init__(self, db_path, ids, ignore_custom, basic_only, prefix, suffix):
        super().__init__()
        self.db_path, self.ids = db_path, ids
        self.options = (ignore_custom, basic_only, prefix, suffix)

    def run(self):
        ignore_custom, basic_only, prefix, suffix = self.options
        try:
            result = extraction.commit_batch(
                lambda: database.connect(self.db_path), self.ids, ignore_custom, basic_only, prefix, suffix,
                progress=lambda d, t: self.progressed.emit(d, t))
            self.succeeded.emit(result)
        except sqlite3.Error as exc:
            self.failed.emit(f"Could not read the database: {exc}")
        except Exception as exc:
            self.failed.emit(f"Adding to the library failed: {exc}")


class ExtractDialog(QDialog):
    """Choose an image and how many colors to look for."""

    def __init__(self, project_name, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Extract Palette from Image")
        self.setMinimumWidth(420)
        self.image_path = ""
        col = QVBoxLayout(self)
        self.intro = QLabel(f"Pick a photo or painting. ColorBench finds its main colors and stages them in "
                            f"“{project_name}” for you to review — nothing is added to the library until you say so.")
        self.intro.setWordWrap(True)
        col.addWidget(self.intro)
        row = QHBoxLayout()
        self.choose_button = QPushButton("Choose Image…")
        self.file_label = QLabel("No image chosen")
        self.file_label.setEnabled(False)
        row.addWidget(self.choose_button); row.addWidget(self.file_label, 1)
        col.addLayout(row)
        self.thumbnail = QLabel("")
        self.thumbnail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumbnail.setMinimumHeight(120)
        panels.mark(self.thumbnail)
        col.addWidget(self.thumbnail)
        krow = QHBoxLayout()
        krow.addWidget(QLabel("Colors to find"))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(extraction.K_MIN, extraction.K_MAX)
        self.slider.setValue(extraction.K_DEFAULT)
        self.k_label = QLabel(str(extraction.K_DEFAULT))
        krow.addWidget(self.slider, 1); krow.addWidget(self.k_label)
        col.addLayout(krow)
        buttons = QDialogButtonBox()
        self.run_button = buttons.addButton("Run", QDialogButtonBox.ButtonRole.AcceptRole)
        self.run_button.setEnabled(False)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        col.addWidget(buttons)
        self.choose_button.clicked.connect(self.choose_image)
        self.slider.valueChanged.connect(lambda v: self.k_label.setText(str(v)))

    def k(self):
        return self.slider.value()

    def choose_image(self):
        path = self._choose_image()
        if path:
            self.set_image(path)

    def set_image(self, path):
        self.image_path = path
        self.file_label.setText(Path(path).name)
        self.file_label.setEnabled(True)
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.thumbnail.setPixmap(QPixmap())
            self.thumbnail.setText("No preview for this file")
        else:
            self.thumbnail.setText("")
            self.thumbnail.setPixmap(pixmap.scaled(380, 160, Qt.AspectRatioMode.KeepAspectRatio,
                                                   Qt.TransformationMode.SmoothTransformation))
        self.run_button.setEnabled(True)

    def _choose_image(self):
        return QFileDialog.getOpenFileName(self, "Choose an image", "", IMAGE_FILTER)[0]


class NamingDialog(QDialog):
    """Optional prefix and suffix put around the suggested name of every new color."""

    def __init__(self, suggested, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Name the new colors")
        self.suggested = suggested
        col = QVBoxLayout(self)
        note = QLabel("New colors are named from what they look like. Add a prefix or suffix if you like; "
                      "both are optional.")
        note.setWordWrap(True)
        col.addWidget(note)
        form = QFormLayout()
        self.prefix_input = QLineEdit(); self.prefix_input.setMaxLength(30); self.prefix_input.setPlaceholderText("Prefix")
        self.suffix_input = QLineEdit(); self.suffix_input.setMaxLength(30); self.suffix_input.setPlaceholderText("Suffix")
        form.addRow("Prefix", self.prefix_input)
        form.addRow("Suffix", self.suffix_input)
        col.addLayout(form)
        self.preview = QLabel("")
        col.addWidget(self.preview)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Add to library")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        col.addWidget(buttons)
        self.prefix_input.textChanged.connect(self._update)
        self.suffix_input.textChanged.connect(self._update)
        self._update()

    def prefix(self):
        return self.prefix_input.text().strip()

    def suffix(self):
        return self.suffix_input.text().strip()

    def name_for(self, suggested):
        return " – ".join(p for p in (self.prefix(), suggested, self.suffix()) if p)

    def _update(self):
        self.preview.setText(f"Example: {self.name_for(self.suggested)}")


class SwatchCard(QFrame):
    """One staged swatch: its color, family, coverage, predicted recipe and an Add to library checkbox."""

    def __init__(self, sw):
        super().__init__()
        self.swatch_data = sw
        panels.mark(self)
        self.setFixedWidth(CARD_WIDTH)
        col = QVBoxLayout(self)
        self.color = swatch(CARD_WIDTH - 24)
        self.color.setFixedHeight(60)
        set_swatch(self.color, sw["hex"])
        col.addWidget(self.color)
        self.title = QLabel(sw["suggested_name"])
        f = self.title.font(); f.setBold(True); self.title.setFont(f)
        self.title.setWordWrap(True)
        col.addWidget(self.title)
        self.hex_label = QLabel(f"{sw['hex']} · {sw['family']} · {sw['coverage']:g}% of the image")
        self.hex_label.setWordWrap(True)
        col.addWidget(self.hex_label)
        near = sw["nearest"]
        self.nearest_label = QLabel(f"Closest in library: #{near['number']} {near['name']} (ΔE {near['delta_e']})" if near else "")
        self.nearest_label.setWordWrap(True)
        self.nearest_label.setEnabled(False)
        self.nearest_label.setVisible(bool(near))
        col.addWidget(self.nearest_label)
        recipe = sw["recipe"]
        if recipe:
            text = "\n".join(f"#{i['number']} {i['name']} — {i['percentage']:g}%" for i in recipe)
        else:
            text = "No recipe could be predicted for this swatch."
        self.recipe_label = QLabel(text)
        self.recipe_label.setWordWrap(True)
        col.addWidget(self.recipe_label)
        self.check = QCheckBox("Add to library")
        col.addWidget(self.check)
        # Word-wrapped labels give a fixed-width frame no height of their own, so set it from the text.
        col.activate()
        self.setFixedHeight(col.totalHeightForWidth(CARD_WIDTH))

    def checked(self):
        return self.check.isChecked()


class ExtractedPanel(QFrame):
    """The project's unreviewed swatches, with the buttons that act on the ticked ones (Add selected and
    Delete Selected stay disabled while nothing is ticked)."""

    def __init__(self):
        super().__init__()
        panels.mark(self)
        self.cards = []
        col = QVBoxLayout(self)
        head = QHBoxLayout()
        title = QLabel("Extracted Palette")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 2); title.setFont(f)
        head.addWidget(title); head.addStretch(1)
        self.source = QLabel("")
        self.source.setFixedSize(90, 60)
        self.source.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(self.source)
        col.addLayout(head)
        self.note = QLabel("Check the swatches you want, then add them to the library.")
        col.addWidget(self.note)
        row = QHBoxLayout()
        self.add_button = QPushButton("Add selected to library")
        self.select_all_button = QPushButton("Select All")
        self.delete_button = QPushButton("Delete Selected")
        self.ignore_custom = QCheckBox("Ignore custom colors")
        for w in (self.add_button, self.select_all_button, self.delete_button, self.ignore_custom):
            row.addWidget(w)
        row.addStretch(1)
        col.addLayout(row)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setMinimumHeight(220)
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.scroll.setWidget(holder)
        self.scroll.viewport().installEventFilter(self)
        col.addWidget(self.scroll)

    def set_swatches(self, swatches, source_path=None):
        for c in self.cards:
            c.hide(); c.setParent(None); c.deleteLater()
        self.cards = [SwatchCard(s) for s in swatches]
        for c in self.cards:
            c.check.toggled.connect(self.update_buttons)
        pixmap = QPixmap(str(source_path)) if source_path else QPixmap()
        if pixmap.isNull():
            self.source.setPixmap(QPixmap())
            self.source.setText("")
        else:
            self.source.setPixmap(pixmap.scaled(90, 60, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
        self._flow()
        self.update_buttons()

    def set_editable(self, editable):
        """In a project that is not active the swatches are shown, with nothing to press."""
        for w in (self.note, self.add_button, self.select_all_button, self.delete_button, self.ignore_custom):
            w.setVisible(editable)
        for card in self.cards:
            card.check.setVisible(editable)

    def update_buttons(self, *_):
        any_ticked = bool(self.selected_ids())
        self.add_button.setEnabled(any_ticked)
        self.delete_button.setEnabled(any_ticked)
        self.select_all_button.setEnabled(bool(self.cards))

    def _flow(self):
        while self.grid.count():
            self.grid.takeAt(0)
        columns = max(1, (self.scroll.viewport().width() - 16) // (CARD_WIDTH + 12))
        for i, card in enumerate(self.cards):
            self.grid.addWidget(card, i // columns, i % columns, Qt.AlignmentFlag.AlignTop)
            card.show()

    def eventFilter(self, obj, event):
        if obj is self.scroll.viewport() and event.type() == QEvent.Type.Resize and self.cards:
            self._flow()
        return super().eventFilter(obj, event)

    def selected_ids(self):
        return [c.swatch_data["id"] for c in self.cards if c.checked()]

    def select_all(self):
        for c in self.cards:
            c.check.setChecked(True)
