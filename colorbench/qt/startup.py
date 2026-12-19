# rev 1.2
"""
colorbench/qt/startup.py

What happens before the window: logging, schema/migration check (with a safety backup), stale temp-file sweep and
activity-log pruning. Runs only after the single-instance lock is held (see single_instance.py).
"""

import logging

from colorbench.core import database, housekeeping, logs, new_library, paths, schema, version

logger = logging.getLogger(__name__)


def prepare(data_dir):
    """Open (and if needed create or upgrade) the library in `data_dir`. Returns (db_path, log_path)."""
    data_dir = paths.Path(data_dir)
    paths.ensure_folders(data_dir)
    log_path = logs.configure_logging(paths.folder(data_dir, "logs"))
    logger.info("ColorBench (Qt) starting; version %s; admin tools: %s", version.APP_VERSION, version.DEBUG_MODE)
    db_path = paths.db_path(data_dir)
    if db_path.exists():
        schema.init_db(db_path, paths.folder(data_dir, "backups"))
    else:
        new_library.create(db_path)
    housekeeping.sweep_app_folders(paths.folder(data_dir, "photos"), paths.folder(data_dir, "calibration"),
                                   paths.folder(data_dir, "backups"))
    with database.connection(db_path) as conn:
        housekeeping.prune_activity_log(conn)
    return db_path, log_path
