# rev 1.0
"""colorbench/core/logs.py -- the one rotating log file for diagnostics (Qt migration step 5)."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_MAX_BYTES = 1_000_000
LOG_BACKUP_COUNT = 5


def configure_logging(logs_dir):
    """Send application logging to <logs_dir>/colorbench.log (rotating). Returns the log file path."""
    destination_dir = Path(logs_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    root_logger = logging.getLogger()
    for existing in list(root_logger.handlers):
        if getattr(existing, "_colorbench_file_handler", False):
            root_logger.removeHandler(existing)
            existing.close()
    handler = RotatingFileHandler(destination_dir / "colorbench.log", maxBytes=LOG_MAX_BYTES,
                                  backupCount=LOG_BACKUP_COUNT, encoding="utf-8")
    handler._colorbench_file_handler = True
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root_logger.addHandler(handler)
    if root_logger.level > logging.INFO:
        root_logger.setLevel(logging.INFO)
    return handler.baseFilename
