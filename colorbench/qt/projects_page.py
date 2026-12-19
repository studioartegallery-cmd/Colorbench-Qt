# rev 1.9
"""
colorbench/qt/projects_page.py

The Projects page (Qt migration step 4l). A project is a named set of colors of one brand; one at
a time can be Active (and only it can be changed), and every "save to project" then goes there. The list view creates, activates /
deactivates, renames and deletes projects; a project's own view shows its counts, its colors as cards
(each removable), its notes, and its saved shades, and adds library colors.

rev 1.1 (step 4m): Palette extraction from an image. "Extract Palette from Image" (list and project view)
stages a project's palette on a worker thread; the project view then shows an Extracted Palette panel
whose ticked swatches are added to the library (named with an optional prefix/suffix, each in its own
transaction) or deleted.
"""

import sqlite3

from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from colorbench.core import batch, database, extraction, library, projects, shades
from colorbench.core import settings as core_settings
from colorbench.qt import gamut, panels
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.qt.extraction_ui import CommitWorker, ExtractDialog, ExtractedPanel, ExtractWorker, NamingDialog
from colorbench.qt.mixer_page import set_swatch, swatch
from colorbench.qt.shades_page import ShadeViewDialog

CARD_WIDTH = 230
TIER_COLORS = {"good": "#2e8b57", "fair": "#b8860b", "rough": "#c0392b"}


def date_of(iso):
    return (iso or "").split("T")[0]


VIEW_ONLY = "This project is not active, so it can only be viewed."


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 'es' if word.endswith(('ch', 'sh', 's')) else 's'}"


class ProjectRow(QFrame):
    """One project in the list: name, Active tag, count, date, and its buttons."""

    def __init__(self, page, p):
        super().__init__()
        self.project = p
        panels.mark(self)
        self.page = page
        self.layout_ = QVBoxLayout(self)
        self.show_normal()

    def _clear(self):
        while self.layout_.count():
            item = self.layout_.takeAt(0)
            for w in (item.widget(),):
                if w is not None:
                    w.hide(); w.setParent(None); w.deleteLater()
            if item.layout() is not None:
                self._drop(item.layout())

    def _drop(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide(); item.widget().setParent(None); item.widget().deleteLater()
            elif item.layout() is not None:
                self._drop(item.layout())

    def show_normal(self):
        p = self.project
        self._clear()
        row = QHBoxLayout()
        self.name_button = QPushButton(p["name"])
        self.name_button.setFlat(True)
        f = self.name_button.font(); f.setBold(True); self.name_button.setFont(f)
        self.name_button.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.name_button)
        self.tag = QLabel("Active") if p["is_open"] else None
        if self.tag:
            self.tag.setStyleSheet("color: white; background: #43a967; border-radius: 8px; padding: 1px 8px;")
            row.addWidget(self.tag)
        self.count_label = QLabel(plural(p["color_count"], "color"))
        self.date_label = QLabel(date_of(p["created_at"]))
        self.date_label.setEnabled(False)
        row.addWidget(self.count_label); row.addWidget(self.date_label)
        row.addStretch(1)
        self.view_button = QPushButton("View Colors")
        self.open_button = QPushButton("Deactivate" if p["is_open"] else "Make Active")
        self.rename_button = QPushButton("Rename")
        self.delete_button = QPushButton("Delete")
        for b in (self.view_button, self.open_button, self.rename_button, self.delete_button):
            row.addWidget(b)
        self.layout_.addLayout(row)
        self.name_button.clicked.connect(lambda: self.page.show_detail(p["id"]))
        self.view_button.clicked.connect(lambda: self.page.show_detail(p["id"]))
        self.open_button.clicked.connect(self.page.close_project if p["is_open"] else lambda: self.page.open_project(p["id"]))
        self.rename_button.clicked.connect(self.show_rename)
        self.delete_button.clicked.connect(lambda: self.page.delete_project(p["id"]))

    def show_rename(self):
        self._clear()
        row = QHBoxLayout()
        self.rename_input = QLineEdit(self.project["name"])
        self.rename_input.setMaxLength(80)
        self.rename_save = QPushButton("Save")
        self.rename_cancel = QPushButton("Cancel")
        row.addWidget(self.rename_input, 1); row.addWidget(self.rename_save); row.addWidget(self.rename_cancel)
        self.layout_.addLayout(row)
        self.rename_error = QLabel("")
        self.rename_error.setStyleSheet("color: #c0392b;")
        self.layout_.addWidget(self.rename_error)
        self.rename_save.clicked.connect(self.save_rename)
        self.rename_input.returnPressed.connect(self.save_rename)
        self.rename_cancel.clicked.connect(self.show_normal)
        self.rename_input.setFocus()
        self.rename_input.selectAll()

    def save_rename(self):
        error = self.page.rename_project(self.project["id"], self.rename_input.text())
        if error:
            self.rename_error.setText(error)


