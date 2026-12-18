# rev 1.0
"""Tests for colorbench/core/backups.py (no Flask, explicit paths)."""
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import backups


def _make_db(path):
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
        conn.execute("INSERT INTO t (v) VALUES ('original')")
        conn.commit()


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "colorbench.db"
        self.dir = self.root / "backups"
        _make_db(self.db)

    def _names(self):
        return [b["name"] for b in backups.list_backups(self.dir)]

    def test_missing_or_empty_database_returns_none(self):
        self.assertIsNone(backups.create_backup(self.root / "nope.db", self.dir))
        empty = self.root / "empty.db"
        empty.touch()
        self.assertIsNone(backups.create_backup(empty, self.dir))

    def test_backup_is_verified_and_readable(self):
        path = backups.create_backup(self.db, self.dir, "manual")
        self.assertEqual(backups.database_integrity(path), "ok")
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute("SELECT v FROM t").fetchone()[0], "original")

    def test_reason_is_sanitized_in_the_file_name(self):
        path = backups.create_backup(self.db, self.dir, "../Evil Reason!!")
        self.assertEqual(path.parent, self.dir)
        self.assertEqual(backups.backup_reason(path), "evil-reason")

    def test_routine_retention_limit(self):
        for _ in range(6):
            backups.create_backup(self.db, self.dir, "startup", retention=3)
        self.assertEqual(len(self._names()), 3)

    def test_startup_backups_cannot_evict_protected_safety_copies(self):
        """The reported bug: ~10 launches used to push out admin safety copies."""
        for op in ("admin-renumber", "admin-delete-range"):
            backups.create_backup(self.db, self.dir, op, retention=3)
        for _ in range(12):
            backups.create_backup(self.db, self.dir, "startup", retention=3)
        listing = backups.list_backups(self.dir)
        protected = [b for b in listing if b["protected"]]
        self.assertEqual(len(protected), 2)
        self.assertEqual(len(listing) - len(protected), 3)

    def test_protected_retention_limit(self):
        for _ in range(5):
            backups.create_backup(self.db, self.dir, "admin-test", protected_retention=2)
        self.assertEqual(len(self._names()), 2)

    def test_pre_restore_is_protected(self):
        path = backups.create_backup(self.db, self.dir, "pre-restore")
        self.assertTrue(backups.is_protected(path))
        self.assertFalse(backups.is_protected(backups.create_backup(self.db, self.dir, "startup")))

    def test_prune_removes_oldest_first(self):
        first = backups.create_backup(self.db, self.dir, "startup", retention=2)
        time.sleep(0.01)
        second = backups.create_backup(self.db, self.dir, "startup", retention=2)
        time.sleep(0.01)
        third = backups.create_backup(self.db, self.dir, "startup", retention=2)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists() and third.exists())

    def test_restore_round_trip_keeps_a_safety_copy(self):
        backup = backups.create_backup(self.db, self.dir, "manual")
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE t SET v = 'changed'")
            conn.commit()
        safety = backups.restore_backup(self.db, self.dir, backup.name)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT v FROM t").fetchone()[0], "original")
        with closing(sqlite3.connect(safety)) as conn:
            self.assertEqual(conn.execute("SELECT v FROM t").fetchone()[0], "changed")
        self.assertTrue(backups.is_protected(safety))

    def test_restore_rejects_paths_outside_the_backup_folder(self):
        backups.create_backup(self.db, self.dir, "manual")
        for bad in ("../colorbench.db", "", None, "missing.db", "/etc/passwd"):
            with self.assertRaises(ValueError):
                backups.restore_backup(self.db, self.dir, bad)

    def test_restore_rejects_a_corrupt_backup(self):
        self.dir.mkdir()
        bad = self.dir / "colorbench-2026-01-01_00-00-00_000001-manual.db"
        bad.write_bytes(b"this is not a database" * 100)
        with self.assertRaises((ValueError, sqlite3.DatabaseError)):
            backups.restore_backup(self.db, self.dir, bad.name)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT v FROM t").fetchone()[0], "original")


if __name__ == "__main__":
    unittest.main()
