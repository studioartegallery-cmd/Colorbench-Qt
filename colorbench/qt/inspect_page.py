# rev 1.1
"""
colorbench/qt/inspect_page.py

The Inspect page (Qt migration step 4n): choose a photograph, see its average color, then Done (hand the
color and the photo to Prediction, whose Accept saves it with the photo) or Exit. The measuring runs on a
worker thread, since a camera original can take a moment to read.
"""

import sqlite3
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from colorbench.qt import panels
from colorbench.core import images, inspect_photo
from colorbench.qt.mixer_page import set_swatch, swatch

PHOTO_FILTER = "Photos (*.jpg *.jpeg *.png *.webp *.tif *.tiff)"


class MeasureWorker(QThread):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, path):
        super().__init__()
        self.path = path

    def run(self):
        try:
            self.succeeded.emit(inspect_photo.measure_image(self.path))
        except images.IMAGE_ERRORS as exc:
            self.failed.emit(f"could not read that photo -- {exc}")
        except Exception as exc:                          # never leave the page waiting on a dead thread
            self.failed.emit(f"could not measure that photo -- {exc}")


class InspectPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.path = None
        self.hex = None
        self.worker = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        title = QLabel("Inspect")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        outer.addWidget(title)
        intro = QLabel("Choose a photograph of a color. Every pixel is averaged into one color, which you can then "
                       "take to Prediction to find a recipe and save with the photo.")
        intro.setWordWrap(True)
        outer.addWidget(intro)
        row = QHBoxLayout()
        self.choose_button = QPushButton("Choose Photo…")
        row.addWidget(self.choose_button); row.addStretch(1)
        outer.addLayout(row)
        self.preview = QLabel("No photo chosen")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        panels.mark(self.preview)
        self.preview.setMinimumHeight(240)
        outer.addWidget(self.preview, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

        self.result_row = QWidget()
        rr = QHBoxLayout(self.result_row)
        rr.setContentsMargins(0, 0, 0, 0)
        self.swatch = swatch(90)
        rr.addWidget(self.swatch)
        col = QVBoxLayout()
        self.hex_label = QLabel("")
        hf = self.hex_label.font(); hf.setBold(True); hf.setPointSizeF(hf.pointSizeF() + 4); self.hex_label.setFont(hf)
        self.copy_button = QPushButton("Copy hex")
        self.copy_note = QLabel("")
        col.addWidget(self.hex_label); col.addWidget(self.copy_button); col.addWidget(self.copy_note)
        rr.addLayout(col); rr.addStretch(1)
        self.result_row.hide()
        outer.addWidget(self.result_row)

        flow = panels.mark(QFrame())
        fl = QVBoxLayout(flow)
        self.workflow = {}
        for key, text, start in (("source", "Source file", "No file selected"), ("measurement", "Measurement", "Not measured"),
                                 ("hex", "Hex", "—")):
            cap = QLabel(text); cap.setEnabled(False)
            val = QLabel(start)
            fl.addWidget(cap); fl.addWidget(val)
            self.workflow[key] = val
        outer.addWidget(flow)

        actions = QHBoxLayout()
        self.done_button = QPushButton("Done")
        self.done_button.setEnabled(False)
        self.exit_button = QPushButton("Exit")
        actions.addWidget(self.done_button); actions.addWidget(self.exit_button); actions.addStretch(1)
        outer.addLayout(actions)

        self.choose_button.clicked.connect(self.choose_photo)
        self.copy_button.clicked.connect(self.copy_hex)
        self.done_button.clicked.connect(self.done)
        self.exit_button.clicked.connect(self.exit)

    def refresh(self):
        pass

    # ----- choosing and measuring --------------------------------------------------------------------------
    def choose_photo(self):
        path = self._choose_photo()
        if path:
            self.load_photo(path)

    def load_photo(self, path):
        if self.worker is not None:
            return
        self.path, self.hex = path, None
        self.done_button.setEnabled(False)
        self.result_row.hide()
        self.copy_note.setText("")
        self.workflow["source"].setText(Path(path).name)
        self.workflow["measurement"].setText("Measuring…")
        self.workflow["hex"].setText("—")
        self.status.setText("Measuring the photo…")
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.preview.setPixmap(QPixmap())
            self.preview.setText("No preview for this file")
        else:
            self.preview.setText("")
            self.preview.setPixmap(pixmap.scaled(520, 300, Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))
        self.choose_button.setEnabled(False)
        worker = MeasureWorker(path)
        self.worker = worker
        worker.succeeded.connect(self._measured)
        worker.failed.connect(self._failed)
        worker.finished.connect(self._finished)
        worker.start()

    def _measured(self, hex_value):
        self.hex = hex_value
        set_swatch(self.swatch, hex_value)
        self.hex_label.setText(hex_value)
        self.result_row.show()
        self.workflow["measurement"].setText("Measured")
        self.workflow["hex"].setText(hex_value)
        self.status.setText("Done measuring. Press Done to find a recipe for this color.")
        self.done_button.setEnabled(True)

    def _failed(self, message):
        self.path = None
        self.workflow["measurement"].setText("Failed")
        self.status.setText(message[0].upper() + message[1:])

    def _finished(self):
        worker, self.worker = self.worker, None
        self.choose_button.setEnabled(True)
        if worker is not None:
            worker.deleteLater()

    def wait_for_work(self, timeout_ms=60000):
        from PySide6.QtCore import QCoreApplication
        if self.worker is not None:
            self.worker.wait(timeout_ms)
            QCoreApplication.processEvents()

    def shutdown(self):
        if self.worker is not None:
            self.worker.wait(60000)

    # ----- actions ---------------------------------------------------------------------------------------------
    def copy_hex(self):
        if self.hex:
            self._copy(self.hex)
            self.copy_note.setText(f"Copied {self.hex}")

    def done(self):
        """Hand the measured color and the photo to Prediction."""
        if not self.hex or not self.path:
            return
        if self.context.navigator:
            self.context.navigator("prediction", target_hex=self.hex, photo=(self.path, Path(self.path).name))

    def exit(self):
        self.clear()
        if self.context.navigator:
            self.context.navigator("library")

    def clear(self):
        self.path = self.hex = None
        self.preview.setPixmap(QPixmap())
        self.preview.setText("No photo chosen")
        self.result_row.hide()
        self.done_button.setEnabled(False)
        self.status.setText("")
        self.copy_note.setText("")
        self.workflow["source"].setText("No file selected")
        self.workflow["measurement"].setText("Not measured")
        self.workflow["hex"].setText("—")

    # ----- seams -------------------------------------------------------------------------------------------------
    def _choose_photo(self):
        return QFileDialog.getOpenFileName(self, "Choose a photograph", "", PHOTO_FILTER)[0]

    def _copy(self, text):
        QGuiApplication.clipboard().setText(text)
