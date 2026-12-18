# rev 1.4
"""
colorbench/qt/main.py

Entry point of the Qt version:  python -m colorbench.qt

Order matters and is the point of step 3: (1) take the single-instance lock
(a second launch just raises the first window), (2) only then touch the
database (migrations, backups, cleanup), (3) show the window. The Flask
version did (2) before discovering that it was a second instance.
"""

import sys
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from colorbench.core import data_migration, paths, version
from colorbench.qt.single_instance import SingleInstance

# The menu entry packaging/linux/install.sh writes is <DESKTOP_ID>.desktop; the window manager uses this name to
# group the window under that entry (and its icon and Stop action).
DESKTOP_ID = "colorbench-qt"
ICON_PATH = paths.PROJECT_DIR / "static" / "img" / "colorbench-mark.svg"
DATA_DIR = paths.data_root()          # the library and its files


def make_application(argv):
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("ColorBench")
    app.setOrganizationName("ColorBench")
    app.setDesktopFileName(DESKTOP_ID)
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    return app


def stop_application(app):
    """Close every window (the window saves what it remembers when it closes), then leave."""
    app.closeAllWindows()
    app.quit()


def stop_running():
    """`colorbench --stop`: ask the running ColorBench to close itself. 0 if one did, 1 if none answered."""
    instance = SingleInstance(DATA_DIR)
    if instance.request_quit():
        return 0
    print("ColorBench is not running.", file=sys.stderr)
    return 1


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    app = make_application(argv)

    if "--stop" in argv[1:]:                       # what "Stop ColorBench" in the launcher menu runs
        return stop_running()

    DATA_DIR.mkdir(parents=True, exist_ok=True)       # the lock file lives here, before anything else exists
    instance = SingleInstance(DATA_DIR)
    if not instance.acquire():
        if instance.notify_existing():
            return 0
        holder = instance.holder()
        pid = f" (process {holder[0]})" if holder else ""
        QMessageBox.warning(
            None, "ColorBench is already running",
            f"Another ColorBench{pid} is using this library but did not answer.\n\n"
            "Close it first, or end that process, then start ColorBench again.")
        return 1

    try:
        from colorbench.qt import first_run, startup
        from colorbench.qt.mainwindow import MainWindow

        if not paths.db_path(DATA_DIR).exists():
            proceed, source = first_run.ask(data_migration.candidate_sources(paths.PROJECT_DIR, DATA_DIR), DATA_DIR)
            if not proceed:
                instance.release()
                return 0
            if source is not None:
                data_migration.copy_library(source, DATA_DIR)
        db_path, log_path = startup.prepare(DATA_DIR)
        window = MainWindow(db_path, version=version.APP_VERSION, admin_enabled=version.DEBUG_MODE, log_path=log_path)
    except Exception:
        QMessageBox.critical(None, "ColorBench could not start",
                             "The library could not be opened.\n\n" + traceback.format_exc(limit=3))
        instance.release()
        return 1

    instance.listen(window.bring_to_front, lambda: QTimer.singleShot(0, lambda: stop_application(app)))
    window.show()
    QTimer.singleShot(0, window.show_welcome_at_launch)    # once per launch, when the setting is on
    code = app.exec()
    instance.release()
    return code


if __name__ == "__main__":
    sys.exit(main())