class ProjectCard(QFrame):
    """One color of a project: swatch, name, hex, Lab, Munsell, match tier, Remove. Every card has the same
    lines in the same places, so that the cards of a row line up."""

    def __init__(self, page, card):
        super().__init__()
        self.card = card
        panels.mark(self)
        self.setFixedWidth(CARD_WIDTH)
        col = QVBoxLayout(self)
        badge = "Custom mix" if card["custom"] else "Extracted" if card["extracted"] else ""
        self.badge = QLabel(badge)
        self.badge.setStyleSheet("color: #666; font-size: 11px;")
        col.addWidget(self.badge)
        self.swatch = swatch(CARD_WIDTH - 24)
        self.swatch.setFixedHeight(70)
        set_swatch(self.swatch, card["hex"], card.get("wide"))
        col.addWidget(self.swatch)
        self.title = QLabel(f"#{card['number']} — {card['name']}")
        f = self.title.font(); f.setBold(True); self.title.setFont(f)
        self.title.setWordWrap(True)
        self.title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.title.ensurePolished()
        self.title.setMinimumHeight(2 * self.title.fontMetrics().lineSpacing())      # a short name keeps two lines
        lab = card["lab"]
        self.hex_label = QLabel(card["hex"])
        self.lab_label = QLabel(f"L {lab['L']}  a {lab['a']}  b {lab['b']}")
        self.munsell_label = QLabel(card["munsell"] or "no Munsell for this reading")
        for w in (self.title, self.hex_label, self.lab_label, self.munsell_label):
            col.addWidget(w)
        tier = card.get("match_tier")
        if card.get("delta_e") is not None:
            text = (f"{tier['label']} — " if tier else "") + f"ΔE {card['delta_e']}"
            color = TIER_COLORS.get(tier["cls"], "#444") if tier else None
        else:                   # nothing to measure against: say so in the same line, never a made-up figure
            text = "No recipe — ΔE —" if card.get("ingredients") is None else "No target — ΔE —"
            color = TIER_COLORS["fair"]
        self.delta_label = QLabel(text)
        if color:
            self.delta_label.setStyleSheet(f"color: {color};")
        col.addWidget(self.delta_label)
        col.addStretch(1)
        self.remove_button = QPushButton("Remove")
        self.remove_button.setToolTip("Removes from this project only — the color stays in your library. "
                                      "To delete it entirely, use Delete on the Library page.")
        self.remove_button.clicked.connect(lambda: page.remove_color(card["number"]))
        col.addWidget(self.remove_button)


class WeightBox(QDoubleSpinBox):
    """A batch weight. The mouse wheel scrolls the page past it unless the box was clicked into."""

    def __init__(self, grams):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setRange(0.01, 10000)
        self.setDecimals(2)
        self.setSuffix(" g")
        self.setValue(grams)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class BatchBox(QFrame):
    """Under a project color: its batch weight (type over it) and the grams of each paint."""

    def __init__(self, ingredients, total, on_total):
        super().__init__()
        panels.mark(self)
        self.setFixedWidth(CARD_WIDTH)
        grid = QGridLayout(self)
        grid.setColumnStretch(0, 1)
        self.used = [i for i in ingredients or [] if i["percentage"] > 0]
        self.total, self.gram_labels = None, []
        if not self.used:
            none = QLabel("No recipe for this color.")
            none.setWordWrap(True)
            grid.addWidget(none, 0, 0)
            return
        top = QHBoxLayout()
        head = QLabel("Batch")
        f = head.font(); f.setBold(True); head.setFont(f)
        self.total = WeightBox(total)
        top.addWidget(head); top.addWidget(self.total, 1)
        grid.addLayout(top, 0, 0, 1, 3)
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop
        for row, ing in enumerate(self.used, 1):
            name = QLabel(f"#{ing['number']} {ing['name']}")
            name.setWordWrap(True)
            weight = QLabel("")
            f = weight.font(); f.setBold(True); weight.setFont(f)
            grid.addWidget(name, row, 0)
            grid.addWidget(QLabel(f"{ing['percentage']}%"), row, 1, right)
            grid.addWidget(weight, row, 2, right)
            self.gram_labels.append(weight)
        self.total.valueChanged.connect(self._weigh)
        self.total.valueChanged.connect(on_total)
        self._weigh()

    def _weigh(self, *_):
        grams = batch.batch_grams([i["percentage"] for i in self.used], self.total.value())
        for label, value in zip(self.gram_labels, grams):
            label.setText(f"{value:.2f} g" if value else "under 0.01 g")


