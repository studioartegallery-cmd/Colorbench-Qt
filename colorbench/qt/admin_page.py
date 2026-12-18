# rev 1.1
"""
colorbench/qt/admin_page.py

The Admin page (Qt migration step 4q), available only when the application was started in debug mode. A danger
notice first (it can be dismissed for good), then database backups (create now, restore one) and the thirteen
maintenance operations. Each operation opens a window that first inspects the current data, then, for the seven that
change something, runs on exactly that inspected scope after one confirmation. Inspection and execution run on a worker
thread, because checking a whole library can take a while.
"""

import json
import sqlite3
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from colorbench.qt import panels
from colorbench.core import admin, backups, database, settings as core_settings


class CallWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as exc:                          # shown to the person; never left as a dead thread
            self.failed.emit(str(exc) or exc.__class__.__name__)


class DangerDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Admin")
        layout = QVBoxLayout(self)
        title = QLabel("DANGER")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 10); title.setFont(f)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("color: #c85850;")
        layout.addWidget(title)
        message = QLabel("You're entering the Admin area. These tools operate directly on your library's data and "
                         "numbering. Used carelessly, they can damage or corrupt data that can't be recovered.")
        message.setWordWrap(True)
        layout.addWidget(message)
        self.dont_show = QCheckBox("Don't show this again")
        layout.addWidget(self.dont_show)
        row = QHBoxLayout()
        self.proceed_button = QPushButton("I understand, proceed")
        self.cancel_button = QPushButton("Cancel")
        row.addStretch(1); row.addWidget(self.cancel_button); row.addWidget(self.proceed_button)
        layout.addLayout(row)
        self.proceed_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.setMinimumWidth(420)


