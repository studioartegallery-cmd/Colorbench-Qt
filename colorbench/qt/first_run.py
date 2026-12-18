# rev 1.0
"""
colorbench/qt/first_run.py

Qt migration step 6. The very first start has no library yet. This asks once: bring an existing library across
(a copy; the old one is never changed) or begin with a new one. `ask()` returns the folder to copy from, or None for a
new library, and is the seam tests replace.
"""

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QLabel, QPushButton, QRadioButton, QVBoxLayout, QButtonGroup,
)

from colorbench.core import data_migration


class FirstRunDialog(QDialog):
    def __init__(self, sources, data_dir, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Welcome to ColorBench")
        self.data_dir = Path(data_dir)
        self.chosen_folder = None                 # a folder picked by hand
        layout = QVBoxLayout(self)
        self.heading = QLabel("<b>Where is your library?</b>")
        layout.addWidget(self.heading)
        self.intro = QLabel(f"ColorBench keeps its library in {self.data_dir}. There is none there yet.\n"
                            "You can copy an existing library into it (the original is left exactly as it is), "
                            "or start with a new one.")
        self.intro.setWordWrap(True)
        layout.addWidget(self.intro)
        self.group = QButtonGroup(self)
        self.options = []                         # (radio button, folder or None)
        for folder in sources:
            self._add_option(f"Copy my library from {folder}", folder)
        self.pick_radio = self._add_option("Copy a library from another folder…", None)
        self.pick_radio.setVisible(False)         # shown once a folder has been picked
        self.new_radio = self._add_option("Start with a new library", None, key="new")
        (self.options[0][0] if sources else self.new_radio).setChecked(True)
        self.browse_button = QPushButton("Choose another folder…")
        self.browse_button.clicked.connect(self.browse)
        layout.addWidget(self.browse_button)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #c0392b;")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _add_option(self, text, folder, key=None):
        radio = QRadioButton(text)
        self.group.addButton(radio)
        self.layout().addWidget(radio)
        self.options.append((radio, folder))
        if key == "new":
            self.options.pop()                    # "new" is not a folder option
        return radio

    def browse(self, *, folder=None):
        """Pick a folder by hand (the seam for tests is the `folder` argument)."""
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self, "Folder that holds colorbench.db", str(Path.home()))
        if not folder:
            return
        if not data_migration.library_in(folder):
            self.error.setText(f"There is no ColorBench library (colorbench.db) in {folder}.")
            return
        self.error.setText("")
        self.chosen_folder = Path(folder)
        self.pick_radio.setText(f"Copy my library from {folder}")
        self.pick_radio.setVisible(True)
        self.pick_radio.setChecked(True)

    def selection(self):
        """The folder to copy from, or None for a new library."""
        if self.new_radio.isChecked():
            return None
        if self.pick_radio.isChecked():
            return self.chosen_folder
        for radio, folder in self.options:
            if radio.isChecked() and folder is not None:
                return folder
        return None


def ask(sources, data_dir):
    """Run the question. Returns (proceed, folder): proceed False means the person closed it (quit); folder None means
    a new library."""
    dialog = FirstRunDialog(sources, data_dir)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return False, None
    return True, dialog.selection()
