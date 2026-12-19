# rev 1.16
"""
colorbench/qt/mainwindow.py

The main window: a sidebar listing the pages, the page itself, a status bar,
and a menu bar. Mirrors the old web sidebar (same pages, same order, same
Default/Light/Dark theme choice, remembered in the database settings row).
The sidebar can be hidden (Ctrl+B), but every start shows it: a hidden sidebar
takes all the navigation with it. "Shut Down Server" has no equivalent: the app is
simply quit (File > Quit, Ctrl+Q).
"""

import sqlite3
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QSize, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QAbstractScrollArea, QApplication, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QStackedWidget, QWidget,
)

from colorbench.core import database, library
from colorbench.core import settings as core_settings
from colorbench.qt import gamut, pages as pages_module, panels
from colorbench.qt.state import AppContext, AppState
from colorbench.qt.theme import THEMES, apply_theme

# Pages that hold paints on screen (slots, a recipe, chosen colors). Each Medium and Brand gets its own copy of them
# for this run, so switching brand never carries paints across, and coming back finds the work as it was left.
PER_BRAND_PAGES = ("mixer", "prediction", "munsell", "web_colors", "ridgway", "shades", "harmony", "color_wheel")

SIDEBAR_WIDTH = 190
SIDEBAR_COLLAPSED_WIDTH = 0
# palette() in a stylesheet is resolved when the sheet is applied, so the sheet
# is applied again after every theme change (see set_theme).
SIDEBAR_STYLE = (
    "QListWidget#sidebar {{ outline: 0; background: palette(window); border: none; border-right: 1px solid {line}; }} "
    "QListWidget#sidebar::item {{ padding: 8px 14px; }} "
    "QListWidget#sidebar::item:selected {{ background: palette(highlight); color: palette(highlighted-text); }}"
)


class Sidebar(QListWidget):
    """The page list. A list given the focus with no line current makes its first line current by itself. Here that
    opens Search, and the focus can arrive in the middle of a page change (the Color Card and the Tutorial have no
    line), which left Search visible behind the new page. So focus alone never picks a line."""

    def focusInEvent(self, event):
        if self.currentRow() >= 0:
            super().focusInEvent(event)
        else:
            QAbstractScrollArea.focusInEvent(self, event)


