# rev 1.12
"""
colorbench/qt/prediction_page.py

The Prediction page: type a target color and Suggest searches the working
Medium and Brand (the Palette or the whole library, as set in Settings) for the
recipe that lands closest. The search runs on a background thread with a
progress bar and Cancel. Edit recipe lets you keep or rule out colors, swap one
by picking another, remove one, or add one, or try the recipe in the Mixer, then Suggest again completes the rest. Accept
saves the closest match as a Custom color with its recipe.

rev 1.1 (step 4n): Inspect hands over a photographed color and the photo (receive()); Accept then saves the
color as measured from the photo, kept with it, with the recipe found for it.
"""

import sqlite3

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from colorbench.qt.batch_dialog import BatchDialog
from colorbench.qt import panels
from colorbench.core import palette as core_palette
from colorbench.core import compare as core_compare
from colorbench.core import database, inspect_photo, library, mixing, prediction, projects as core_projects, settings as core_settings
from colorbench.qt.color_picker import ColorPickerDialog
from colorbench.qt.mixer_page import set_swatch, swatch
import color_guess
from solver import MAX_INGREDIENTS, SearchCancelled, delta_e_to_lab

TIER_COLORS = {"good": "#3c9a5f", "fair": "#d9a21b", "rough": "#c0392b"}


class SearchWorker(QThread):
    """Runs prediction.suggest on its own thread and database connection."""
    progressed = Signal(int, int)
    succeeded = Signal(dict)
    failed = Signal(str)
    cancelled_signal = Signal()

    def __init__(self, db_path, params):
        super().__init__()
        self.db_path, self.params = db_path, params
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            with database.connection(self.db_path) as conn:
                result = prediction.suggest(
                    conn, **self.params, progress=lambda d, t: self.progressed.emit(d, t),
                    cancelled=lambda: self._cancel)
            self.succeeded.emit(result)
        except SearchCancelled:
            self.cancelled_signal.emit()
        except prediction.PredictionError as exc:
            self.failed.emit(str(exc))
        except sqlite3.Error as exc:
            self.failed.emit(f"Could not read the database: {exc}")
        except Exception as exc:                      # never leave the page waiting on a dead thread
            self.failed.emit(f"The search failed: {exc}")


class CompareDialog(QDialog):
    """Target vs closest match: Lab, Munsell and the CIEDE2000 difference."""

    def __init__(self, target, achieved, parent=None, target_lab=None):
        super().__init__(parent)
        self.setWindowTitle("Compare target and closest match")
        report = core_compare.compare_colors(target, achieved)
        if target_lab:          # the target is beyond what its hex can hold: report the real one
            report["color1"] = {**dict(zip("Lab", (round(v, 2) for v in target_lab))),
                                "munsell": color_guess.lab_to_munsell(*target_lab)}
            report["delta_e"] = round(delta_e_to_lab(target_lab, achieved), 2)
        self.report = report
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        for title, hex_value, info in (("Target", target, report["color1"]), ("Closest match", achieved, report["color2"])):
            col = QVBoxLayout()
            col.addWidget(QLabel(title))
            sw = swatch(90); set_swatch(sw, hex_value)
            col.addWidget(sw)
            col.addWidget(QLabel(f"{hex_value}\n{info['munsell'] or 'No Munsell for this reading'}"))
            row.addLayout(col)
        layout.addLayout(row)
        self.de_label = QLabel(f"ΔE 2000:  {report['delta_e']:.2f}   (D65 | 10°)")
        f = self.de_label.font(); f.setBold(True); self.de_label.setFont(f)
        layout.addWidget(self.de_label)
        grid = QGridLayout()
        c1, c2 = report["color1"], report["color2"]
        for col, head in enumerate(("", "Target", "Match", "Δ")):
            grid.addWidget(QLabel(head), 0, col)
        for r, key in enumerate(("L", "a", "b"), start=1):
            grid.addWidget(QLabel(key), r, 0)
            grid.addWidget(QLabel(f"{c1[key]}"), r, 1)
            grid.addWidget(QLabel(f"{c2[key]}"), r, 2)
            grid.addWidget(QLabel(f"{abs(c1[key] - c2[key]):.2f}"), r, 3)
        layout.addLayout(grid)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class AcceptDialog(QDialog):
    """Name and family for the color about to be saved."""

    def __init__(self, hex_value, name, family, families, brand, medium, project_name, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add to library")
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        sw = swatch(60); set_swatch(sw, hex_value)
        top.addWidget(sw)
        top.addWidget(QLabel(f"{hex_value}\nBrand: {brand}   Medium: {medium}"), 1)
        layout.addLayout(top)
        form = QFormLayout()
        self.name = QLineEdit(name)
        self.family = QComboBox()
        for fam in families:
            self.family.addItem(fam.capitalize(), fam)
        self.family.setCurrentIndex(max(0, self.family.findData(family)))
        form.addRow("Name", self.name)
        form.addRow("Family", self.family)
        layout.addLayout(form)
        self.to_project = QCheckBox(f"Also save to {project_name}") if project_name else None
        if self.to_project:
            layout.addWidget(self.to_project)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #c0392b;")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        self.ok_button = buttons.addButton("Add to library", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return {"name": self.name.text().strip(), "family": self.family.currentData() or "",
                "to_project": bool(self.to_project and self.to_project.isChecked())}


