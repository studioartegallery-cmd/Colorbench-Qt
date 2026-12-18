# rev 1.3
"""State shared by pages for the lifetime of the app.

AppContext is what every page factory receives: where the database is and the
shared AppState. Pages never import each other; they talk through these.
"""

from dataclasses import dataclass
from typing import Callable, Optional
from pathlib import Path

from PySide6.QtCore import QObject, Signal


class AppState(QObject):
    """Working-context flags that several pages read and one page may change."""

    ignore_custom_colors_changed = Signal(bool)

    def __init__(self, ignore_custom_colors=True):
        super().__init__()
        # Custom mixes and extracted colors are left out of searches until the
        # person opts in. The main window loads and saves the choice.
        self._ignore_custom_colors = bool(ignore_custom_colors)
        # The Compare picker's Brand filter: None until Compare is first opened this launch (then it
        # starts at the working Brand), after which it stays wherever it was left. Not persisted.
        self.compare_brand = None

    @property
    def ignore_custom_colors(self):
        return self._ignore_custom_colors

    @ignore_custom_colors.setter
    def ignore_custom_colors(self, value):
        value = bool(value)
        if value != self._ignore_custom_colors:
            self._ignore_custom_colors = value
            self.ignore_custom_colors_changed.emit(value)


@dataclass
class AppContext:
    db_path: Path
    state: AppState
    # navigator(page_key, **details): lets one page send you to another
    # (e.g. "Show in Library"). Set by the main window; None when a page is
    # used on its own.
    navigator: Optional[Callable] = None
