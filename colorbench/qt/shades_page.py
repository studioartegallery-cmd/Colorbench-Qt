# rev 1.5
"""
colorbench/qt/shades_page.py

The Shades page: pick a start and an end color (from the library, or type a hex),
press Run, and get a 20-step gradient card interpolated in CIE L*a*b*. Library
colors can be saved: as a PNG picture of the card, as a vector PDF, or linked to a
project. Saved sets are listed on the right and in Browse Saved Shades, where
each can be opened, linked to a project or deleted.
"""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from colorbench.core import palette as core_palette
from colorbench.core import database, library, mixing, projects as core_projects, settings as core_settings, shades
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.qt.mixer_page import set_swatch, swatch

COLUMNS = 10


class ShadesCard(QFrame):
    """The gradient card: title, 20 steps in two rows, start and end captions."""

    def __init__(self):
        super().__init__()
        self.setObjectName("shadesCard")
        self.setStyleSheet("#shadesCard { background: white; border: 1px solid #ddd; } #shadesCard QLabel { color: #2b2620; }")
        layout = QVBoxLayout(self)
        self.title = QLabel("")
        tf = self.title.font(); tf.setBold(True); tf.setPointSizeF(tf.pointSizeF() + 1); self.title.setFont(tf)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        layout.addWidget(self.title)
        self.grid = QGridLayout()
        self.grid.setSpacing(6)
        for col in range(COLUMNS):
            self.grid.setColumnStretch(col, 1)
        layout.addLayout(self.grid)
        foot = QHBoxLayout()
        self.start_label, self.end_label = QLabel(""), QLabel("")
        foot.addWidget(self.start_label, 1)
        foot.addWidget(self.end_label, 1, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(foot)
        self.cells = []

    def show_data(self, data):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                w.hide(); w.setParent(None); w.deleteLater()
        self.cells = []
        self.title.setText(shades.title_of(data))
        for step in data["steps"]:
            cell = QWidget()
            col = QVBoxLayout(cell)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            index = QLabel(str(step["index"]))
            index.setStyleSheet("color: #a89f8c; font-size: 9px;")
            sw = QFrame(); sw.setFixedHeight(54); sw.setMinimumWidth(56)
            sw.setStyleSheet(f"background: {step['hex']}; border: 1px solid #ddd4c0;")
            hex_label = QLabel(step["hex"]); hex_label.setStyleSheet("font-family: monospace; font-size: 10px;")
            pct = QLabel(shades.step_caption(step, data["start"]["name"], data["end"]["name"], data["steps_count"]))
            pct.setStyleSheet("color: #6b6455; font-size: 9px;")
            pct.setWordWrap(True)
            for w in (index, sw, hex_label, pct):
                col.addWidget(w)
            i = step["index"] - 1
            self.grid.addWidget(cell, i // COLUMNS, i % COLUMNS)
            self.cells.append({"index": step["index"], "hex": step["hex"], "caption": pct.text()})
        self.start_label.setText(f"Start: {data['start']['name']} ({data['start']['hex']})")
        self.end_label.setText(f"End: {data['end']['name']} ({data['end']['hex']})")

    def save_png(self, path):
        """Write a picture of the card as it is on screen. Raises OSError if it cannot."""
        if not self.grab().save(str(path), "PNG"):
            raise OSError(f"could not write {path}")


class EndPicker(QWidget):
    """One end of the pair: a button that opens the picker, plus a typed-hex box."""

    def __init__(self, caption):
        super().__init__()
        self.color = None            # {"number": str|None, "name", "hex"}
        box = QGroupBox(caption)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        lay = QVBoxLayout(box)
        row = QHBoxLayout()
        self.swatch = swatch(40)
        self.button = QPushButton("Choose a color…")
        self.button.setStyleSheet("text-align: left; padding: 6px;")
        row.addWidget(self.swatch)
        row.addWidget(self.button, 1)
        lay.addLayout(row)
        self.meta = QLabel("Library color")
        self.meta.setEnabled(False)
        lay.addWidget(self.meta)
        hex_row = QHBoxLayout()
        self.hex_input = QLineEdit()
        self.hex_input.setPlaceholderText("or type #RRGGBB")
        self.hex_input.setMaximumWidth(150)
        self.use_button = QPushButton("Use")
        hex_row.addWidget(self.hex_input)
        hex_row.addWidget(self.use_button)
        hex_row.addStretch(1)
        lay.addLayout(hex_row)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #c0392b;")
        lay.addWidget(self.error)

    def set_color(self, color):
        self.color = color
        set_swatch(self.swatch, color["hex"] if color else None)
        if color is None:
            self.button.setText("Choose a color…")
            self.meta.setText("Library color")
        elif color["number"] is None:
            self.button.setText("Custom Hex")
            self.meta.setText(f"{color['hex']} · not in Library")
        else:
            self.button.setText(color["name"])
            self.meta.setText(f"#{color['number']} · {color['hex']}")
        self.error.setText("")

    def clear(self):
        self.set_color(None)
        self.hex_input.clear()


class SavedShadesDialog(QDialog):
    """Browse Saved Shades: one row per set, newest first."""

    def __init__(self, page, entries, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Saved shades")
        self.resize(640, 480)
        self.page = page
        layout = QVBoxLayout(self)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        self.empty = QLabel("No saved shades yet -- Save Image or Save as PDF once, and it'll show up here.")
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)
        self.feedback = QLabel("")
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        row = QHBoxLayout()
        self.open_button = QPushButton("Open")
        self.project_button = QPushButton("Save to Project…")
        self.delete_button = QPushButton("Delete")
        for b in (self.open_button, self.project_button, self.delete_button):
            row.addWidget(b)
        row.addStretch(1)
        close = QPushButton("Close")
        row.addWidget(close)
        layout.addLayout(row)
        close.clicked.connect(self.accept)
        self.open_button.clicked.connect(self.open_current)
        self.project_button.clicked.connect(self.project_current)
        self.delete_button.clicked.connect(self.delete_current)
        self.list.itemDoubleClicked.connect(lambda _i: self.open_current())
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.load(entries)

    def load(self, entries):
        self.list.clear()
        for e in entries:
            item = QListWidgetItem(f"{e['start_name']} → {e['end_name']}    {e.get('created_at') or ''}")
            item.setData(Qt.ItemDataRole.UserRole, e)
            self.list.addItem(item)
        if entries:
            self.list.setCurrentRow(0)
        self.empty.setVisible(not entries)
        self._update_buttons()

    def current(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _update_buttons(self):
        on = self.current() is not None
        for b in (self.open_button, self.project_button, self.delete_button):
            b.setEnabled(on)

    def open_current(self):
        entry = self.current()
        if entry:
            self.page.open_entry(entry)

    def project_current(self):
        entry = self.current()
        if entry:
            self.feedback.setText(self.page.save_pair_to_project(entry["start_number"], entry["end_number"],
                                                                 f"{entry['start_name']} → {entry['end_name']}"))

    def delete_current(self):
        entry = self.current()
        if entry and self.page.delete_entry(entry):
            self.load(self.page.saved_entries())


class ShadeViewDialog(QDialog):
    """One saved set rebuilt from its two library colors. With `project_id` (opened from a
    project's Browse Project Shades, rev 1.1) it is the reduced view: no re-export, and the
    last button only unlinks the set from that project instead of deleting it."""

    def __init__(self, page, entry, parent=None, project_id=None):
        super().__init__(parent)
        self.project_id = project_id
        self.setWindowTitle("Saved shade")
        self.resize(820, 420)
        self.page, self.entry, self.data = page, entry, None
        layout = QVBoxLayout(self)
        self.card = ShadesCard()
        self.message = QLabel("Loading…")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        layout.addWidget(self.card)
        self.feedback = QLabel("")
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        row = QHBoxLayout()
        self.image_button = QPushButton("Save Image")
        self.project_button = QPushButton("Save to Project…")
        self.delete_button = QPushButton("Delete")
        for b in (self.image_button, self.project_button, self.delete_button):
            row.addWidget(b)
        row.addStretch(1)
        close = QPushButton("Close")
        row.addWidget(close)
        layout.addLayout(row)
        close.clicked.connect(self.accept)
        self.image_button.clicked.connect(self.save_image)
        self.project_button.clicked.connect(self.save_project)
        self.delete_button.clicked.connect(self.delete)
        self.card.hide()
        if project_id is not None:
            for b in (self.image_button, self.project_button, close):
                b.hide()
            self.delete_button.setText("Remove from Project")
            with database.connection(page.context.db_path) as conn:
                active = core_projects.active_project(conn)
            self.delete_button.setVisible(active is not None and active["id"] == project_id)
        self.load()

    def load(self):
        e = self.entry
        try:
            with database.connection(self.page.context.db_path) as conn:
                self.data = shades.generate(conn, e["start_number"], "", e["end_number"], "")
        except shades.ShadesError as exc:
            self.message.setText(f"Could not rebuild this shade: {exc}")
            for b in (self.image_button, self.project_button):
                b.setEnabled(False)
            return
        self.message.hide()
        self.card.show_data(self.data)
        self.card.show()

    def save_image(self):
        self.feedback.setText(self.page.save_image_of(self.card, self.entry["start_number"], self.entry["end_number"]))

    def save_project(self):
        self.feedback.setText(self.page.save_pair_to_project(self.entry["start_number"], self.entry["end_number"],
                                                             f"{self.entry['start_name']} → {self.entry['end_name']}"))

    def delete(self):
        if self.project_id is not None:
            self.remove_from_project()
        elif self.page.delete_entry(self.entry):
            self.accept()

    def remove_from_project(self):
        if not self._confirm("Remove this shade set from the project? It stays saved and still appears in "
                             "the Shades page's own Browse saved shades list."):
            return
        try:
            with database.connection(self.page.context.db_path) as conn:
                shades.remove_from_project(conn, self.entry["id"], self.project_id)
        except shades.ShadesError as exc:
            self.feedback.setText(str(exc))
            return
        except sqlite3.Error as exc:
            self.feedback.setText(f"Could not remove this shade from the project: {exc}")
            return
        self.accept()

    def _confirm(self, text):
        return QMessageBox.question(self, "Remove from project", text) == QMessageBox.StandardButton.Yes



class ShadesPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.medium, self.brand, self.basic_only = "Acrylic", "", False
        self.project = None
        self.data = None             # the gradient on the card
        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)

        left = QVBoxLayout()
        title = QLabel("Shades")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        left.addWidget(title)
        self.context_label = QLabel()
        left.addWidget(self.context_label)
        pair = QHBoxLayout()
        self.start, self.end = EndPicker("Start"), EndPicker("End")
        pair.addWidget(self.start)
        pair.addWidget(self.end)
        left.addLayout(pair)
        run = QHBoxLayout()
        self.run_button = QPushButton("Run")
        self.reset_button = QPushButton("Reset")
        self.error = QLabel("")
        self.error.setStyleSheet("color: #c0392b;")
        self.error.setWordWrap(True)
        run.addWidget(self.run_button); run.addWidget(self.reset_button); run.addWidget(self.error, 1)
        left.addLayout(run)
        self.status = QLabel("Waiting for endpoints")
        self.status.setEnabled(False)
        left.addWidget(self.status)
        self.hint = QLabel("Pick a start and an end color, then press Run.")
        self.hint.setEnabled(False)
        left.addWidget(self.hint)
        self.card = ShadesCard()
        self.card.hide()
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget(); hl = QVBoxLayout(holder); hl.addWidget(self.card); hl.addStretch(1)
        scroll.setWidget(holder)
        left.addWidget(scroll, 1)
        actions = QHBoxLayout()
        self.image_button = QPushButton("Save Image")
        self.pdf_button = QPushButton("Save as PDF")
        self.project_button = QPushButton("Save to Project…")
        for b in (self.image_button, self.pdf_button, self.project_button):
            actions.addWidget(b)
        actions.addStretch(1)
        self.actions_row = QWidget(); self.actions_row.setLayout(actions)
        left.addWidget(self.actions_row)
        self.custom_note = QLabel("Custom hex colors can be generated but not saved. Add them to the library to save.")
        self.custom_note.setWordWrap(True)
        self.custom_note.setEnabled(False)
        left.addWidget(self.custom_note)
        self.feedback = QLabel("")
        self.feedback.setWordWrap(True)
        left.addWidget(self.feedback)
        outer.addLayout(left, 1)

        side = QVBoxLayout()
        box = QGroupBox("Shades inspector")
        bl = QVBoxLayout(box)
        pair_row = QHBoxLayout()
        self.ins_start, self.ins_end = swatch(36), swatch(36)
        pair_row.addWidget(self.ins_start); pair_row.addWidget(self.ins_end); pair_row.addStretch(1)
        bl.addLayout(pair_row)
        self.ins_names = QLabel("Start: not selected\nEnd: not selected")
        self.ins_names.setWordWrap(True)
        self.ins_save = QLabel("Select two Library colors")
        bl.addWidget(self.ins_names)
        bl.addWidget(self.ins_save)
        bl.addWidget(QLabel("Recent saved shades"))
        self.recent = QListWidget()
        self.recent.setMaximumHeight(130)
        bl.addWidget(self.recent)
        self.browse_button = QPushButton("Browse Saved Shades")
        bl.addWidget(self.browse_button)
        bl.addStretch(1)
        box.setFixedWidth(250)
        side.addWidget(box)
        outer.addLayout(side)

        self.start.button.clicked.connect(lambda: self.choose(self.start))
        self.end.button.clicked.connect(lambda: self.choose(self.end))
        self.start.use_button.clicked.connect(lambda: self.use_hex(self.start))
        self.end.use_button.clicked.connect(lambda: self.use_hex(self.end))
        self.start.hex_input.returnPressed.connect(lambda: self.use_hex(self.start))
        self.end.hex_input.returnPressed.connect(lambda: self.use_hex(self.end))
        self.run_button.clicked.connect(self.run)
        self.reset_button.clicked.connect(self.reset)
        self.image_button.clicked.connect(self.save_image)
        self.pdf_button.clicked.connect(self.save_pdf)
        self.project_button.clicked.connect(self.save_project)
        self.browse_button.clicked.connect(self.browse)
        self.recent.itemActivated.connect(lambda item: self.open_entry(item.data(Qt.ItemDataRole.UserRole)))
        self.recent.itemClicked.connect(lambda item: self.open_entry(item.data(Qt.ItemDataRole.UserRole)))
        self._update_state()
        self.actions_row.hide()
        self.custom_note.hide()

    @property
    def shades_dir(self):
        return self.context.db_path.parent / "shades"

    # ----- loading -----------------------------------------------------------------------------------------
    def refresh(self):
        try:
            with database.connection(self.context.db_path) as conn:
                s = core_settings.get_settings(conn)
                index = library.LibraryIndex.build(library.load_colors(conn))
                self.medium, self.brand = library.working_context(conn, index)
                self.project = core_projects.active_project(conn)
                pool = core_palette.pool_label(conn, s["prediction_pool"], self.brand, self.medium,
                                               self.context.state.ignore_custom_colors)
            self.basic_only = s["prediction_pool"] == "basic"
        except sqlite3.Error as exc:
            self.error.setText(f"Could not read the database: {exc}")
            return
        flag = "ON" if self.context.state.ignore_custom_colors else "OFF"
        self.context_label.setText(f"Working in: {self.medium} · {self.brand}   |   Searching: {pool} · Ignore Custom Colors {flag}")
        self._load_recent()

    def _load_recent(self):
        self.recent.clear()
        for e in self.saved_entries()[:4]:
            item = QListWidgetItem(f"{e['start_name']} → {e['end_name']}")
            item.setData(Qt.ItemDataRole.UserRole, e)
            self.recent.addItem(item)
        if self.recent.count() == 0:
            self.recent.addItem("No saved shades yet.")
            self.recent.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

    def saved_entries(self):
        try:
            with database.connection(self.context.db_path) as conn:
                return shades.list_saved(conn, brand=self.brand)
        except sqlite3.Error:
            return []

    # ----- the two ends ----------------------------------------------------------------------------------------------
    def choose(self, side):
        def search(text):
            try:
                with database.connection(self.context.db_path) as conn:
                    return mixing.slot_choices(conn, self.medium, self.brand, basic_only=self.basic_only,
                                               ignore_custom=self.context.state.ignore_custom_colors, text=text)
            except sqlite3.Error:
                return []
        dialog = ColorPickerDialog(search, title="Choose a color", confirm_text="Use this color", parent=self)
        if not self._run_dialog(dialog) or not dialog.chosen:
            return
        with database.connection(self.context.db_path) as conn:
            row = conn.execute("SELECT number, name, hex_value FROM colors WHERE number = ?", (dialog.chosen,)).fetchone()
        if row is not None:
            side.set_color({"number": row["number"], "name": row["name"], "hex": row["hex_value"]})
            self._update_state()

    def use_hex(self, side):
        value = shades.normalise_hex(side.hex_input.text())
        if value is None:
            side.error.setText("Enter a valid 6-digit hex, like #A3C29B.")
            return
        side.set_color({"number": None, "name": "Custom hex " + value, "hex": value})
        self._update_state()

    def _same(self):
        a, b = self.start.color, self.end.color
        if a is None or b is None:
            return False
        if a["number"] is not None or b["number"] is not None:
            return a["number"] is not None and a["number"] == b["number"]
        return a["hex"].lower() == b["hex"].lower()

    def _update_state(self):
        a, b = self.start.color, self.end.color
        set_swatch(self.ins_start, a["hex"] if a else None)
        set_swatch(self.ins_end, b["hex"] if b else None)
        self.ins_names.setText(f"Start: {a['name'] if a else 'not selected'}\nEnd: {b['name'] if b else 'not selected'}")
        self.ins_save.setText(("Library colors · savable" if a["number"] is not None and b["number"] is not None
                               else "Custom Hex · export only") if a and b else "Select two Library colors")
        self.error.setText("")
        if a is None or b is None:
            self.run_button.setEnabled(False)
        elif self._same():
            self.run_button.setEnabled(False)
            self.error.setText("Start and end need to be two different colors.")
        else:
            self.run_button.setEnabled(True)

    def reset(self):
        self.start.clear(); self.end.clear()
        self.data = None
        self.card.hide(); self.actions_row.hide(); self.custom_note.hide()
        self.hint.show()
        self.status.setText("Waiting for endpoints")
        self.feedback.setText("")
        self._update_state()

    # ----- run ------------------------------------------------------------------------------------------------------------
    def run(self):
        a, b = self.start.color, self.end.color
        if a is None or b is None:
            return
        try:
            with database.connection(self.context.db_path) as conn:
                data = shades.generate(conn, a["number"] or "", "" if a["number"] else a["hex"],
                                       b["number"] or "", "" if b["number"] else b["hex"])
        except shades.ShadesError as exc:
            self.error.setText(str(exc))
            return
        except sqlite3.Error as exc:
            self.error.setText(f"Could not read the database: {exc}")
            return
        self.data = data
        self.card.show_data(data)
        self.card.show()
        self.hint.hide()
        self.status.setText("Generated")
        self.feedback.setText("")
        can_save = data["start"]["number"] is not None and data["end"]["number"] is not None
        self.actions_row.setVisible(can_save)
        self.custom_note.setVisible(not can_save)

    # ----- saving ----------------------------------------------------------------------------------------------------------------
    def _numbers(self):
        return self.data["start"]["number"], self.data["end"]["number"]

    def save_image_of(self, card, start_number, end_number):
        try:
            with database.connection(self.context.db_path) as conn:
                name = shades.save_image(conn, self.shades_dir, start_number, end_number, card.save_png)
        except shades.ShadesError as exc:
            return str(exc)
        except sqlite3.Error as exc:
            return f"Could not save the image: {exc}"
        self._load_recent()
        return f"Saved as {name}"

    def save_image(self):
        if self.data:
            self.feedback.setText(self.save_image_of(self.card, *self._numbers()))

    def save_pdf(self):
        if not self.data:
            return
        try:
            with database.connection(self.context.db_path) as conn:
                name = shades.save_pdf(conn, self.shades_dir, *self._numbers())
        except shades.ShadesError as exc:
            self.feedback.setText(str(exc))
            return
        except sqlite3.Error as exc:
            self.feedback.setText(f"Could not save the PDF: {exc}")
            return
        self.feedback.setText(f"Saved as {name}")
        self._load_recent()

    def save_project(self):
        if self.data:
            label = f"{self.data['start']['name']} → {self.data['end']['name']}"
            self.feedback.setText(self.save_pair_to_project(*self._numbers(), label))

    def save_pair_to_project(self, start_number, end_number, label):
        """Link the pair to the active project, after a confirmation. Returns the message to show."""
        try:
            with database.connection(self.context.db_path) as conn:
                project = core_projects.active_project(conn)
                holder = self._other_project(conn, "s.start_number = ? AND s.end_number = ?",
                                             (start_number, end_number), project)
        except sqlite3.Error as exc:
            return f"Could not read the database: {exc}"
        if project is None:
            return "No active project -- press Make Active on the Projects page first."
        if holder:
            return f"This set is in {holder}, which is not active. Make {holder} active to move it."
        if not self._confirm_project(label, project["name"]):
            return ""
        project_id = project["id"]
        try:
            with database.connection(self.context.db_path) as conn:
                res = shades.save_to_project(conn, start_number, end_number, project_id)
        except shades.ShadesError as exc:
            return str(exc)
        except sqlite3.Error as exc:
            return f"Could not save to that project: {exc}"
        self._load_recent()
        return f"Saved to {res['project_name']}."

    # ----- browse / saved sets ---------------------------------------------------------------------------------------------------------
    def browse(self):
        self._run_dialog(SavedShadesDialog(self, self.saved_entries(), self))

    def open_entry(self, entry):
        if entry:
            self._run_dialog(ShadeViewDialog(self, entry, self))

    def open_item(self, item_id):
        """Hand-off from another page: show the saved set with this id."""
        for e in self.saved_entries():
            if e["id"] == item_id:
                self.open_entry(e)
                return

    def _other_project(self, conn, where, values, active):
        """The name of a project, other than the active one, that holds the saved set; else None."""
        row = conn.execute("SELECT p.id, p.name FROM shades_exports s JOIN projects p ON p.id = s.project_id "
                           f"WHERE {where}", values).fetchone()
        return row["name"] if row and (active is None or row["id"] != active["id"]) else None

    def delete_entry(self, entry):
        try:
            with database.connection(self.context.db_path) as conn:
                holder = self._other_project(conn, "s.id = ?", (entry["id"],), core_projects.active_project(conn))
        except sqlite3.Error as exc:
            self.feedback.setText(f"Could not delete: {exc}")
            return False
        if holder:
            self._tell(f"This set is in {holder}, which is not active. Make {holder} active to delete it.")
            return False
        if not self._confirm(f"Delete this saved shade? This removes it from the list and deletes its saved files.\n\n"
                             f"{entry['start_name']} → {entry['end_name']}"):
            return False
        try:
            with database.connection(self.context.db_path) as conn:
                shades.delete_saved(conn, self.shades_dir, entry["id"])
        except shades.ShadesError:
            pass                      # already gone: the list is refreshed either way
        except sqlite3.Error as exc:
            self.feedback.setText(f"Could not delete: {exc}")
            return False
        self._load_recent()
        return True

    # ----- seams ----------------------------------------------------------------------------------------------------------------------------
    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _tell(self, text):
        QMessageBox.information(self, "Saved shades", text)

    def _confirm(self, text):
        return QMessageBox.question(self, "Delete saved shade", text) == QMessageBox.StandardButton.Yes

    def _confirm_project(self, label, project_name):
        return QMessageBox.question(self, "Save to project",
                                    f'Save "{label}" to {project_name}?') == QMessageBox.StandardButton.Yes