class MaintenanceDialog(QDialog):
    """One operation: its parameters, the inspection of current data, and (for a changing operation) its Execute button."""

    def __init__(self, page, operation):
        super().__init__(page)
        self.page = page
        self.operation = operation["key"]
        self.spec = operation
        self.preview = None
        self.busy = False
        self.worker = None
        self.setWindowTitle(operation["name"])
        self.resize(900, 640)
        layout = QVBoxLayout(self)
        head = QHBoxLayout()
        self.title_label = QLabel(operation["name"])
        f = self.title_label.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 4); self.title_label.setFont(f)
        self.badge_label = QLabel(operation["badge"])
        self.badge_label.setEnabled(False)
        head.addWidget(self.title_label); head.addWidget(self.badge_label); head.addStretch(1)
        layout.addLayout(head)
        self.intro_label = QLabel(admin.INTROS[self.operation])
        self.intro_label.setWordWrap(True)
        layout.addWidget(self.intro_label)

        params = QHBoxLayout()
        self.brand_combo = self.threshold = self.start_edit = self.end_edit = self.preview_button = None
        if self.operation in admin.BRAND_SCOPED:
            params.addWidget(QLabel("Brand"))
            self.brand_combo = QComboBox()
            self.brand_combo.addItems(["All", *page.brand_names()])
            self.brand_combo.currentIndexChanged.connect(self.load_preview)
            params.addWidget(self.brand_combo)
        kind = admin.PARAMETERS.get(self.operation)
        if kind == "threshold":
            params.addWidget(QLabel("Delta E threshold"))
            self.threshold = QDoubleSpinBox()
            self.threshold.setRange(0.1, 25); self.threshold.setSingleStep(0.1); self.threshold.setDecimals(1)
            self.threshold.setValue(2.0)
            params.addWidget(self.threshold)
            self.preview_button = QPushButton("Refresh preview")
        elif kind == "range":
            params.addWidget(QLabel("Starting number"))
            self.start_edit = QLineEdit(); self.start_edit.setPlaceholderText("e.g. 3-1")
            params.addWidget(self.start_edit)
            params.addWidget(QLabel("Ending number"))
            self.end_edit = QLineEdit(); self.end_edit.setPlaceholderText("e.g. 3-20")
            params.addWidget(self.end_edit)
            self.preview_button = QPushButton("Preview range")
        if self.preview_button:
            self.preview_button.clicked.connect(self.load_preview)
            params.addWidget(self.preview_button)
        params.addStretch(1)
        layout.addLayout(params)

        self.status = QLabel("Loading current data…")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.output = QWidget()
        self.output_layout = QVBoxLayout(self.output)
        self.output_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(self.output)
        layout.addWidget(scroll, 1)
        self.table = None
        self.report = None
        self.selection_label = None

        foot = QHBoxLayout()
        foot.addStretch(1)
        self.close_button = QPushButton("Close")
        self.execute_button = QPushButton(admin.ACTIONS.get(self.operation, "Execute"))
        foot.addWidget(self.close_button); foot.addWidget(self.execute_button)
        layout.addLayout(foot)
        self.execute_button.setVisible(self.operation in admin.EXECUTING)
        self.execute_button.setEnabled(False)
        if self.operation in admin.DESTRUCTIVE:
            self.execute_button.setStyleSheet("color: #c85850; font-weight: bold;")
        self.close_button.clicked.connect(self.reject)
        self.execute_button.clicked.connect(self.run)
        self.load_preview()

    # ----- parameters ------------------------------------------------------------------------------------------
    def params(self):
        out = {}
        if self.brand_combo is not None:
            out["brand"] = self.brand_combo.currentText()
        if self.threshold is not None:
            out["threshold"] = str(self.threshold.value())
        if self.start_edit is not None:
            out["start"], out["end"] = self.start_edit.text(), self.end_edit.text()
        return out

    def selected_numbers(self):
        if self.table is None or self.operation not in admin.SELECTABLE:
            return []
        return [self.table.item(r, 1).text() for r in range(self.table.rowCount())
                if self.table.item(r, 0).checkState() == Qt.CheckState.Checked]

    # ----- inspecting ----------------------------------------------------------------------------------------------
    def _start(self, fn, on_done, working):
        self.busy = True
        self.close_button.setEnabled(False)
        self.status.setText(working)
        worker = CallWorker(fn)
        self.worker = worker
        worker.done.connect(on_done)
        worker.failed.connect(self._failed)
        worker.finished.connect(self._finished)
        worker.start()

    def load_preview(self, *_):
        if self.busy:
            return
        self.preview = None
        self._clear_output()
        self._update_execute()
        params, db, backups_dir = self.params(), self.page.context.db_path, self.page.backups_dir()

        def inspect():
            with database.connection(db) as conn:
                return admin.preview(conn, self.operation, params, db, backups_dir)
        self._start(inspect, self._previewed, "Inspecting current data…")

    def _previewed(self, preview):
        self.preview = preview
        self.render(preview)
        scope = f" · Brand: {preview['scope']}" if isinstance(preview, dict) and preview.get("scope") else ""
        self.status.setText(f"Current inspection complete{scope}.")
        self._update_execute()

    def _failed(self, message):
        self.status.setText(message)
        self._update_execute()

    def _finished(self):
        worker, self.worker = self.worker, None
        self.busy = False
        self.close_button.setEnabled(True)
        if worker is not None:
            worker.deleteLater()
        self._update_execute()

    def wait_for_work(self, timeout_ms=60000):
        if self.worker is not None:
            self.worker.wait(timeout_ms)
        QCoreApplication.processEvents()

    # ----- rendering -------------------------------------------------------------------------------------------------
    def _clear_output(self):
        while self.output_layout.count():
            item = self.output_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.table = self.report = self.selection_label = None
        self.group_tables = []

    def _add_report(self, data):
        self.report = QPlainTextEdit(json.dumps(data, indent=2, default=str))
        self.report.setReadOnly(True)
        self.report.setMaximumHeight(220)
        self.output_layout.addWidget(self.report)

    def _table(self, headers, rows, selectable=False):
        table = QTableWidget(len(rows), len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.setMinimumHeight(max(120, min(30 * len(rows) + 34, 440)))
        for r, cells in enumerate(rows):
            for c, text in enumerate(cells):
                item = QTableWidgetItem("" if text is None else str(text))
                if selectable and c == 0:
                    item.setText("")
                    item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                    item.setCheckState(Qt.CheckState.Checked)
                table.setItem(r, c, item)
        table.resizeColumnsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def render(self, preview):
        self._clear_output()
        op = self.operation
        if preview.get("colors") is not None and "colors" in preview:
            if op in admin.SELECTABLE:
                bar = QHBoxLayout()
                self.select_all_button = QPushButton("Select All")
                self.clear_all_button = QPushButton("Clear All")
                self.selection_label = QLabel("")
                bar.addWidget(self.select_all_button); bar.addWidget(self.clear_all_button)
                bar.addWidget(self.selection_label); bar.addStretch(1)
                holder = QWidget(); holder.setLayout(bar); bar.setContentsMargins(0, 0, 0, 0)
                self.output_layout.addWidget(holder)
                rows = [("", c["number"], c["name"], c["brand"], c["hex"], c["source"]) for c in preview["colors"]]
                self.table = self._table(["Select", "Number", "Name", "Brand", "HEX", "Source"], rows, selectable=True)
                self.output_layout.addWidget(self.table)
                self.table.itemChanged.connect(self._selection_changed)
                self.select_all_button.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
                self.clear_all_button.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
            else:
                self.table = self._table(self._COLOR_HEADERS, [self._color_row(c) for c in preview["colors"]])
                self.output_layout.addWidget(self.table)
            self._add_report({"scope": preview.get("scope"), "displayed": preview.get("count"),
                              "dependent_records_affected": preview.get("dependents"),
                              "pending_extractions_preserved": preview.get("pending_extractions_preserved")})
            self._selection_changed()
        elif preview.get("groups") is not None and op == "duplicates":
            if not preview["groups"]:
                self.output_layout.addWidget(QLabel("No exact duplicates found."))
            for group in preview["groups"]:
                self.output_layout.addWidget(QLabel(f"{group['hex']} · {group['count']} colors"))
                t = self._table(self._COLOR_HEADERS, [self._color_row(c) for c in group["colors"]])
                self.group_tables.append(t)
                self.output_layout.addWidget(t)
        elif preview.get("pairs") is not None:
            if not preview["pairs"]:
                self.output_layout.addWidget(QLabel("No near-duplicate pairs found at this threshold."))
            else:
                rows = [(f"{p['first']['number']} · {p['first']['name']}", f"{p['second']['number']} · {p['second']['name']}",
                         f"{p['first']['hex']} / {p['second']['hex']}", p["delta_e"],
                         f"{p['first']['source']} / {p['second']['source']}") for p in preview["pairs"]]
                self.table = self._table(["Color 1", "Color 2", "HEX", "ΔE", "Source"], rows)
                self.output_layout.addWidget(self.table)
        elif preview.get("changes") is not None:
            self._add_report({"scope": preview.get("scope"), "examined": preview.get("examined") or preview.get("eligible"),
                              "unchanged": preview.get("unchanged"), "changes_required": preview.get("count"),
                              "errors": len(preview.get("errors", []))})
            rows = [(i["number"], i.get("current_name") or i.get("name"), i.get("hex"), i.get("source") or "",
                     f"→ {i['proposed_name']}" if i.get("proposed_name") else f"→ Lab {json.dumps(i.get('after'))}", "")
                    for i in preview["changes"]]
            self.table = self._table(self._COLOR_HEADERS, rows)
            self.output_layout.addWidget(self.table)
        else:
            self._add_report(preview)
        self.output_layout.addStretch(1)

    _COLOR_HEADERS = ["Number", "Name", "HEX", "Source", "Brand", "Projects"]

    @staticmethod
    def _color_row(c):
        return (c["number"], c["name"], c["hex"], c["source"], c.get("brand") or "",
                ", ".join(p["name"] for p in c.get("projects") or []))

    def _set_all(self, state):
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(state)
        self.table.blockSignals(False)
        self._selection_changed()

    def _selection_changed(self, *_):
        if self.operation not in admin.SELECTABLE or self.table is None or self.selection_label is None:
            self._update_execute()
            return
        n = len(self.selected_numbers())
        self.selection_label.setText(f"{n} selected")
        by_number = (self.preview or {}).get("dependents_by_number")
        if by_number and self.report is not None:
            totals = {}
            for number in self.selected_numbers():
                for key, value in (by_number.get(number) or {}).items():
                    totals[key] = totals.get(key, 0) + value
            self.report.setPlainText(json.dumps({"scope": self.preview.get("scope"), "selected": n,
                                                 "dependent_records_affected": totals,
                                                 "pending_extractions_preserved": self.preview.get("pending_extractions_preserved")},
                                                indent=2))
        self._update_execute()

    # ----- executing ---------------------------------------------------------------------------------------------------
    def _update_execute(self):
        if self.operation not in admin.EXECUTING:
            return
        if self.operation in admin.SELECTABLE:
            n = len(self.selected_numbers())
            self.execute_button.setText(f"Delete {n} Color{'' if n == 1 else 's'}")
        disabled = self.busy or self.preview is None
        p = self.preview
        if p is not None:
            if self.operation == "renumber" and not p.get("allowed"):
                disabled = True
            if self.operation == "delete_range" and (p.get("requires_parameters") or not p.get("count")):
                disabled = True
            if self.operation in admin.SELECTABLE and not self.selected_numbers():
                disabled = True
            if self.operation in ("names", "metadata") and not p.get("count"):
                disabled = True
        self.execute_button.setEnabled(not disabled)

    def run(self):
        if self.busy or not self.execute_button.isEnabled():
            return
        if not self._confirm(f"Confirm {self.spec['name']}?",
                             "The inspected preview above is the exact scope that will be submitted."):
            return
        params = {**self.params(), "selected_numbers": self.selected_numbers()}
        db, backups_dir, operation = self.page.context.db_path, self.page.backups_dir(), self.operation
        self.execute_button.setEnabled(False)
        self._start(lambda: admin.execute(db, backups_dir, operation, params), self._executed,
                    "Operation in progress. Do not close this window…")

    def _executed(self, result):
        self.status.setText("Operation completed.")
        self._clear_output()
        self._add_report(result)
        self.output_layout.addStretch(1)
        self.execute_button.setVisible(False)
        self.preview = None
        self.page.operation_finished(self.operation, result)

    # Escape and closing the window while an operation runs are ignored, as on the web page.
    def reject(self):
        if not self.busy:
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)

    def _confirm(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes


class AdminPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.dialog = None
        self.operations_run = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        head = QHBoxLayout()
        title = QLabel("Admin")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        head.addWidget(title); head.addStretch(1)
        state = QLabel("Debug mode · Admin enabled")
        state.setEnabled(False)
        head.addWidget(state)
        outer.addLayout(head)
        sub = QLabel("Developer-only maintenance tools. This page exists only when debug mode is enabled at application boot.")
        sub.setWordWrap(True)
        outer.addWidget(sub)
        note = QLabel("Direct database operations. These tools alter Library numbering or permanently remove classes of "
                      "colors. Use them only after creating a current database backup.")
        note.setWordWrap(True)
        outer.addWidget(note)

        box = QGroupBox("Database backups — data safety")
        bl = QVBoxLayout(box)
        desc = QLabel("ColorBench automatically creates a verified SQLite backup before startup migrations and keeps the 10 "
                      "most recent backups. Create one manually before important work, or restore a previous snapshot. "
                      "Restoring first preserves the current database as a separate pre-restore safety backup.")
        desc.setWordWrap(True)
        bl.addWidget(desc)
        self.backup_message = QLabel("")
        self.backup_message.setWordWrap(True)
        bl.addWidget(self.backup_message)
        row = QHBoxLayout()
        self.create_button = QPushButton("Create backup now")
        row.addWidget(self.create_button); row.addStretch(1)
        bl.addLayout(row)
        self.backup_combo = QComboBox()
        self.backup_details = QLabel("")
        self.restore_button = QPushButton("Restore selected backup")
        self.restore_button.setStyleSheet("color: #c85850;")
        self.no_backups = QLabel("No backups yet.")
        for w in (self.backup_combo, self.backup_details, self.restore_button, self.no_backups):
            bl.addWidget(w)
        outer.addWidget(box)

        maintenance = QVBoxLayout()
        heading = QLabel("Maintenance operations")
        hf = heading.font(); hf.setBold(True); hf.setPointSizeF(hf.pointSizeF() + 2); heading.setFont(hf)
        maintenance.addWidget(heading)
        grid = QGridLayout()
        self.operation_buttons = {}
        for i, op in enumerate(admin.OPERATIONS):
            button = QPushButton(f"{op['name']}\n{op['badge']}")
            button.setMinimumHeight(52)
            button.clicked.connect(lambda _=False, o=op: self.open_operation(o["key"]))
            grid.addWidget(button, i // 3, i % 3)
            self.operation_buttons[op["key"]] = button
        maintenance.addLayout(grid)
        outer.addWidget(panels.boxed(maintenance))
        outer.addStretch(1)

        self.create_button.clicked.connect(self.create_backup)
        self.restore_button.clicked.connect(self.restore_backup)
        self.backup_combo.currentIndexChanged.connect(self._show_backup_details)
        self._load_backups()

    # ----- paths and data --------------------------------------------------------------------------------------------
    def backups_dir(self):
        return Path(self.context.db_path).parent / "backups"

    def brand_names(self):
        with database.connection(self.context.db_path) as conn:
            return [r["name"] for r in conn.execute("SELECT name FROM brands ORDER BY sort_order, name")]

    # ----- showing the page -------------------------------------------------------------------------------------------
    def refresh(self):
        self._load_backups()
        with database.connection(self.context.db_path) as conn:
            dismissed = core_settings.admin_warning_dismissed(conn)
        if not dismissed:
            dialog = DangerDialog(self)
            accepted = self._run_dialog(dialog)
            if not accepted:
                if self.context.navigator:
                    self.context.navigator("library")
                return
            if dialog.dont_show.isChecked():
                with database.connection(self.context.db_path) as conn:
                    core_settings.dismiss_admin_warning(conn)

    # ----- backups ------------------------------------------------------------------------------------------------------
    def _load_backups(self, select=None):
        rows = backups.list_backups(self.backups_dir())
        self.backup_combo.blockSignals(True)
        self.backup_combo.clear()
        for b in rows:
            self.backup_combo.addItem(f"{b['created_at']} — {b['size_kb']} KB — {b['name']}", b["name"])
        if select:
            i = self.backup_combo.findData(select)
            if i >= 0:
                self.backup_combo.setCurrentIndex(i)
        self.backup_combo.blockSignals(False)
        have = bool(rows)
        for w in (self.backup_combo, self.backup_details, self.restore_button):
            w.setVisible(have)
        self.no_backups.setVisible(not have)
        self._show_backup_details()

    def _show_backup_details(self, *_):
        self.backup_details.setText(self.backup_combo.currentText())

    def _say(self, text, error=False):
        self.backup_message.setText(text)
        self.backup_message.setStyleSheet("color: #c85850;" if error else "color: #43a967;")

    def create_backup(self):
        try:
            path = backups.create_backup(self.context.db_path, self.backups_dir(), "manual")
        except Exception:
            self._say("Could not create the database backup.", error=True)
            return
        self._load_backups(select=path.name if path else None)
        self._say(f"Backup created: {path.name}" if path else
                  "No database exists yet, so there was nothing to back up.")

    def restore_backup(self):
        name = self.backup_combo.currentData()
        if not name:
            return
        if not self._confirm("Restore backup", "Restore this database backup? The current database will be preserved as a "
                                               "safety backup first, then replaced."):
            return
        try:
            safety = backups.restore_backup(self.context.db_path, self.backups_dir(), name)
        except ValueError as exc:
            self._say(str(exc), error=True)
            return
        except Exception:
            self._say("Could not restore that database backup.", error=True)
            return
        self._load_backups()
        self._say(f"Restored {name}. Pre-restore safety backup: "
                  f"{safety.name if safety else 'none (the current database was empty)'}")

    # ----- maintenance ----------------------------------------------------------------------------------------------------
    def open_operation(self, key):
        spec = next(o for o in admin.OPERATIONS if o["key"] == key)
        dialog = MaintenanceDialog(self, spec)
        self.dialog = dialog
        self._run_dialog(dialog)
        dialog.wait_for_work()
        self.dialog = None
        dialog.deleteLater()

    def operation_finished(self, key, result):
        self.operations_run.append((key, result))
        self._load_backups()

    # ----- worker hygiene -----------------------------------------------------------------------------------------------
    def wait_for_work(self, timeout_ms=60000):
        if self.dialog is not None:
            self.dialog.wait_for_work(timeout_ms)

    def shutdown(self):
        if self.dialog is not None and self.dialog.worker is not None:
            self.dialog.worker.wait(60000)

    # ----- seams --------------------------------------------------------------------------------------------------------------
    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _confirm(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes
