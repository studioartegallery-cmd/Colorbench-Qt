# rev 1.0
import sqlite3
import tempfile
import unittest
from pathlib import Path

from colorbench.core import database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "t.db"
        with database.connection(self.path) as conn:
            conn.execute("CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT)")
            conn.execute("CREATE TABLE b (id INTEGER PRIMARY KEY, a_id INTEGER REFERENCES a(id))")

    def test_settings(self):
        conn = database.connect(self.path)
        try:
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], database.BUSY_TIMEOUT_MS)
            conn.execute("INSERT INTO a (v) VALUES ('x')")
            self.assertEqual(conn.execute("SELECT v FROM a").fetchone()["v"], "x")
        finally:
            conn.close()

    def test_commits_on_success_and_closes(self):
        with database.connection(self.path) as conn:
            conn.execute("INSERT INTO a (v) VALUES ('kept')")
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")
        with database.connection(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM a").fetchone()[0], 1)

    def test_rolls_back_and_closes_on_error(self):
        with self.assertRaises(RuntimeError):
            with database.connection(self.path) as conn:
                conn.execute("INSERT INTO a (v) VALUES ('lost')")
                raise RuntimeError("boom")
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")
        with database.connection(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM a").fetchone()[0], 0)

    def test_constraint_error_leaves_nothing_half_written(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with database.connection(self.path) as conn:
                conn.execute("INSERT INTO a (v) VALUES ('ok')")
                conn.execute("INSERT INTO b (a_id) VALUES (999)")
        with database.connection(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM a").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
