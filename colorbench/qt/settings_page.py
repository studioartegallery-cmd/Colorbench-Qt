# rev 1.3
"""
colorbench/qt/settings_page.py

The Settings page: welcome screen and activity log, the defaults the Mixer /
Palette / Prediction start from, the Family / Brand / Medium lists, Container
presets and Screen profiles. Every change is saved through
colorbench.core.settings; refused changes show their message in place.
"""

import sqlite3
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QRadioButton, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)

from colorbench.core import database, settings as core

ID_ROLE = Qt.ItemDataRole.UserRole


def _hint(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setEnabled(False)
    return label


def _error_label():
    label = QLabel("")
    label.setWordWrap(True)
    label.setStyleSheet("color: #c0392b;")
    label.hide()
    return label


def _show_error(label, text):
    label.setText(text or "")
    label.setVisible(bool(text))


class NameListPanel(QGroupBox):
    """A manageable list (families, brands, mediums): name and how many colors use it,
    Delete (only when none do) and Add."""

    def __init__(self, title, hint, noun, loader, adder, deleter, page):
        super().__init__(title)
        self.page, self.noun = page, noun
        self.loader, self.adder, self.deleter = loader, adder, deleter
        layout = QVBoxLayout(self)
        layout.addWidget(_hint(hint))
        self.error = _error_label()
        layout.addWidget(self.error)
        self.list = QListWidget()
        self.list.setMaximumHeight(170)
        layout.addWidget(self.list)
        row = QHBoxLayout()
        self.delete_button = QPushButton("Delete")
        self.delete_button.setEnabled(False)
        self.name = QLineEdit()
        self.name.setPlaceholderText(f"New {noun} name")
        self.add_button = QPushButton("Add")
        row.addWidget(self.delete_button)
        row.addStretch(1)
        row.addWidget(self.name, 1)
        row.addWidget(self.add_button)
        layout.addLayout(row)
        self.list.currentItemChanged.connect(lambda *_: self._sync())
        self.delete_button.clicked.connect(self.delete_current)
        self.add_button.clicked.connect(self.add)
        self.name.returnPressed.connect(self.add)

    def reload(self):
        keep = self.current_name()
        self.list.clear()
        for entry in self.page.read(self.loader):
            n = entry["color_count"]
            item = QListWidgetItem(f"{entry['name']}   —   {n} color{'s' if n != 1 else ''}")
            item.setData(ID_ROLE, (entry["name"], n))
            self.list.addItem(item)
            if entry["name"] == keep:
                self.list.setCurrentItem(item)
        self._sync()

    def names(self):
        return [self.list.item(i).data(ID_ROLE)[0] for i in range(self.list.count())]

    def current_name(self):
        item = self.list.currentItem()
        return item.data(ID_ROLE)[0] if item else None

    def select(self, name):
        for i in range(self.list.count()):
            if self.list.item(i).data(ID_ROLE)[0] == name:
                self.list.setCurrentRow(i)

    def _sync(self):
        item = self.list.currentItem()
        deletable = item is not None and item.data(ID_ROLE)[1] == 0
        self.delete_button.setEnabled(deletable)
        self.delete_button.setToolTip("" if deletable or item is None else
                                      f"Still on {item.data(ID_ROLE)[1]} colors -- reassign them first.")

    def add(self):
        text = self.name.text()
        try:
            self.page.write(lambda conn: self.adder(conn, text))
        except core.SettingsError as exc:
            _show_error(self.error, str(exc))
            return
        _show_error(self.error, "")
        self.name.clear()
        self.reload()

    def delete_current(self):
        name = self.current_name()
        if name is None:
            return
        if not self.page._confirm(f"Delete {self.noun}", f'Delete the {self.noun} "{name}"?', ""):
            return
        try:
            self.page.write(lambda conn: self.deleter(conn, name))
        except core.SettingsError as exc:
            _show_error(self.error, str(exc))
            return
        _show_error(self.error, "")
        self.reload()


class PresetPanel(QGroupBox):
    def __init__(self, page):
        super().__init__("Container presets")
        self.page = page
        layout = QVBoxLayout(self)
        layout.addWidget(_hint(
            "A preset is a saved filling for all five mixer slots -- a physical container of premixed paint "
            "you come back to often. Any of the five pairs can be left blank; the Mixer's dropdown loads "
            "whichever numbers and percentages are here. Renaming or emptying a preset never touches the "
            "library or any saved mix."))
        self.error = _error_label()
        layout.addWidget(self.error)
        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setMaximumWidth(240)
        body.addWidget(self.list)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Untitled")
        form.addRow("Name", self.name)
        self.nums, self.pcts = [], []
        for i in range(1, core.PRESET_SLOTS + 1):
            row = QHBoxLayout()
            num = QLineEdit(); num.setPlaceholderText("#-#"); num.setMaximumWidth(110)
            pct = QLineEdit(); pct.setPlaceholderText("%"); pct.setMaximumWidth(90)
            row.addWidget(num); row.addWidget(pct); row.addStretch(1)
            form.addRow(f"Slot {i}", row)
            self.nums.append(num); self.pcts.append(pct)
        buttons = QHBoxLayout()
        self.new_button = QPushButton("New preset")
        self.save_button = QPushButton("Add preset")
        self.delete_button = QPushButton("Delete")
        for b in (self.new_button, self.delete_button):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(self.save_button)
        form.addRow(buttons)
        body.addLayout(form, 1)
        layout.addLayout(body)
        self.list.currentItemChanged.connect(lambda *_: self._load_selected())
        self.new_button.clicked.connect(self.start_new)
        self.save_button.clicked.connect(self.save)
        self.delete_button.clicked.connect(self.delete)
        self._rows = {}
        self.start_new()

    def reload(self, select_id=None):
        keep = select_id if select_id is not None else self.current_id()
        self.list.blockSignals(True)
        self.list.clear()
        self._rows = {p["id"]: p for p in self.page.read(core.presets)}
        for pid, p in self._rows.items():
            item = QListWidgetItem(p["name"])
            item.setData(ID_ROLE, pid)
            self.list.addItem(item)
            if pid == keep:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self._load_selected()

    def current_id(self):
        item = self.list.currentItem()
        return item.data(ID_ROLE) if item else None

    def start_new(self):
        self.list.blockSignals(True)
        self.list.setCurrentItem(None)
        self.list.blockSignals(False)
        self._fill({})

    def _load_selected(self):
        self._fill(self._rows.get(self.current_id(), {}))

    def _fill(self, preset):
        editing = bool(preset)
        self.name.setText(preset.get("name", ""))
        for i in range(core.PRESET_SLOTS):
            n, p = preset.get(f"slot{i + 1}_num"), preset.get(f"slot{i + 1}_pct")
            self.nums[i].setText("" if n is None else str(n))
            self.pcts[i].setText("" if p is None else f"{p:g}")
        self.save_button.setText("Save changes" if editing else "Add preset")
        self.delete_button.setEnabled(editing)
        _show_error(self.error, "")

    def slots(self):
        return [(self.nums[i].text(), self.pcts[i].text()) for i in range(core.PRESET_SLOTS)]

    def save(self):
        pid = self.current_id()
        name, slots = self.name.text(), self.slots()
        try:
            if pid is None:
                new_id = self.page.write(lambda conn: core.add_preset(conn, name, slots))
            else:
                self.page.write(lambda conn: core.update_preset(conn, pid, name, slots))
                new_id = pid
        except core.SettingsError as exc:
            _show_error(self.error, str(exc))
            return
        self.reload(select_id=new_id)

    def delete(self):
        pid = self.current_id()
        if pid is None:
            return
        if not self.page._confirm("Delete preset", f"Delete the preset “{self._rows[pid]['name']}”?", ""):
            return
        self.page.write(lambda conn: core.delete_preset(conn, pid))
        self.start_new()
        self.reload()


class ScreenPanel(QGroupBox):
    def __init__(self, page):
        super().__init__("Screens")
        self.page = page
        layout = QVBoxLayout(self)
        layout.addWidget(_hint(
            "Monitor profiles for wide-gamut swatch rendering. The Active screen's gamut is what every swatch "
            "in the app renders against; sRGB (or no screen marked active yet) renders as plain hex. Active is "
            "a single choice -- picking one always replaces whichever was active before."))
        self.error = _error_label()
        layout.addWidget(self.error)
        self.empty = _hint("No screens yet -- add one below. Until then, every swatch renders sRGB.")
        layout.addWidget(self.empty)
        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setMaximumWidth(260)
        body.addWidget(self.list)
        form = QFormLayout()
        self.name = QLineEdit()
        self.model = QLineEdit(); self.model.setPlaceholderText("Model (optional)")
        self.gamut = QComboBox()
        for key in core.GAMUT_MODES:
            self.gamut.addItem(core.GAMUT_LABELS[key], key)
        form.addRow("Name", self.name)
        form.addRow("Model", self.model)
        form.addRow("Gamut", self.gamut)
        buttons = QHBoxLayout()
        self.new_button = QPushButton("New screen")
        self.active_button = QPushButton("Make active")
        self.delete_button = QPushButton("Delete")
        self.save_button = QPushButton("Add screen")
        for b in (self.new_button, self.active_button, self.delete_button):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(self.save_button)
        form.addRow(buttons)
        body.addLayout(form, 1)
        layout.addLayout(body)
        self._rows = {}
        self.list.currentItemChanged.connect(lambda *_: self._load_selected())
        self.new_button.clicked.connect(self.start_new)
        self.save_button.clicked.connect(self.save)
        self.active_button.clicked.connect(self.make_active)
        self.delete_button.clicked.connect(self.delete)
        self.start_new()

    def reload(self, select_id=None):
        keep = select_id if select_id is not None else self.current_id()
        self.list.blockSignals(True)
        self.list.clear()
        self._rows = {s["id"]: s for s in self.page.read(core.screens)}
        for sid, s in self._rows.items():
            mark = "●" if s["is_active"] else "○"
            item = QListWidgetItem(f"{mark}  {s['name']}  ({core.GAMUT_LABELS.get(s['gamut_mode'], s['gamut_mode'])})")
            item.setData(ID_ROLE, sid)
            self.list.addItem(item)
            if sid == keep:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self.empty.setVisible(not self._rows)
        self._load_selected()

    def active_id(self):
        return next((sid for sid, s in self._rows.items() if s["is_active"]), None)

    def current_id(self):
        item = self.list.currentItem()
        return item.data(ID_ROLE) if item else None

    def start_new(self):
        self.list.blockSignals(True)
        self.list.setCurrentItem(None)
        self.list.blockSignals(False)
        self._fill(None)

    def _load_selected(self):
        self._fill(self._rows.get(self.current_id()))

    def _fill(self, screen):
        self.name.setText(screen["name"] if screen else "")
        self.model.setText((screen["model"] or "") if screen else "")
        self.gamut.setCurrentIndex(max(0, self.gamut.findData(screen["gamut_mode"])) if screen else 0)
        self.save_button.setText("Save changes" if screen else "Add screen")
        self.delete_button.setEnabled(screen is not None)
        self.active_button.setEnabled(screen is not None and not screen["is_active"])
        _show_error(self.error, "")

    def save(self):
        sid = self.current_id()
        name, model, gamut = self.name.text(), self.model.text(), self.gamut.currentData()
        try:
            if sid is None:
                new_id = self.page.write(lambda conn: core.add_screen(conn, name, model, gamut))
            else:
                self.page.write(lambda conn: core.update_screen(conn, sid, name, model, gamut))
                new_id = sid
        except core.SettingsError as exc:
            _show_error(self.error, str(exc))
            return
        self.reload(select_id=new_id)

    def make_active(self):
        sid = self.current_id()
        if sid is not None:
            self.page.write(lambda conn: core.set_active_screen(conn, sid))
            self.reload()

    def delete(self):
        sid = self.current_id()
        if sid is None:
            return
        if not self.page._confirm("Delete screen", f"Delete the screen “{self._rows[sid]['name']}”?", ""):
            return
        self.page.write(lambda conn: core.delete_screen(conn, sid))
        self.start_new()
        self.reload()


class SettingsPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        col = QVBoxLayout(body)
        col.setContentsMargins(14, 12, 14, 12)
        title = QLabel("Settings")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        col.addWidget(title)
        col.addWidget(_hint("Application defaults, working resources and maintenance"))

        # welcome + activity log
        box = QGroupBox("Welcome screen and activity log")
        v = QVBoxLayout(box)
        v.addWidget(_hint("The welcome screen is shown over the Library on launch. Turning launch off doesn't "
                          "remove it for good."))
        self.welcome = QCheckBox("Show welcome screen at launch")
        v.addWidget(self.welcome)
        row = QHBoxLayout()
        self.welcome_now_button = QPushButton("Open welcome screen now")
        row0 = QHBoxLayout()
        row0.addWidget(self.welcome_now_button); row0.addStretch(1)
        v.addLayout(row0)
        self.export_button = QPushButton("Export activity log")
        self.delete_logs_button = QPushButton("Delete past logs")
        row.addWidget(self.export_button)
        row.addWidget(self.delete_logs_button)
        row.addStretch(1)
        v.addLayout(row)
        self.log_message = QLabel("")
        self.log_message.setWordWrap(True)
        v.addWidget(self.log_message)
        v.addWidget(_hint("Export: every color added, mix saved, card created, shade exported, project started and "
                          "color added to a project, as a CSV in the exports folder. Delete past logs: permanently "
                          "removes every entry from before today (today's activity is always kept) -- it cannot be undone."))
        col.addWidget(box)

        # defaults
        box = QGroupBox("Mixer, Palette, Prediction and Shades defaults")
        v = QVBoxLayout(box)
        v.addWidget(_hint("These are always the current values, not a fixed factory default -- the Mixer updates "
                          "the five percentages here automatically as you use it. Change them here any time you "
                          "want to reset where the Mixer starts."))
        grid = QGridLayout()
        self.slot_spins = []
        for i in range(5):
            spin = QDoubleSpinBox()
            spin.setRange(0, core.PERCENT_MAX); spin.setDecimals(2); spin.setSingleStep(0.5)
            grid.addWidget(QLabel(f"Slot {i + 1}"), 0, i)
            grid.addWidget(spin, 1, i)
            self.slot_spins.append(spin)
        v.addWidget(QLabel("Slot percentages"))
        v.addLayout(grid)
        self.max_spin = QSpinBox()
        self.max_spin.setRange(1, 9999)
        self.max_spin.setMaximumWidth(120)
        form = QFormLayout()
        form.addRow("Maximum Palette colors", self.max_spin)
        v.addLayout(form)
        v.addWidget(_hint("The most colors the Palette allows for each brand and medium."))
        v.addWidget(QLabel("Color pool"))
        self.pool_basic = QRadioButton("Only my Palette (the whole library while the Palette is empty)")
        self.pool_library = QRadioButton("The whole library (matching the Medium and Brand chosen on the Library)")
        self.pool_group = QButtonGroup(self)
        self.pool_group.addButton(self.pool_basic)
        self.pool_group.addButton(self.pool_library)
        v.addWidget(self.pool_basic)
        v.addWidget(self.pool_library)
        v.addWidget(_hint("One standing choice for the Mixer's color picker, Shades' color picker and Prediction's "
                          "search pool. Prediction's Edit-mode picker (for substituting one ingredient) always "
                          "searches the whole library."))
        row = QHBoxLayout()
        self.save_button = QPushButton("Save settings")
        self.saved_label = QLabel("")
        row.addWidget(self.save_button)
        row.addWidget(self.saved_label)
        row.addStretch(1)
        v.addLayout(row)
        col.addWidget(box)

        self.family_panel = NameListPanel(
            "Family management",
            "New families are always picked by hand -- the automatic guess only knows the original ten. A family "
            "can only be deleted once nothing in the library still carries it; reassign those colors first, by hand, "
            "on the Library.", "family", core.families, core.add_family, core.delete_family, self)
        self.brand_panel = NameListPanel(
            "Brand management",
            "A brand can only be deleted once nothing in the library still carries it. Names are kept as typed.",
            "brand", core.brands, core.add_brand, core.delete_brand, self)
        self.medium_panel = NameListPanel(
            "Medium management",
            "Acrylic also counts every color that never had a medium written. A medium can only be deleted once "
            "nothing in the library still carries it.", "medium", core.mediums, core.add_medium, core.delete_medium, self)
        self.preset_panel = PresetPanel(self)
        self.screen_panel = ScreenPanel(self)
        for panel in (self.family_panel, self.brand_panel, self.medium_panel, self.preset_panel, self.screen_panel):
            col.addWidget(panel)
        col.addStretch(1)

        self._loading = False
        self.welcome.toggled.connect(self._on_welcome)
        self.welcome_now_button.clicked.connect(self.open_welcome)
        self.save_button.clicked.connect(self.save_defaults)
        self.export_button.clicked.connect(self.export_log)
        self.delete_logs_button.clicked.connect(self.delete_past_logs)
        for w in (*self.slot_spins, self.max_spin):
            w.valueChanged.connect(self._mark_dirty)
        self.pool_group.buttonClicked.connect(lambda *_: self._mark_dirty())

    # ----- database access ----------------------------------------------------------------
    def read(self, fn):
        try:
            with database.connection(self.context.db_path) as conn:
                return fn(conn)
        except sqlite3.Error as exc:
            self.log_message.setText(f"The settings could not be read: {exc}")
            return []

    def write(self, fn):
        """Run fn(conn) in one transaction. SettingsError passes through to the caller."""
        with database.connection(self.context.db_path) as conn:
            return fn(conn)

    # ----- seams for tests -------------------------------------------------------------------
    def _confirm(self, title, text, detail):
        box = QMessageBox(QMessageBox.Icon.Warning, title, text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, self)
        if detail:
            box.setInformativeText(detail)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return box.exec() == QMessageBox.StandardButton.Yes

    # ----- loading ------------------------------------------------------------------------------
    def refresh(self):
        try:
            with database.connection(self.context.db_path) as conn:
                s = core.get_settings(conn)
        except sqlite3.Error as exc:
            self.log_message.setText(f"The settings could not be read: {exc}")
            return
        self._loading = True
        try:
            self.welcome.setChecked(s["welcome_at_launch"])
            for spin, value in zip(self.slot_spins, s["percentages"]):
                spin.setValue(value or 0)
            self.max_spin.setValue(s["max_basic_colors"])
            (self.pool_library if s["prediction_pool"] == "library" else self.pool_basic).setChecked(True)
        finally:
            self._loading = False
        self.saved_label.setText("")
        self.save_button.setEnabled(False)
        for panel in (self.family_panel, self.brand_panel, self.medium_panel, self.preset_panel, self.screen_panel):
            panel.reload()

    # ----- defaults -------------------------------------------------------------------------------
    def _mark_dirty(self):
        if self._loading:
            return
        self.save_button.setEnabled(True)
        self.saved_label.setText("")

    def save_defaults(self):
        pool = "library" if self.pool_library.isChecked() else "basic"
        pcts = [spin.value() for spin in self.slot_spins]
        self.write(lambda conn: core.save_settings(conn, None, pcts, self.max_spin.value(), pool))
        self.save_button.setEnabled(False)
        self.saved_label.setText("Saved")

    def open_welcome(self):
        if self.context.navigator:
            self.context.navigator("welcome")

    def _on_welcome(self, checked):
        if not self._loading:
            self.write(lambda conn: core.set_welcome_at_launch(conn, checked))

    # ----- activity log ------------------------------------------------------------------------------
    def export_log(self):
        folder = self.context.db_path.parent / "exports"
        try:
            path, count = self.write(lambda conn: core.export_activity_log(conn, folder))
        except core.SettingsError as exc:
            self.log_message.setText(str(exc))
            return
        self.log_message.setText(f'Saved {count} entr{"y" if count == 1 else "ies"} as "{path.name}" in {folder}.')

    def delete_past_logs(self):
        if not self._confirm("Delete past logs",
                             "Permanently delete every activity log entry from before today?",
                             "Today's entries are kept. This cannot be undone."):
            return
        n = self.write(core.delete_past_activity)
        self.log_message.setText(f"Deleted {n} entr{'y' if n == 1 else 'ies'}.")