class MainWindow(QMainWindow):
    def __init__(self, db_path, version="", admin_enabled=False, log_path=None):
        super().__init__()
        self.db_path = db_path
        self.version = version
        self.log_path = log_path
        self.setWindowTitle("ColorBench")
        self.resize(1280, 800)
        self.setMinimumSize(QSize(900, 600))

        self._hidden_key = None
        self.specs = pages_module.visible_pages(admin_enabled)
        self.pages = {}                 # key -> the page last shown under it
        self._brand_pages = {}          # (key, (medium, brand)) -> page
        self.context = AppContext(db_path, AppState(self._read_ignore_custom()), navigator=self.navigate)
        self.context.state.ignore_custom_colors_changed.connect(self._save_ignore_custom)

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.sidebar = Sidebar()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(SIDEBAR_WIDTH)
        self.sidebar.setFrameShape(QListWidget.Shape.NoFrame)
        self.sidebar.setIconSize(QSize(18, 18))
        for spec in self.specs:
            item = QListWidgetItem(spec.title)
            item.setData(Qt.ItemDataRole.UserRole, spec.key)
            self.sidebar.addItem(item)
        self.stack = QStackedWidget()
        # Paint the whole page area on every switch: without this, parts of the page left behind stayed on screen
        # under the new one (Wayland).
        self.stack.setAutoFillBackground(True)
        row.addWidget(self.sidebar)
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.status_label = QLabel()
        self.statusBar().addPermanentWidget(self.status_label)
        self._build_menus()

        self.sidebar.currentRowChanged.connect(self._on_row_changed)
        self._load_preferences()
        self.show_page("library")
        self.refresh_status()

    # ----- menus -------------------------------------------------------
    def _build_menus(self):
        bar = self.menuBar()
        file_menu = bar.addMenu("&File")
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        view = bar.addMenu("&View")
        self.toggle_sidebar_action = QAction("Show &sidebar", self, checkable=True)
        self.toggle_sidebar_action.setShortcut("Ctrl+B")
        self.toggle_sidebar_action.setChecked(True)
        self.toggle_sidebar_action.toggled.connect(self.set_sidebar_visible)
        view.addAction(self.toggle_sidebar_action)
        view.addSeparator()
        group = QActionGroup(self)
        self.theme_actions = {}
        for theme in THEMES:
            action = QAction(theme.capitalize(), self, checkable=True)
            action.triggered.connect(lambda _=False, t=theme: self.set_theme(t))
            group.addAction(action)
            view.addAction(action)
            self.theme_actions[theme] = action

        help_menu = bar.addMenu("&Help")
        tutorial = QAction("&Tutorial", self)
        tutorial.triggered.connect(lambda: self.navigate("tutorial"))
        help_menu.addAction(tutorial)
        welcome_action = QAction("&Welcome screen", self)
        welcome_action.triggered.connect(self.show_welcome)
        help_menu.addAction(welcome_action)
        about = QAction("&About ColorBench", self)
        about.triggered.connect(lambda: self.show_page("about"))
        help_menu.addAction(about)

    # ----- pages -------------------------------------------------------
    def keys(self):
        return [s.key for s in self.specs]

    def current_key(self):
        if self._hidden_key is not None:
            return self._hidden_key
        row = self.sidebar.currentRow()
        return self.specs[row].key if row >= 0 else None

    def show_hidden(self, key):
        """Show a page that is not in the sidebar (the Color Card): the sidebar keeps no selection."""
        spec = pages_module.HIDDEN_PAGES[key]
        self.sidebar.blockSignals(True)
        self.sidebar.setCurrentRow(-1)
        self.sidebar.blockSignals(False)
        self._hidden_key = key
        self._show_spec(spec)

    def show_page(self, key):
        if key not in self.keys():
            return False
        row = self.keys().index(key)
        self.sidebar.setCurrentRow(row)
        return True

    def navigate(self, key, number=None, id=None, **extra):
        """Show a page. With `number`, also select that color on it (Library);
        with `id`, ask the page to open that item (a Project, a saved shade set)
        if it knows how. Any other keyword arguments go to the page's receive() (e.g.
        Inspect hands Prediction a target_hex and a photo)."""
        if key == "welcome":
            self.show_welcome()
            return True
        if key in pages_module.HIDDEN_PAGES:
            self.show_hidden(key)
        elif not self.show_page(key):
            return False
        page = self.pages.get(key)
        if number is not None and hasattr(page, "show_color"):
            page.show_color(number)
        if id is not None and hasattr(page, "open_item"):
            page.open_item(id)
        if extra and hasattr(page, "receive"):
            page.receive(**extra)
        return True

    def _on_row_changed(self, row):
        if row < 0:
            return
        self._hidden_key = None
        spec = self.specs[row]
        if spec.key == "new_color":
            # "New Color" is an action on the Library, not a page of its own
            self.show_page("library")
            self.pages["library"].new_color()
            return
        self._show_spec(spec)

    def _show_spec(self, spec):
        if spec.key in PER_BRAND_PAGES:
            owner = (spec.key, self._working_context())
            page = self._brand_pages.get(owner)
        else:
            owner, page = None, self.pages.get(spec.key)
        if page is None:
            page = pages_module.build_page(spec, self.context)
            self.stack.addWidget(page)
            if owner:
                self._brand_pages[owner] = page
        self.pages[spec.key] = page
        self.stack.setCurrentWidget(page)
        self.setWindowTitle(f"{spec.title} - ColorBench")
        gamut.reload(self.context.db_path)      # the active screen may have changed since the last page
        page.refresh()        # last: a page may send the person elsewhere (Admin's notice, Cancel)

    # ----- the working context -------------------------------------------------
    def _working_context(self):
        try:
            with database.connection(self.db_path) as conn:
                return library.read_context(conn)
        except sqlite3.Error:
            return (None, None)

    def _read_ignore_custom(self):
        try:
            with database.connection(self.db_path) as conn:
                return core_settings.ignore_custom_colors(conn)
        except sqlite3.Error:
            return True

    def _save_ignore_custom(self, value):
        try:
            with database.connection(self.db_path) as conn:
                core_settings.set_ignore_custom_colors(conn, value)
        except sqlite3.Error:
            pass        # a failed remember must never stop the work

    # ----- the Welcome screen ------------------------------------------------
    def show_welcome(self):
        """Open the Welcome screen: the greeting and the full activity log. From Help, Settings, or (once per launch, when
        the setting is on) at start."""
        from colorbench.core import welcome as core_welcome
        from colorbench.qt.about_pages import WelcomeDialog
        with database.connection(self.db_path) as conn:
            entries = core_welcome.activity_entries(conn)
        dialog = WelcomeDialog(entries, on_dont_show=self._set_launch_welcome,
                               on_manual=self.open_manual, parent=self)
        self._run_dialog(dialog)
        dialog.deleteLater()

    def show_welcome_at_launch(self):
        """Called once, right after the window first appears."""
        from colorbench.core import welcome as core_welcome
        try:
            with database.connection(self.db_path) as conn:
                show = core_welcome.launch_welcome(conn)
        except sqlite3.Error:
            return False
        if show:
            self.show_welcome()
        return show

    def _set_launch_welcome(self, dont_show):
        try:
            with database.connection(self.db_path) as conn:
                core_settings.set_welcome_at_launch(conn, not dont_show)
        except sqlite3.Error:
            pass
        settings_page = self.pages.get("settings")
        if settings_page is not None:
            settings_page.refresh()

    # ----- the user manual -----------------------------------------------------
    def open_manual(self):
        """Make the PDF of MANUAL.md in the library's exports/ folder and open it in the system's PDF viewer."""
        from colorbench.qt import manual
        target = Path(self.db_path).parent / "exports" / manual.PDF_NAME
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            manual.build_pdf(target)
        except OSError as exc:
            problem = f"The manual could not be made into a PDF:\n{exc}"
        else:
            problem = None
        finally:
            QApplication.restoreOverrideCursor()
        if problem is None and not self._open_path(target):
            problem = f"No program opened the manual. It is saved here:\n{target}"
        if problem:
            self._warn("Manual", problem)
        return problem is None

    def _open_path(self, path):
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _warn(self, title, text):
        QMessageBox.warning(self, title, text)

    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    # ----- preferences (stored in the settings row, like the web version) ---
    def _read_settings_row(self):
        try:
            with database.connection(self.db_path) as conn:
                row = conn.execute("SELECT theme FROM settings WHERE id = 1").fetchone()
                return row["theme"] if row else None
        except sqlite3.Error:
            return None

    def _write_setting(self, column, value):
        assert column == "theme"
        try:
            with database.connection(self.db_path) as conn:
                conn.execute(f"UPDATE settings SET {column} = ? WHERE id = 1", (value,))
        except sqlite3.Error:
            pass

    def _load_preferences(self):
        theme = self._read_settings_row()
        self.set_theme(theme if theme in THEMES else "default", save=False)
        geometry = QSettings("ColorBench", "ColorBench").value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

    def set_theme(self, theme, save=True):
        theme = apply_theme(QApplication.instance(), theme)
        self.theme_actions[theme].setChecked(True)
        self.theme = theme
        line = panels.line_color(QApplication.instance().palette())
        self.setStyleSheet(panels.stylesheet(line))
        self.sidebar.setStyleSheet("")
        self.sidebar.setStyleSheet(SIDEBAR_STYLE.format(line=line))
        if save:
            self._write_setting("theme", theme)

    def set_sidebar_visible(self, visible):
        self.sidebar.setVisible(visible)         # for this run only

    # ----- status ------------------------------------------------------
    def refresh_status(self):
        try:
            with database.connection(self.db_path) as conn:
                n = conn.execute("SELECT COUNT(*) FROM colors").fetchone()[0]
            text = f"{n:,} colors"
        except sqlite3.Error as exc:
            text = f"database error: {exc}"
        self.status_label.setText(f"{text}   |   {self.db_path}")

    # ----- other launches ---------------------------------------------
    def bring_to_front(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        for page in set(self.pages.values()) | set(self._brand_pages.values()):
            if hasattr(page, "shutdown"):
                page.shutdown()
        QSettings("ColorBench", "ColorBench").setValue("window/geometry", self.saveGeometry())
        super().closeEvent(event)
