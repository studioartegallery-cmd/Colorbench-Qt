# rev 1.0
"""core.data_migration: copying an existing library into the data folder without touching the source."""
import hashlib
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from colorbench.core import data_migration as dm, paths
from fixture_db import fixture_db_path


def tree_hash(root):
    h = hashlib.sha256()
    for p in sorted(Path(root).rglob("*")):
        h.update(str(p.relative_to(root)).encode())
        if p.is_file():
            h.update(p.read_bytes())
            h.update(str(p.stat().st_mtime_ns).encode())
    return h.hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / "old"
        self.src.mkdir()
        shutil.copy2(fixture_db_path(), self.src / "colorbench.db")
        for name, files in (("photos", ["a.jpg", ".inspect_x.tif"]), ("cards", ["c.pdf"]), ("calibration", ["1-1.png"]),
                            ("backups", ["colorbench-x.db"]), ("logs", ["colorbench.log"])):
            (self.src / name).mkdir()
            for f in files:
                (self.src / name / f).write_bytes(b"data-" + f.encode())
        (self.src / "photos" / "sub").mkdir()
        (self.src / "photos" / "sub" / "deep.png").write_bytes(b"deep")
        self.dst = self.root / "new"


class CopyTests(Base):
    def test_the_database_and_the_picture_folders_are_copied(self):
        result = dm.copy_library(self.src, self.dst)
        self.assertEqual(result["colors"], 864)
        self.assertEqual(result["files"], 5, "photos x3 (including a subfolder), cards, calibration")
        with closing(sqlite3.connect(self.dst / "colorbench.db")) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM colors").fetchone()[0], 864)
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual((self.dst / "photos" / "a.jpg").read_bytes(), b"data-a.jpg")
        self.assertEqual((self.dst / "photos" / "sub" / "deep.png").read_bytes(), b"deep")
        self.assertTrue((self.dst / "photos" / ".inspect_x.tif").exists())
        self.assertTrue((self.dst / "cards" / "c.pdf").exists() and (self.dst / "calibration" / "1-1.png").exists())

    def test_backups_and_logs_stay_behind(self):
        dm.copy_library(self.src, self.dst)
        self.assertFalse((self.dst / "backups").exists() or (self.dst / "logs").exists())

    def test_the_source_is_not_changed_in_any_way(self):
        before = tree_hash(self.src)
        dm.copy_library(self.src, self.dst)
        self.assertEqual(tree_hash(self.src), before)
        self.assertFalse(list(self.src.glob("*-wal")) or list(self.src.glob("*-shm")) or list(self.src.glob("*-journal")))

    def test_a_read_only_source_can_still_be_copied(self):
        os.chmod(self.src / "colorbench.db", 0o444)
        os.chmod(self.src, 0o555)
        self.addCleanup(os.chmod, self.src, 0o755)
        try:
            dm.copy_library(self.src, self.dst)
        finally:
            os.chmod(self.src, 0o755)
        self.assertTrue(dm.library_in(self.dst))

    def test_a_database_that_is_open_elsewhere_is_copied_consistently(self):
        holder = sqlite3.connect(self.src / "colorbench.db")
        self.addCleanup(holder.close)
        holder.execute("BEGIN")
        holder.execute("SELECT COUNT(*) FROM colors").fetchone()
        dm.copy_library(self.src, self.dst)
        with closing(sqlite3.connect(self.dst / "colorbench.db")) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM colors").fetchone()[0], 864)


class RefusalTests(Base):
    def test_no_library_in_the_source(self):
        with self.assertRaisesRegex(dm.MigrationError, "no ColorBench library"):
            dm.copy_library(self.root / "empty", self.dst)
        self.assertFalse(self.dst.exists())

    def test_the_same_folder(self):
        with self.assertRaisesRegex(dm.MigrationError, "already there"):
            dm.copy_library(self.src, self.src)

    def test_a_destination_that_already_has_a_library_is_left_alone(self):
        self.dst.mkdir()
        (self.dst / "colorbench.db").write_bytes(b"precious")
        with self.assertRaisesRegex(dm.MigrationError, "already holds a library"):
            dm.copy_library(self.src, self.dst)
        self.assertEqual((self.dst / "colorbench.db").read_bytes(), b"precious")

    def test_a_failure_part_way_removes_what_was_written_and_leaves_the_source(self):
        before = tree_hash(self.src)
        with mock.patch.object(dm.shutil, "copytree", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(dm.MigrationError, "disk full"):
                dm.copy_library(self.src, self.dst)
        self.assertFalse((self.dst / "colorbench.db").exists())
        self.assertEqual(tree_hash(self.src), before)
        dm.copy_library(self.src, self.dst)                    # and it can be tried again
        self.assertTrue(dm.library_in(self.dst))

    def test_a_corrupt_source_is_refused(self):
        (self.src / "colorbench.db").write_bytes(b"this is not a database" * 100)
        with self.assertRaises(dm.MigrationError):
            dm.copy_library(self.src, self.dst)
        self.assertFalse(self.dst.exists(), "nothing is left behind")


class CandidateTests(Base):
    def test_the_program_folder_and_a_sibling_code_folder_are_offered(self):
        project = self.root / "Dev2"; project.mkdir()
        code = self.root / "Code"; code.mkdir()
        shutil.copy2(self.src / "colorbench.db", code / "colorbench.db")
        shutil.copy2(self.src / "colorbench.db", project / "colorbench.db")
        found = dm.candidate_sources(project, self.root / "data")
        self.assertEqual(found, [project.resolve(), code.resolve()])

    def test_the_destination_itself_and_empty_folders_are_not_offered(self):
        project = self.root / "Dev2"; project.mkdir()
        self.assertEqual(dm.candidate_sources(project, self.root / "data"), [])
        shutil.copy2(self.src / "colorbench.db", project / "colorbench.db")
        self.assertEqual(dm.candidate_sources(project, project), [])


if __name__ == "__main__":
    unittest.main()
