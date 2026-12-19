# rev 1.0
"""A brand-new library holds every included catalog; an existing one is left alone."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import paths, schema
from colorbench.qt import startup


class NewLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "lib"
        self.db = paths.db_path(self.dir)

    def sql(self, q):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(q).fetchall()

    def test_the_first_start_loads_every_catalog_ready_to_use(self):
        startup.prepare(self.dir)
        self.assertEqual(self.sql("SELECT COUNT(*), COUNT(DISTINCT brand) FROM colors"), [(864, 12)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE in_brand_library IS NOT 1"), [(0,)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM projects"), [(0,)])
        self.assertEqual(list(self.dir.glob("*.new*")), [])
        startup.prepare(self.dir)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors"), [(864,)], "a second start adds nothing")

    def test_an_existing_library_gets_no_catalogs_added(self):
        paths.ensure_folders(self.dir)
        schema.init_db(self.db, self.dir / "backups")
        startup.prepare(self.dir)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors"), [(128,)])

    def test_what_an_interrupted_first_start_left_is_replaced(self):
        paths.ensure_folders(self.dir)
        self.db.with_name(self.db.name + ".new").write_bytes(b"half written")
        startup.prepare(self.dir)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors"), [(864,)])


if __name__ == "__main__":
    unittest.main()