class RecipeRow(QWidget):
    def __init__(self, page, ing, editing, locked, blocked):
        super().__init__()
        self.number = ing["number"]
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        self.keep = QCheckBox("keep")
        self.exclude = QCheckBox("don't use")
        self.remove_button = QPushButton("Remove")
        self.remove_button.setToolTip("Take this color out of the recipe, to make room for another")
        self.swatch_button = QPushButton()
        self.swatch_button.setFixedSize(34, 34)
        self.swatch_button.setFlat(True)
        self.swatch_button.setStyleSheet(f"background: {ing['hex']}; border: 1px solid #888;")
        self.swatch_button.setEnabled(editing)
        self.swatch_button.setToolTip("Click to swap for another color" if editing else "")
        brand = f" ({ing['brand']})" if ing.get("brand") else ""
        badge = "  [Custom]" if ing.get("custom") else "  [Extracted]" if ing.get("extracted") else ""
        self.label = QLabel(f"#{ing['number']} — {ing['name']}{brand}{badge}")
        self.pct = QLabel(f"{ing['percentage']:g}%")
        pf = self.pct.font(); pf.setBold(True); self.pct.setFont(pf)
        self.pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.pct.setMinimumWidth(self.pct.fontMetrics().horizontalAdvance("100%") + 6)
        if editing:
            if page.context.state.ignore_custom_colors and (ing.get("custom") or ing.get("extracted")):
                self.keep.setEnabled(False)
                self.keep.setToolTip("Ignore Custom Colors is ticked, so this color cannot be kept.")
            self.keep.setChecked(self.number in locked)
            self.exclude.setChecked(self.number in blocked)
            row.addWidget(self.keep)
            row.addWidget(self.exclude)
            row.addWidget(self.remove_button)
        row.addWidget(self.swatch_button)
        row.addWidget(self.pct)               # beside its color, not out at the far edge of a wide window
        row.addWidget(self.label, 1)
        if editing:
            self.keep.toggled.connect(lambda on: page.set_keep(self.number, on))
            self.exclude.toggled.connect(lambda on: page.set_exclude(self.number, on))
            self.swatch_button.clicked.connect(lambda: page.swap(self.number))
            self.remove_button.clicked.connect(lambda: page.remove(self.number))


class PredictionPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.medium, self.brand = "Acrylic", ""
        self.basic_only = True
        self.families, self.project = [], None
        self.ingredients, self.locked, self.blocked = [], set(), set()
        self.result = None               # last successful search
        self.result_ignore_custom = True   # the Ignore Custom setting that search ran with
        self.editing = False
        self.removed_since_search = False    # the match on screen is then no longer this recipe's
        self.worker = None
        self.rows = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        title = QLabel("Prediction")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        outer.addWidget(title)
        outer.addWidget(self._dim("Find the recipe that lands closest to a color you type."))
        self.context_label = QLabel()
        outer.addWidget(self.context_label)
        flags = QHBoxLayout()
        self.ignore_custom = QCheckBox("Ignore Custom Colors")
        self.ignore_custom.setChecked(context.state.ignore_custom_colors)
        self.project_label = QLabel()
        flags.addWidget(self.ignore_custom)
        flags.addStretch(1)
        flags.addWidget(self.project_label)
        outer.addLayout(flags)
        self.photo = None                   # (path, original name) handed over by Inspect
        self.photo_label = QLabel("")
        self.photo_label.setWordWrap(True)
        self.photo_label.hide()
        outer.addWidget(self.photo_label)
        self.source_label = QLabel("")        # which reference color the target is, when another page sent one
        self.source_label.setWordWrap(True)
        self.source_label.hide()
        self.target_lab = None                # set when that color is beyond what a hex can hold
        outer.addWidget(self.source_label)

        target_row = QHBoxLayout()
        self.hex_input = QLineEdit()
        self.hex_input.setPlaceholderText("#A3512F")
        self.hex_input.setMaximumWidth(150)
        self.hex_swatch = swatch(34)
        self.suggest_button = QPushButton("Suggest")
        target_row.addWidget(QLabel("Target color"))
        target_row.addWidget(self.hex_input)
        target_row.addWidget(self.hex_swatch)
        target_row.addWidget(self.suggest_button)
        target_row.addStretch(1)
        outer.addWidget(panels.boxed(target_row))

        prog = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.cancel_button = QPushButton("Cancel")
        prog.addWidget(QLabel("Calculating…"))
        prog.addWidget(self.progress, 1)
        prog.addWidget(self.cancel_button)
        self.progress_row = QWidget()
        self.progress_row.setLayout(prog)
        self.progress_row.hide()
        outer.addWidget(self.progress_row)
        self.error = QLabel("")
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #c0392b;")
        outer.addWidget(self.error)

        self.result_box = QGroupBox("Closest match")
        rl = QVBoxLayout(self.result_box)
        sw_row = QHBoxLayout()
        self.target_swatch, self.achieved_swatch = swatch(64), swatch(64)
        self.target_label, self.achieved_label = QLabel(""), QLabel("")
        for cap, sw, lab in (("Target", self.target_swatch, self.target_label), ("Closest match", self.achieved_swatch, self.achieved_label)):
            col = QVBoxLayout(); col.addWidget(QLabel(cap)); col.addWidget(sw); col.addWidget(lab); sw_row.addLayout(col)
        self.badge = QLabel("")
        bf = self.badge.font(); bf.setBold(True); self.badge.setFont(bf)
        sw_row.addWidget(self.badge, 1, Qt.AlignmentFlag.AlignVCenter)
        rl.addLayout(sw_row)
        rl.addWidget(self._dim("Some targets can't be reached exactly with only a few paints. This is the closest the "
                               "search finds in the configured pool."))
        rl.addWidget(QLabel("Recipe"))
        self.edit_hint = self._dim("Check keep to lock a color in, or don't use to rule it out, click a swatch to swap it "
                                   "for another, or Remove it, then press Suggest again to complete the rest. Your choices "
                                   "stay until Reset or a new target color.")
        self.edit_hint.hide()
        rl.addWidget(self.edit_hint)
        self.recipe_layout = QVBoxLayout()
        rl.addLayout(self.recipe_layout)
        self.edit_toolbar = QWidget()
        et = QHBoxLayout(self.edit_toolbar)
        et.setContentsMargins(0, 0, 0, 0)
        self.add_color_button = QPushButton("Add color")
        self.reset_button = QPushButton("Reset keep / don't use")
        et.addWidget(self.add_color_button); et.addWidget(self.reset_button); et.addStretch(1)
        self.edit_toolbar.hide()
        rl.addWidget(self.edit_toolbar)
        self.choices_label = self._dim("")    # says what is still held or ruled out once editing is done
        self.choices_label.hide()
        rl.addWidget(self.choices_label)
        actions = QHBoxLayout()
        self.edit_button = QPushButton("Edit recipe")
        self.compare_button = QPushButton("Compare…")
        self.accept_button = QPushButton("Accept")
        self.mixer_button = QPushButton("Try in Mixer")
        self.mixer_button.setToolTip("Open the Mixer with these colors and percentages, to adjust them by hand")
        self.mixer_button.hide()                  # part of editing the recipe
        self.batch_button = QPushButton("Prepare batch")
        for b in (self.edit_button, self.compare_button, self.accept_button, self.batch_button, self.mixer_button):
            actions.addWidget(b)
        actions.addStretch(1)
        rl.addLayout(actions)
        self.saved_label = QLabel("")
        self.saved_label.setWordWrap(True)
        rl.addWidget(self.saved_label)
        self.show_in_library_button = QPushButton("Show in Library")
        self.show_in_library_button.hide()
        rl.addWidget(self.show_in_library_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.view_card_button = QPushButton("View Color Card")
        self.view_card_button.hide()
        rl.addWidget(self.view_card_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.result_box.hide()
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget(); hl = QVBoxLayout(holder); hl.addWidget(self.result_box); hl.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll, 1)

        self.hex_input.textChanged.connect(self._target_edited)
        self.hex_input.returnPressed.connect(self.suggest_button.click)
        self.suggest_button.clicked.connect(self.suggest)
        self.cancel_button.clicked.connect(self.cancel_search)
        self.edit_button.clicked.connect(self.toggle_edit)
        self.reset_button.clicked.connect(self.reset_edits)
        self.add_color_button.clicked.connect(self.add_color)
        self.compare_button.clicked.connect(self.compare)
        self.batch_button.clicked.connect(self.prepare_batch)
        self.accept_button.clicked.connect(self.accept_result)
        self.mixer_button.clicked.connect(self.try_in_mixer)
        self.show_in_library_button.clicked.connect(self._show_saved)
        self.view_card_button.clicked.connect(self._view_card)
        self.ignore_custom.toggled.connect(self._on_ignore_toggled)
        context.state.ignore_custom_colors_changed.connect(self._on_state_ignore_changed)
        self._saved_number = None
        self._set_result_actions(False)

    @staticmethod
    def _dim(text):
        label = QLabel(text); label.setWordWrap(True); label.setEnabled(False)
        return label

    # ----- loading ------------------------------------------------------------------------------------
    def refresh(self):
        def load(conn):
            s = core_settings.get_settings(conn)
            index = library.LibraryIndex.build(library.load_colors(conn))
            medium, brand = library.working_context(conn, index)
            return s, medium, brand, [f["name"] for f in core_settings.families(conn)], core_projects.active_project(conn)
        try:
            with database.connection(self.context.db_path) as conn:
                s, self.medium, self.brand, self.families, self.project = load(conn)
        except sqlite3.Error as exc:
            self.error.setText(f"Could not read the database: {exc}")
            return
        self.basic_only = s["prediction_pool"] == "basic"
        self._show_context()
        self.project_label.setText(f"Active project: {self.project['name']}" if self.project else "Active project: None")

    def receive(self, target_hex=None, photo=None, note=None, run=False, target_lab=None):
        """Another page hands over a color to predict: from Inspect with the photo it was measured from, from Munsell
        with a `note` saying which chip it is and `run` to search at once."""
        if run and self.worker is not None:            # a search for the previous target is of no use now
            self.cancel_search()
            self.wait_for_search()
        if target_hex:
            self.set_target(target_hex)
            self.target_lab = target_lab
        self.source_label.setText(f"Target: {note}" if note else "")
        self.source_label.setVisible(bool(note))
        self.photo = photo
        self.photo_label.setText(f"Photo attached: {photo[1]} — Accept saves the color measured from it, kept with "
                                 f"the photo and this recipe." if photo else "")
        self.photo_label.setVisible(bool(photo))
        if run:
            self.suggest()

    def set_target(self, hex_value):
        """Used when another page hands over a color to predict."""
        self.hex_input.setText(hex_value.upper() if hex_value.startswith("#") else "#" + hex_value.upper())

    # ----- target ------------------------------------------------------------------------------------------
    def target(self):
        return prediction.normalise_target(self.hex_input.text())

    def _target_edited(self, _text):
        self.source_label.hide()                      # a typed target is no longer the reference that was sent
        self.target_lab = None
        set_swatch(self.hex_swatch, self.target())
        self.editing = False
        self.locked.clear(); self.blocked.clear()
        self.edit_button.setText("Edit recipe")
        self.edit_hint.hide(); self.edit_toolbar.hide(); self.mixer_button.hide()
        self._render_recipe()

    # ----- search --------------------------------------------------------------------------------------------
    def search_params(self):
        return dict(target_hex=self.target(), medium=self.medium, brand=self.brand, basic_only=self.basic_only,
                    ignore_custom=self.context.state.ignore_custom_colors,
                    locked=sorted(self.locked), excluded=sorted(self.blocked), target_lab=self.target_lab)

    def suggest(self):
        if self.worker is not None:
            return
        self.error.setText("")
        self.saved_label.setText("")
        self.show_in_library_button.hide()
        self.view_card_button.hide()
        self._set_result_actions(False)
        self.result_box.hide()
        if self.target() is None:
            self.error.setText("Type a 6-digit hex color first, like #A3512F.")
            return
        self.suggest_button.setEnabled(False)
        self.hex_input.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress_row.show()
        self.worker = SearchWorker(self.context.db_path, self.search_params())
        self.worker.progressed.connect(self._on_progress)
        self.worker.succeeded.connect(self._on_result)
        self.worker.failed.connect(self._on_failed)
        self.worker.cancelled_signal.connect(self._on_cancelled)
        self.worker.finished.connect(self._on_thread_done)
        self.worker.start()

    def cancel_search(self):
        if self.worker is not None:
            self.worker.cancel()
            self.cancel_button.setEnabled(False)

    def wait_for_search(self, timeout_ms=60000):
        """Block until a running search has finished and its result was handled (tests, shutdown)."""
        worker = self.worker
        if worker is not None:
            worker.wait(timeout_ms)
            from PySide6.QtCore import QCoreApplication
            QCoreApplication.processEvents()

    def shutdown(self):
        """Stop a running search and wait for its thread (called when the window closes)."""
        if self.worker is not None:
            self.worker.cancel()
            self.worker.wait(30000)

    def _on_progress(self, done, total):
        self.progress.setRange(0, total)
        self.progress.setValue(done)

    def _on_thread_done(self):
        worker, self.worker = self.worker, None
        self.progress_row.hide()
        self.cancel_button.setEnabled(True)
        self.suggest_button.setEnabled(True)
        self.hex_input.setEnabled(True)
        if worker is not None:
            worker.deleteLater()

    def _on_failed(self, message):
        self.error.setText(message)
        self._keep_choices_reachable()

    def _on_cancelled(self):
        self.error.setText("Search cancelled.")
        self._keep_choices_reachable()

    def _keep_choices_reachable(self):
        """A search that fails must not hide the recipe whose keep / don't use ticks are behind it."""
        if self.result is not None and (self.locked or self.blocked):
            self.result_box.show()
            self._set_result_actions(True)

    def _on_result(self, result):
        self.result = result
        self.removed_since_search = False
        self.error.setText("")
        if self.worker is not None:
            self.result_ignore_custom = self.worker.params["ignore_custom"]
        self.ingredients = [dict(i) for i in result["ingredients"]]
        self.locked = {n for n in self.locked if any(i["number"] == n for i in self.ingredients)}
        set_swatch(self.target_swatch, result["target_hex"])
        set_swatch(self.achieved_swatch, result["achieved_hex"])
        self.target_label.setText(result["target_hex"])
        self.achieved_label.setText(result["achieved_hex"])
        tier, label = prediction.match_tier(result["delta_e"])
        self.badge.setText(f"{label} — ΔE {result['delta_e']}")
        self.badge.setStyleSheet(f"color: {TIER_COLORS[tier]};")
        self.badge_tier = tier
        self._render_recipe()
        self.result_box.show()
        self._set_result_actions(True)

    def _set_result_actions(self, on):
        self.edit_button.setEnabled(on)
        for b in (self.accept_button, self.compare_button, self.batch_button):
            b.setEnabled(on and not self.removed_since_search)

    # ----- recipe / edit mode -------------------------------------------------------------------------------------
    def _render_recipe(self):
        while self.recipe_layout.count():
            item = self.recipe_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide(); w.setParent(None); w.deleteLater()
        self.rows = []
        for ing in self.ingredients:
            row = RecipeRow(self, ing, self.editing, self.locked, self.blocked)
            row.remove_button.setEnabled(len(self.ingredients) > 1)
            self.recipe_layout.addWidget(row)
            self.rows.append(row)
        self.add_color_button.setEnabled(len(self.ingredients) < MAX_INGREDIENTS)
        self.reset_button.setEnabled(bool(self.locked or self.blocked))
        self._show_choices()

    def _show_choices(self):
        parts = [f"{word} {', '.join('#' + n for n in sorted(numbers))}"
                 for word, numbers in (("keep", self.locked), ("don't use", self.blocked)) if numbers]
        self.choices_label.setText(f"Still applied at the next Suggest: {'; '.join(parts)}. Edit recipe to change.")
        self.choices_label.setVisible(bool(parts) and not self.editing)

    def toggle_edit(self):
        self.editing = not self.editing
        self.edit_button.setText("Done editing" if self.editing else "Edit recipe")
        self.edit_hint.setVisible(self.editing)
        self.edit_toolbar.setVisible(self.editing)
        self.mixer_button.setVisible(self.editing)
        self._render_recipe()

    def set_keep(self, number, on):
        if on:
            self.locked.add(number); self.blocked.discard(number)
        else:
            self.locked.discard(number)
        self._after_flag_change()

    def set_exclude(self, number, on):
        if on:
            self.blocked.add(number); self.locked.discard(number)
        else:
            self.blocked.discard(number)
        self._after_flag_change()

    def _after_flag_change(self):
        # the other checkbox of the same row must follow (keep and don't-use are exclusive)
        for row in self.rows:
            row.keep.blockSignals(True); row.exclude.blockSignals(True)
            row.keep.setChecked(row.number in self.locked)
            row.exclude.setChecked(row.number in self.blocked)
            row.keep.blockSignals(False); row.exclude.blockSignals(False)
        self.reset_button.setEnabled(bool(self.locked or self.blocked))

    def reset_edits(self):
        self.locked.clear(); self.blocked.clear()
        self._render_recipe()

    def _choose_color(self, exclude_numbers):
        def search(text):
            try:
                with database.connection(self.context.db_path) as conn:
                    return prediction.replacement_choices(conn, self.medium, self.brand, self.basic_only,
                                                          exclude_numbers=exclude_numbers, text=text,
                                                          ignore_custom=self.context.state.ignore_custom_colors)
            except sqlite3.Error:
                return []
        dialog = ColorPickerDialog(search, title="Choose a replacement color", confirm_text="Use this color", parent=self)
        if self._run_dialog(dialog) and dialog.chosen:
            with database.connection(self.context.db_path) as conn:
                return conn.execute("SELECT * FROM colors WHERE number = ?", (dialog.chosen,)).fetchone()
        return None

    def swap(self, number):
        row = self._choose_color([i["number"] for i in self.ingredients])
        if row is None:
            return
        color = dict(row)
        self.ingredients = prediction.substitute(self.ingredients, number, color)
        self.locked.discard(number)
        self.locked.add(color["number"]); self.blocked.discard(color["number"])
        self._render_recipe()

    def remove(self, number):
        """Take a color out of the recipe. A "don't use" tick on it stays; a "keep" goes with it."""
        if len(self.ingredients) <= 1:
            return
        gone = [i for i in self.ingredients if i["number"] == number]
        self.ingredients = [i for i in self.ingredients if i["number"] != number]
        self.locked.discard(number)
        if any(i["percentage"] for i in gone):
            self.removed_since_search = True
            self._set_result_actions(True)
            self.saved_label.setText("Press Suggest to work out the match for the new recipe.")
        self._render_recipe()

    def add_color(self):
        if len(self.ingredients) >= MAX_INGREDIENTS:
            return
        row = self._choose_color([i["number"] for i in self.ingredients])
        if row is None:
            return
        color = dict(row)
        self.ingredients = prediction.with_added(self.ingredients, color)
        self.locked.add(color["number"]); self.blocked.discard(color["number"])
        self._render_recipe()

    def try_in_mixer(self):
        if self.result is None or not self.ingredients or not self.context.navigator:
            return
        note = "" if self.source_label.isHidden() else self.source_label.text().removeprefix("Target: ").split(" — ")[0]
        self.context.navigator("mixer", recipe=[(i["number"], i["percentage"]) for i in self.ingredients],
                               target_hex=self.result["target_hex"], target_lab=self.result.get("target_lab"), note=note)

    def prepare_batch(self):
        """The grams of each paint in the recipe on screen, for a batch of a chosen weight."""
        if self.result is None or not self.ingredients:
            return
        self._run_dialog(BatchDialog(self.ingredients, self))

    # ----- compare / accept ---------------------------------------------------------------------------------------------
    def compare(self):
        if self.result is None:
            return
        self._run_dialog(CompareDialog(self.result["target_hex"], self.result["achieved_hex"], self,
                                       target_lab=self.result.get("target_lab")))

    def accept_result(self):
        if self.result is None:
            return None
        shown_hex = self._photo_hex() if self.photo else self.result["achieved_hex"]
        name, family = mixing.guess_name(shown_hex)
        dialog = AcceptDialog(shown_hex, name, family, self.families, self.brand, self.medium,
                              self.project["name"] if self.project else None, self)
        if not self._run_dialog(dialog):
            return None
        values = dialog.values()
        if self.photo:
            return self._accept_photo(values)
        try:
            with database.connection(self.context.db_path) as conn:
                res = mixing.save_mix(conn, prediction.slots_for_saving(self.ingredients), self.medium, self.brand,
                                      name_override=values["name"], family_override=values["family"],
                                      target_hex=self.result["target_hex"], save_to_project=values["to_project"],
                                      target_lab=self.result.get("target_lab"),
                                      ignore_custom=self.result_ignore_custom)
        except mixing.MixError as exc:
            self.error.setText(str(exc))
            return None
        except sqlite3.Error as exc:
            self.error.setText(f"The recipe was not saved: {exc}")
            return None
        extra = (" Also added to the Palette." if res["added_to_basic"] else "") + \
                (f" Also saved to {res['added_to_project']}." if res["added_to_project"] else "")
        self.saved_label.setText(f"Saved as #{res['number']} — {res['name']}.{extra}")
        self._saved_number = res["number"]
        self.show_in_library_button.show()
        self.view_card_button.show()
        return res

    def _photo_hex(self):
        try:
            return inspect_photo.measure_image(self.photo[0])
        except Exception:
            return self.result["target_hex"]

    def _accept_photo(self, values):
        """Save the photographed color (re-measured from the photo) with the recipe found for it."""
        path, original = self.photo
        photos = self.context.db_path.parent / "photos"
        photos.mkdir(parents=True, exist_ok=True)
        try:
            with database.connection(self.context.db_path) as conn:
                ingredients, medium = mixing.slots_to_ingredients(
                    conn, prediction.slots_for_saving(self.ingredients), self.medium,
                    ignore_custom=self.result_ignore_custom, brand=self.brand)
                res = inspect_photo.accept(conn, path, original, ingredients, medium, self.brand,
                                           family_override=values["family"], name_override=values["name"],
                                           save_to_project=values["to_project"],
                                           photos_dir=photos)
                if not res["ok"]:
                    conn.rollback()
        except mixing.MixError as exc:
            self.error.setText(str(exc))
            return None
        except sqlite3.Error as exc:
            self.error.setText(f"The color was not saved: {exc}")
            return None
        if not res["ok"]:
            if res.get("duplicate"):
                self.error.setText(f"A color named “{res['existing_name']}” (#{res['existing_number']}) already has a "
                                   f"card — pick another name.")
            else:
                self.error.setText(res["error"])
            return None
        self.error.setText("")
        extra = (" Also added to the Palette." if res["added_to_basic"] else "") + \
                (f" Also saved to {res['added_to_project']}." if res["added_to_project"] else "")
        self.saved_label.setText(f"Saved as #{res['number']} — {res['name']}, with its photo.{extra}")
        self._saved_number = res["number"]
        self.show_in_library_button.show()
        self.view_card_button.show()
        self.receive(photo=None)
        return res

    def _view_card(self):
        if self._saved_number and self.context.navigator:
            self.context.navigator("card", number=self._saved_number)

    def _show_saved(self):
        if self._saved_number and self.context.navigator:
            self.context.navigator("library", number=self._saved_number)

    # ----- seams, shared flag ----------------------------------------------------------------------------------------------------
    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _show_context(self):
        setting = "basic" if self.basic_only else "library"
        try:
            with database.connection(self.context.db_path) as conn:
                pool = core_palette.pool_label(conn, setting, self.brand, self.medium,
                                               self.context.state.ignore_custom_colors)
        except sqlite3.Error:
            return
        self.context_label.setText(f"Working in: {self.medium} · {self.brand}   |   Searching: {pool}   |   change on Library / Settings")

    def _on_ignore_toggled(self, checked):
        self.context.state.ignore_custom_colors = checked

    def _on_state_ignore_changed(self, value):
        if self.ignore_custom.isChecked() != value:
            self.ignore_custom.setChecked(value)
        if value:                  # the checkbox wins: let go of any custom or extracted color being kept
            self.locked -= {i["number"] for i in self.ingredients if i.get("custom") or i.get("extracted")}
        self._show_context()
        self._render_recipe()