class NotesDialog(QDialog):
    """A project's notes: a text box, a live word count, Save, Delete and Close."""

    def __init__(self, page, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Notes")
        self.resize(560, 420)
        self.page = page
        self.saved_text = project["notes"] or ""
        layout = QVBoxLayout(self)
        self.text = QPlainTextEdit(self.saved_text)
        layout.addWidget(self.text, 1)
        row = QHBoxLayout()
        self.count = QLabel()
        self.feedback = QLabel("")
        self.feedback.setWordWrap(True)
        row.addWidget(self.count); row.addWidget(self.feedback, 1)
        self.save_button = QPushButton("Save")
        self.delete_button = QPushButton("Delete")
        self.close_button = QPushButton("Close")
        for b in (self.save_button, self.delete_button, self.close_button):
            row.addWidget(b)
        layout.addLayout(row)
        self.text.textChanged.connect(self._changed)
        self.save_button.clicked.connect(self.save)
        self.delete_button.clicked.connect(self.delete)
        self.close_button.clicked.connect(self.accept)
        if not project["is_open"]:                       # only the active project can be changed
            self.text.setReadOnly(True)
            self.save_button.hide()
            self.delete_button.hide()
        self._update_count()

    def _update_count(self):
        self.count.setText(f"{projects.word_count(self.text.toPlainText())} / {projects.NOTES_MAX_WORDS}")

    def _changed(self):
        self._update_count()
        self.feedback.setText("")

    def save(self):
        """Save; False (with the reason shown) if the notes were refused."""
        error = self.page.save_notes(self.text.toPlainText())
        if error:
            self.feedback.setText(error)
            self.feedback.setStyleSheet("color: #c0392b;")
            return False
        self.saved_text = self.text.toPlainText()
        self.feedback.setStyleSheet("")
        self.feedback.setText("Saved.")
        return True

    def delete(self):
        if not self.page._confirm("Delete notes", "Delete all notes for this project? This can't be undone."):
            return
        error = self.page.delete_notes()
        if error:
            self.feedback.setText(error)
            return
        self.text.setPlainText("")
        self.saved_text = ""
        self.feedback.setText("")

    def accept(self):
        """Closing saves what was typed, like the web page; a refusal keeps the dialog open."""
        if self.text.toPlainText() != self.saved_text and not self.save():
            return
        super().accept()

    reject = accept


class ProjectShadesDialog(QDialog):
    """Browse Project Shades: the saved shade sets linked to this project."""

    def __init__(self, entries, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Project shades")
        self.resize(560, 380)
        self.chosen = None
        layout = QVBoxLayout(self)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        self.empty = QLabel("No shades saved to this project yet -- use Save to Project on the Shades page.")
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)
        for e in entries:
            item = QListWidgetItem(f"{e['start_name']} → {e['end_name']}    {e.get('created_at') or ''}")
            item.setData(Qt.ItemDataRole.UserRole, e)
            self.list.addItem(item)
        self.empty.setVisible(not entries)
        self.list.setVisible(bool(entries))
        buttons = QDialogButtonBox()
        self.open_button = buttons.addButton("Open", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Close", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.choose_current)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.list.itemDoubleClicked.connect(lambda _i: self.choose_current())
        if entries:
            self.list.setCurrentRow(0)
        self.open_button.setEnabled(bool(entries))

    def choose_current(self):
        item = self.list.currentItem()
        if item is not None:
            self.chosen = item.data(Qt.ItemDataRole.UserRole)
            self.accept()


class ProjectsPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.medium, self.brand = "Acrylic", ""
        self.basic_only = False
        self.families = []
        self.detail = None              # the open project view's data, or None on the list
        self.rows = []
        self.cards = []
        self.batch_boxes = []           # one under each card, once Prepare Batch was pressed for the project
        self._batch_for = set()         # ids of those projects, for this run
        self._batch_grams = {}          # (project id, color number) -> the weight typed, for this run
        self.worker = None              # a running ExtractWorker / CommitWorker
        self._pending_replace = None    # (project, image, k, question) to ask once the worker thread has finished

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        head = QHBoxLayout()
        title = QLabel("Projects")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        head.addWidget(title)
        self.banner = QLabel("")
        head.addWidget(self.banner, 1)
        outer.addLayout(head)
        self.working = QLabel("")
        self.working.setEnabled(False)
        outer.addWidget(self.working)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        outer.addWidget(self.message)
        self.busy_row = QWidget()
        br = QHBoxLayout(self.busy_row)
        br.setContentsMargins(0, 0, 0, 0)
        self.busy_label = QLabel("")
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setTextVisible(False)
        br.addWidget(self.busy_label); br.addWidget(self.busy_bar, 1)
        self.busy_row.hide()
        outer.addWidget(self.busy_row)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        # ----- the list ------------------------------------------------------------------------
        lst = QWidget()
        ll = QVBoxLayout(lst)
        ll.setContentsMargins(0, 0, 0, 0)
        create = QHBoxLayout()
        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText("New project name…")
        self.new_name.setMaxLength(80)
        self.create_button = QPushButton("Create")
        self.create_button.setEnabled(False)
        self.extract_list_button = QPushButton("Extract Palette from Image…")
        create.addWidget(self.new_name, 1); create.addWidget(self.create_button); create.addWidget(self.extract_list_button)
        ll.addLayout(create)
        self.create_error = QLabel("")
        self.create_error.setStyleSheet("color: #c0392b;")
        ll.addWidget(self.create_error)
        self.empty_note = QLabel("No projects yet — name one above and press Create.")
        self.empty_note.setEnabled(False)
        ll.addWidget(self.empty_note)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        self.rows_layout = QVBoxLayout(holder)
        self.rows_layout.addStretch(1)
        scroll.setWidget(holder)
        ll.addWidget(scroll, 1)
        self.stack.addWidget(lst)

        # ----- one project ---------------------------------------------------------------------
        det = QWidget()
        dl = QHBoxLayout(det)
        dl.setContentsMargins(0, 0, 0, 0)
        main = QVBoxLayout()
        top = QHBoxLayout()
        self.back_button = QPushButton("← All Projects")
        top.addWidget(self.back_button)
        self.detail_name = QLabel("")
        f = self.detail_name.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 4); self.detail_name.setFont(f)
        self.active_badge = QLabel("Active Project")
        self.active_badge.setStyleSheet("color: white; background: #43a967; border-radius: 8px; padding: 1px 8px;")
        top.addWidget(self.detail_name); top.addWidget(self.active_badge); top.addStretch(1)
        main.addLayout(top)
        self.detail_brand = QLabel("")
        self.detail_brand.setEnabled(False)
        main.addWidget(self.detail_brand)
        self.view_only = QLabel("View only. To change this project, go back to All Projects and press Make Active.")
        self.view_only.setWordWrap(True)
        self.view_only.setStyleSheet("color: #a35c00; font-weight: bold;")
        main.addWidget(self.view_only)
        self.stats_labels = {}
        stats = QHBoxLayout()
        for key, text in (("colors", "Project Colors"), ("extracted", "Colors Extracted"),
                          ("pending", "Pending Extractions"), ("shades", "Shades Added")):
            box = panels.mark(QFrame())
            bl = QVBoxLayout(box)
            cap = QLabel(text); cap.setEnabled(False)
            val = QLabel("0"); vf = val.font(); vf.setBold(True); vf.setPointSizeF(vf.pointSizeF() + 3); val.setFont(vf)
            bl.addWidget(cap); bl.addWidget(val)
            self.stats_labels[key] = val
            stats.addWidget(box)
        main.addLayout(stats)
        actions = QHBoxLayout()
        self.browse_button = QPushButton("Browse Project Shades")
        self.load_shades_button = QPushButton("Load Project Shades")
        self.notes_button = QPushButton("View Notes")
        self.add_button = QPushButton("+ Add Color")
        self.extract_button = QPushButton("Extract Palette from Image…")
        for b in (self.browse_button, self.load_shades_button, self.notes_button, self.add_button, self.extract_button):
            actions.addWidget(b)
        actions.addStretch(1)
        main.addLayout(actions)
        self.extracted = ExtractedPanel()
        self.extracted.hide()
        main.addWidget(self.extracted)
        self.color_count = QLabel("")
        cf = self.color_count.font(); cf.setBold(True); self.color_count.setFont(cf)
        main.addWidget(self.color_count)
        self.cards_empty = QLabel("No colors in this project yet — use + Add Color.")
        self.cards_empty.setEnabled(False)
        main.addWidget(self.cards_empty)
        cscroll = QScrollArea(); cscroll.setWidgetResizable(True); cscroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_holder = QWidget()
        self.cards_grid = QGridLayout(self.cards_holder)
        self.cards_grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        cscroll.setWidget(self.cards_holder)
        self.cards_scroll = cscroll
        cscroll.viewport().installEventFilter(self)      # re-flow the cards when the area is resized
        main.addWidget(cscroll, 1)
        dl.addLayout(main, 1)

        side = QVBoxLayout()
        box = panels.mark(QFrame()); box.setFixedWidth(250)
        bl = QVBoxLayout(box)
        self.inspector = {}
        self.inspector["name"] = QLabel("Project")
        nf = self.inspector["name"].font(); nf.setBold(True); self.inspector["name"].setFont(nf)
        bl.addWidget(self.inspector["name"])
        for key, text in (("status", "Status"), ("context", "Brand / Medium"), ("created", "Created"),
                          ("colors", "Library membership"), ("pending", "Extraction queue")):
            cap = QLabel(text); cap.setEnabled(False)
            val = QLabel("—"); val.setWordWrap(True)
            bl.addWidget(cap); bl.addWidget(val)
            self.inspector[key] = val
        cap = QLabel("Project Notes"); cap.setEnabled(False)
        self.inspector["notes"] = QLabel("No notes yet.")
        self.inspector["notes"].setWordWrap(True)
        self.batch_button = QPushButton("Prepare Batch")
        self.open_notes_button = QPushButton("Open Notes")
        bl.addWidget(cap); bl.addWidget(self.inspector["notes"])
        bl.addWidget(self.batch_button); bl.addWidget(self.open_notes_button)
        bl.addStretch(1)
        side.addWidget(box)
        side.addStretch(1)
        dl.addLayout(side)
        self.stack.addWidget(det)

        self.new_name.textChanged.connect(lambda t: self.create_button.setEnabled(t.strip() != ""))
        self.new_name.returnPressed.connect(self.create_project)
        self.create_button.clicked.connect(self.create_project)
        self.back_button.clicked.connect(self.back)
        self.add_button.clicked.connect(self.add_color)
        self.notes_button.clicked.connect(self.view_notes)
        self.open_notes_button.clicked.connect(self.view_notes)
        self.batch_button.clicked.connect(self.prepare_batch)
        self.browse_button.clicked.connect(self.browse_shades)
        self.load_shades_button.clicked.connect(self.load_shades)
        self.extract_list_button.clicked.connect(lambda: self.extract_palette())
        self.extract_button.clicked.connect(lambda: self.extract_palette())
        self.extracted.select_all_button.clicked.connect(self.extracted.select_all)
        self.extracted.add_button.clicked.connect(self.add_selected)
        self.extracted.delete_button.clicked.connect(self.delete_selected)
        self.extracted.ignore_custom.setChecked(context.state.ignore_custom_colors)
        self.extracted.ignore_custom.toggled.connect(self._on_ignore_toggled)
        context.state.ignore_custom_colors_changed.connect(self._on_state_ignore_changed)

    # ----- loading ----------------------------------------------------------------------------------------
    def refresh(self):
        try:
            with database.connection(self.context.db_path) as conn:
                index = library.LibraryIndex.build(library.load_colors(conn))
                self.medium, self.brand = library.working_context(conn, index)
                self.basic_only = core_settings.get_settings(conn)["prediction_pool"] == "basic"
                self.families = [f["name"] for f in core_settings.families(conn)]
        except sqlite3.Error as exc:
            self.message.setText(f"Could not read the database: {exc}")
            return
        self.working.setText(f"Working in: {self.brand} · {self.medium}")
        if self.detail is not None and self.detail["project"]["brand"] != self.brand:
            self.back()                                  # a project of the brand just left
        elif self.detail is not None:
            if not self.show_detail(self.detail["project"]["id"]):
                self.back()
        else:
            self.load_list()

    def open_item(self, project_id):
        """Navigation hand-off: show this project."""
        self.show_detail(project_id)

    def _call(self, action, *args):
        """Run a write in its own transaction: (result, None) or (None, message)."""
        try:
            with database.connection(self.context.db_path) as conn:
                return action(conn, *args), None
        except projects.ProjectError as exc:
            return None, str(exc)
        except sqlite3.Error as exc:
            return None, f"Something went wrong: {exc}"

    # ----- the list ------------------------------------------------------------------------------------------
    def load_list(self):
        try:
            with database.connection(self.context.db_path) as conn:
                data = projects.list_projects(conn)
        except sqlite3.Error as exc:
            self.message.setText(f"Could not load projects: {exc}")
            return
        opened = next((p for p in data["projects"] if p["is_open"]), None)
        self.banner.setText(f"Active project: {opened['name']}" if opened else "No active project — press Make Active on one below.")
        for row in self.rows:
            row.hide(); row.setParent(None); row.deleteLater()
        self.rows = []
        for p in data["projects"]:
            row = ProjectRow(self, p)
            self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
            self.rows.append(row)
        self.empty_note.setVisible(not data["projects"])

    def create_project(self):
        name = self.new_name.text().strip()
        if not name:
            return
        self.create_error.setText("")
        _res, error = self._call(lambda c: projects.create(c, name, self.brand))
        self.new_name.setFocus()             # ready for the next name (a click on Create moves the cursor away)
        if error:
            self.create_error.setText(error)
            return
        self.new_name.clear()
        self.load_list()

    def open_project(self, project_id):
        _res, error = self._call(projects.open_project, project_id)
        self.message.setText(error or "")
        self._reload()

    def close_project(self):
        _res, error = self._call(projects.close_project)
        self.message.setText(error or "")
        self._reload()

    def rename_project(self, project_id, name):
        """Returns an error message, or None after renaming."""
        if not name.strip():
            return "A project needs a name."
        _res, error = self._call(projects.rename, project_id, name)
        if error:
            return error
        self.load_list()
        return None

    def delete_project(self, project_id):
        project = next((r.project for r in self.rows if r.project["id"] == project_id), None) or \
                  (self.detail and self.detail["project"])
        name = project["name"] if project else "this project"
        if not self._confirm("Delete project", f'Delete "{name}"? This won\'t delete its colors -- they\'ll stay in the '
                                              f"{self.brand} library, and in any other project they belong to."):
            return
        res, error = self._call(projects.delete, project_id)
        if error:
            self.message.setText(error)
            return
        projects.remove_source_image(res["source_image"], self.context.db_path.parent / "photos")
        self.message.setText("")
        if self.detail and self.detail["project"]["id"] == project_id:
            self.back()
        else:
            self.load_list()

    # ----- one project -----------------------------------------------------------------------------------------------
    def show_detail(self, project_id):
        """Open a project's view. False if it no longer exists."""
        try:
            with database.connection(self.context.db_path) as conn:
                project = projects.get(conn, project_id)
                if project is None:
                    self.message.setText(projects.GONE)
                    return False
                cards = projects.member_cards(conn, project_id, gamut.wide_function())
                stats = projects.stats(conn, project_id)
                swatches = [extraction.swatch_to_json(r) for r in projects.extraction_rows(conn, project_id)
                            if not r["added_to_library"]]
        except sqlite3.Error as exc:
            self.message.setText(f"Could not load this project: {exc}")
            return False
        self.message.setText("")
        self.detail = {"project": project, "cards": cards, "stats": stats, "swatches": swatches}
        p = project
        self.detail_name.setText(p["name"])
        self.active_badge.setVisible(p["is_open"])
        self.detail_brand.setText(f"{p['brand']} · {self.medium} · created {date_of(p['created_at'])}")
        for key, label in self.stats_labels.items():
            label.setText(str(stats[key]))
        self.color_count.setText(plural(stats["colors"], "Color"))
        self._show_cards(cards)
        source = project["extraction_source_image"]
        self.extracted.set_swatches(swatches, self._photos_dir() / source if source else None)
        self.extracted.setVisible(bool(swatches))
        self.inspector["name"].setText(p["name"])
        self.inspector["status"].setText("Active" if p["is_open"] else "Not active")
        self.inspector["context"].setText(f"{p['brand']} · {self.medium}")
        self.inspector["created"].setText(date_of(p["created_at"]) or "—")
        self.inspector["colors"].setText(plural(stats["colors"], "color"))
        self.inspector["pending"].setText(f"{stats['pending']} pending color{'' if stats['pending'] == 1 else 's'}")
        self._show_notes_preview(p["notes"])
        self._apply_editable()
        self.stack.setCurrentIndex(1)
        return True

    def editable(self):
        """Only the active project can be changed; any other is for looking at."""
        return bool(self.detail and self.detail["project"]["is_open"])

    def _apply_editable(self):
        editable = self.editable()
        self.view_only.setVisible(not editable)
        self.add_button.setEnabled(editable)
        self.extract_button.setEnabled(editable and self.worker is None)
        self.extracted.set_editable(editable)
        for card in self.cards:
            card.remove_button.setVisible(editable)

    def _show_cards(self, cards):
        for c in self.cards + self.batch_boxes:
            c.hide(); c.setParent(None); c.deleteLater()
        self.cards = [ProjectCard(self, c) for c in cards]
        pid = self.detail["project"]["id"]
        self.batch_boxes = [self._batch_box(pid, c) for c in cards] if pid in self._batch_for else []
        self.batch_button.setEnabled(bool(cards))
        self.cards_empty.setVisible(not cards)
        self._flow_cards()

    def _flow_cards(self):
        while self.cards_grid.count():
            self.cards_grid.takeAt(0)
        columns = max(1, (self.cards_scroll.viewport().width() - 16) // (CARD_WIDTH + 12))
        for i, card in enumerate(self.cards):
            self.cards_grid.addWidget(card, 2 * (i // columns), i % columns)
            card.show()
        for i, box in enumerate(self.batch_boxes):
            self.cards_grid.addWidget(box, 2 * (i // columns) + 1, i % columns, Qt.AlignmentFlag.AlignTop)
            box.show()
        # any height to spare goes under the last row, so no card is stretched
        below = 2 * ((len(self.cards) + columns - 1) // columns)
        for row in range(self.cards_grid.rowCount()):
            self.cards_grid.setRowStretch(row, 0)
        self.cards_grid.setRowStretch(below, 1)

    def eventFilter(self, obj, event):
        if obj is self.cards_scroll.viewport() and event.type() == QEvent.Type.Resize and self.cards:
            self._flow_cards()
        return super().eventFilter(obj, event)

    def _batch_box(self, project_id, card):
        key = (project_id, card["number"])
        return BatchBox(card["ingredients"], self._batch_grams.get(key, batch.DEFAULT_GRAMS),
                        lambda grams: self._batch_grams.__setitem__(key, grams))

    def prepare_batch(self):
        """Show (or renew, from the recipes as they are now) the batch box under every color."""
        if not self.detail:
            return
        self._batch_for.add(self.detail["project"]["id"])
        self._reload()

    def _show_notes_preview(self, notes):
        self.inspector["notes"].setText((notes or "").strip() or "No notes yet.")

    def _reload(self):
        """Redraw whichever view is showing, keeping the message just set."""
        message = self.message.text()
        if self.detail is not None:
            self.show_detail(self.detail["project"]["id"])
        else:
            self.load_list()
        self.message.setText(message)

    def back(self):
        self.detail = None
        self.stack.setCurrentIndex(0)
        self.load_list()

    def remove_color(self, number):
        if not self.editable():
            return
        _res, error = self._call(projects.remove_color, self.detail["project"]["id"], number)
        self.message.setText(error or "")
        self._reload()

    def add_color(self):
        if not self.editable():
            return
        pid = self.detail["project"]["id"]

        def search(text, family=""):
            try:
                with database.connection(self.context.db_path) as conn:
                    return projects.addable_colors(conn, pid, self.basic_only, self.context.state.ignore_custom_colors,
                                                   family, text)
            except sqlite3.Error:
                return []
        dialog = ColorPickerDialog(search, title="Add a color", confirm_text="Add to project", parent=self,
                                   families=self.families, badges=True)
        if self._run_dialog(dialog) and dialog.chosen:
            self.add_color_number(dialog.chosen)

    def add_color_number(self, number):
        if not self.editable():
            return
        _res, error = self._call(projects.add_color, self.detail["project"]["id"], number)
        self.message.setText(error or "")
        self._reload()

    # ----- notes -----------------------------------------------------------------------------------------------------
    def view_notes(self):
        if self.detail:
            self._run_dialog(NotesDialog(self, self.detail["project"], self))

    def save_notes(self, text):
        """Returns an error message, or None after saving."""
        if not self.editable():
            return VIEW_ONLY
        _res, error = self._call(projects.save_notes, self.detail["project"]["id"], text)
        if not error:
            self.detail["project"]["notes"] = text
            self._show_notes_preview(text)
        return error

    def delete_notes(self):
        if not self.editable():
            return VIEW_ONLY
        _res, error = self._call(projects.delete_notes, self.detail["project"]["id"])
        if not error:
            self.detail["project"]["notes"] = ""
            self._show_notes_preview("")
        return error

    # ----- saved shades -----------------------------------------------------------------------------------------------------
    def _shade_entries(self):
        try:
            with database.connection(self.context.db_path) as conn:
                return shades.list_saved(conn, self.detail["project"]["id"])
        except sqlite3.Error as exc:
            self.message.setText(f"Could not load project shades: {exc}")
            return None

    def browse_shades(self):
        if not self.detail:
            return
        entries = self._shade_entries()
        if entries is None:
            return
        dialog = ProjectShadesDialog(entries, self)
        if self._run_dialog(dialog) and dialog.chosen:
            self.open_shade(dialog.chosen)

    def load_shades(self):
        if not self.detail:
            return
        entries = self._shade_entries()
        if entries is None:
            return
        if not entries:
            self.message.setText("No shades are saved to this project yet.")
            return
        self.message.setText("")
        self.open_shade(entries[0])

    def open_shade(self, entry):
        self._run_dialog(ShadeViewDialog(self, entry, self, project_id=self.detail["project"]["id"]))
        self._reload()

    # ----- palette extraction ------------------------------------------------------------------------------------
    def _photos_dir(self):
        return Path(self.context.db_path).parent / "photos"

    def _busy(self, text, determinate=False):
        """Show (or, with no text, hide) the progress row and lock the buttons that start work."""
        self.busy_label.setText(text)
        self.busy_bar.setRange(0, 1 if determinate else 0)
        self.busy_row.setVisible(bool(text))
        for b in (self.extract_button, self.extract_list_button, self.extracted.add_button,
                  self.extracted.delete_button, self.extracted.select_all_button):
            b.setEnabled(not text)
        if not text:
            self.extracted.update_buttons()
            if self.detail is not None:
                self._apply_editable()

    def _on_ignore_toggled(self, checked):
        self.context.state.ignore_custom_colors = checked

    def _on_state_ignore_changed(self, value):
        if self.extracted.ignore_custom.isChecked() != value:
            self.extracted.ignore_custom.setChecked(value)

    def _extraction_target(self):
        """The project to extract into: the active one. None if there is none, or the one being viewed is
        not it (a message says why)."""
        if self.detail is not None:
            if not self.editable():
                return None
            return self.detail["project"]["id"], self.detail["project"]["name"]
        try:
            with database.connection(self.context.db_path) as conn:
                listed = projects.list_projects(conn)["projects"]
        except sqlite3.Error as exc:
            self.message.setText(f"Could not load projects: {exc}")
            return None
        if not listed:
            self.message.setText("Create a project first, then extract a palette into it.")
            return None
        opened = next((p for p in listed if p["is_open"]), None)
        if opened is None:
            self.message.setText("Press Make Active on the project to extract into first.")
            return None
        return opened["id"], opened["name"]

    def extract_palette(self):
        """Ask for an image and a color count, then stage the palette in the target project."""
        if self.worker is not None:
            return
        target = self._extraction_target()
        if target is None:
            return
        project_id, name = target
        dialog = ExtractDialog(name, self)
        if not self._run_dialog(dialog) or not dialog.image_path:
            return
        self._start_extraction(project_id, dialog.image_path, dialog.k(), False)

    def _start_extraction(self, project_id, image_path, k, confirm_replace):
        self._photos_dir().mkdir(parents=True, exist_ok=True)
        self.message.setText("")
        self._busy("Scanning the image for colors…")
        worker = ExtractWorker(self.context.db_path, self._photos_dir(), project_id, image_path, k, confirm_replace,
                               self.context.state.ignore_custom_colors, self.basic_only)
        self.worker = worker
        worker.succeeded.connect(lambda result: self._extraction_done(result))
        worker.needs_confirmation.connect(
            lambda unreviewed, kept: self._extraction_needs_confirmation(project_id, image_path, k, unreviewed, kept))
        worker.failed.connect(self._work_failed)
        worker.finished.connect(self._worker_finished)
        worker.start()

    def _extraction_done(self, result):
        n = len(result["swatches"])
        if self.detail is not None and self.detail["project"]["id"] == result["project_id"]:
            self._reload()
        else:
            self.show_detail(result["project_id"])
        self.message.setText(f"Found {plural(n, 'color')} in the image. Check the swatches you want, "
                             f"then add them to the library.")

    def _extraction_needs_confirmation(self, project_id, image_path, k, unreviewed, kept):
        text = (f"This project already has an unreviewed extraction ({plural(unreviewed, 'swatch')}). Replace it?"
                + (f" Your {plural(kept, 'previously added color')} will be kept." if kept else ""))
        self._pending_replace = (project_id, image_path, k, text)

    def _work_failed(self, message):
        self.message.setText(message)

    def _worker_finished(self):
        worker, self.worker = self.worker, None
        self._busy("")
        if worker is not None:
            worker.deleteLater()
        pending = self._pending_replace
        if pending is not None:
            self._pending_replace = None
            project_id, image_path, k, text = pending
            if self._confirm("Replace extraction?", text):
                self._start_extraction(project_id, image_path, k, True)

    def wait_for_work(self, timeout_ms=60000):
        """Block until a running extraction / commit has finished and its result was handled (tests, shutdown)."""
        from PySide6.QtCore import QCoreApplication
        for _ in range(3):
            worker = self.worker
            if worker is None:
                break
            worker.wait(timeout_ms)
            QCoreApplication.processEvents()

    def shutdown(self):
        """Wait for a running extraction (called when the window closes)."""
        if self.worker is not None:
            self.worker.wait(120000)

    def delete_selected(self):
        ids = self.extracted.selected_ids()
        if not ids or self.worker is not None or not self.editable():
            return
        n, error = self._call(extraction.delete_swatches, ids)
        if error:
            self.message.setText(error)
            return
        self._reload()
        self.message.setText(f"{plural(n, 'swatch')} removed.")

    def add_selected(self):
        ids = self.extracted.selected_ids()
        if not ids or self.worker is not None or not self.editable():
            return
        chosen = [c.swatch_data for c in self.extracted.cards if c.swatch_data["id"] in ids]
        dialog = NamingDialog(chosen[0]["suggested_name"], self)
        if not self._run_dialog(dialog):
            return
        self.message.setText("")
        self._busy("Adding to the library…", determinate=True)
        worker = CommitWorker(self.context.db_path, ids, self.context.state.ignore_custom_colors, self.basic_only,
                              dialog.prefix(), dialog.suffix())
        self.worker = worker
        worker.progressed.connect(lambda done, total: (self.busy_bar.setRange(0, total), self.busy_bar.setValue(done)))
        worker.succeeded.connect(self._commit_done)
        worker.failed.connect(self._work_failed)
        worker.finished.connect(self._worker_finished)
        worker.start()

    def _commit_done(self, result):
        failed = sum(1 for r in result["results"] if not r["ok"])
        text = (f"{result['created_new']} new, {result['linked_existing']} already in your library, "
                f"{result['cards_created']} recipe cards predicted.")
        if result["basic_set_skipped"]:
            text += f" ({result['basic_set_skipped']} couldn't be added to Basic Set (cap reached).)"
        if failed:
            text += f" {failed} could not be added."
        self._reload()
        self.message.setText(text)

    # ----- seams ---------------------------------------------------------------------------------------------------------------
    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _confirm(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes
