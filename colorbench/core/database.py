# rev 1.0
"""
colorbench/core/database.py

Qt migration step 2f. One place that knows how ColorBench opens its SQLite
database, with no Flask and no Qt in it.

connect(path)      a raw connection: rows as sqlite3.Row, foreign keys on,
                   and a 5 s wait instead of an instant "database is locked".
connection(path)   the same as a context manager that ALWAYS closes: it
                   commits when the block finishes and rolls back when it
                   raises, so a failed save never leaves a half-written
                   transaction (or an open file) behind.

Everything built on core uses identical settings.
"""

import contextlib
import sqlite3

BUSY_TIMEOUT_MS = 5000


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return conn


@contextlib.contextmanager
def connection(path):
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
