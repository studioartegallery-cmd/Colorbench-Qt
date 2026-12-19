# rev 1.0
"""
colorbench/qt/batch_dialog.py

The Prepare batch window, shared by the Mixer, Prediction and the Color Card: a box with the batch weight (10 g to
start, type over it) and the grams of each paint in the recipe.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from colorbench.core import batch
from colorbench.qt.mixer_page import set_swatch, swatch


class BatchDialog(QDialog):
    def __init__(self, ingredients, parent=None):
        """`ingredients`: dicts with number, name, percentage, hex and (optionally) brand. A paint at 0% is left out."""
        super().__init__(parent)
        self.setWindowTitle("Prepare batch")
        self.setMinimumWidth(420)
        self.ingredients = [i for i in ingredients if i["percentage"] > 0]
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Batch weight"))
        self.total = QDoubleSpinBox()
        self.total.setRange(0.01, 10000)
        self.total.setDecimals(2)
        self.total.setSuffix(" g")
        self.total.setValue(batch.DEFAULT_GRAMS)
        top.addWidget(self.total)
        top.addStretch(1)
        layout.addLayout(top)

        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self.name_labels, self.gram_labels = [], []
        for row, ing in enumerate(self.ingredients):
            sw = swatch(22)
            set_swatch(sw, ing["hex"])
            brand = f" ({ing['brand']})" if ing.get("brand") else ""
            name = QLabel(f"#{ing['number']} {ing['name']}{brand}")
            grams = QLabel("")
            f = grams.font(); f.setBold(True); grams.setFont(f)
            grams.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(sw, row, 0)
            grid.addWidget(name, row, 1)
            grid.addWidget(grams, row, 2)
            self.name_labels.append(name)
            self.gram_labels.append(grams)
        layout.addLayout(grid)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.total.valueChanged.connect(self._weigh)
        self._weigh()
        self.total.setFocus()
        self.total.selectAll()          # typing a number replaces the 10

    def _weigh(self, *_):
        grams = batch.batch_grams([i["percentage"] for i in self.ingredients], self.total.value())
        for label, value in zip(self.gram_labels, grams):
            label.setText(f"{value:.2f} g" if value else "under 0.01 g")
