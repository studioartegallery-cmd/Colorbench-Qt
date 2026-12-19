# rev 1.1
"""colorbench.core.about and colorbench.core.welcome (Qt migration step 4r)."""
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import about, database, welcome
from colorbench.core.version import APP_VERSION
from fixture_db import fixture_db_path


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def test_the_revision_is_read_from_the_first_line_or_after_a_shebang(self):
        self.assertEqual(about.read_revision(self.write("a.py", "# rev 4.7\nx")), "4.7")
        self.assertEqual(about.read_revision(self.write("b.sh", "#!/bin/sh\n# rev 2\n")), "2")
        self.assertEqual(about.read_revision(self.write("c.py", "# Rev 1.10 (2026)\n")), "1.10")
        self.assertEqual(about.read_revision(self.write("d.py", "import os\n# rev 9\n")), "?")
        self.assertEqual(about.read_revision(self.write("e.py", "")), "?")
        self.assertEqual(about.read_revision(self.root / "missing.py"), "?")
        self.assertEqual(about.read_revision(self.write("f.sh", "#!/bin/sh\nno revision\n")), "?")

    def test_the_tracked_files_are_the_programs_own(self):
        for name in ("b.py", "a.py", "run.sh", "colorbench/core/x.py", "colorbench/__init__.py", "colorbench/core/__pycache__/y.py",
                     "import_golden_lines.py", "notes.txt", "tests/test_z.py", "static/x.js"):
            self.write(name, "# rev 1.0\n")
        names = [n for n, _ in about.tracked_sources(self.root)]
        self.assertEqual(names, ["a.py", "b.py", "colorbench/__init__.py", "colorbench/core/x.py", "import_golden_lines.py", "run.sh"])

    def test_file_revisions_pairs_each_with_its_revision(self):
        self.write("a.py", "# rev 3.1\n"); self.write("b.py", "nothing\n")
        self.assertEqual(about.file_revisions(self.root), [{"file": "a.py", "revision": "3.1"}, {"file": "b.py", "revision": "?"}])

    def test_the_real_tree_is_fully_revisioned(self):
        root = Path(__file__).resolve().parents[1]
        missing = [r["file"] for r in about.file_revisions(root) if r["revision"] == "?"]
        self.assertEqual(missing, [], "every program file carries a rev header")


class DependencyTests(unittest.TestCase):
    def test_the_list_names_what_the_program_uses_and_has_no_flask(self):
        deps = {d["name"]: d["version"] for d in about.dependency_versions()}
        for name in ("Python", "PySide6 (Qt)", "Pillow", "ReportLab", "Mixbox", "NumPy", "Colour Science", "SciPy", "SQLite"):
            self.assertIn(name, deps)
            self.assertNotEqual(deps[name], "unknown", name)
        self.assertNotIn("Flask", deps)

    def test_a_missing_package_is_unknown_not_a_guess(self):
        from unittest import mock
        with mock.patch.object(about, "_pkg_version", return_value=None):
            deps = {d["name"]: d["version"] for d in about.dependency_versions()}
        self.assertEqual(deps["Pillow"], "unknown")
        self.assertNotEqual(deps["Python"], "unknown")

    def test_summary(self):
        s = about.summary(Path(__file__).resolve().parents[1])
        self.assertEqual(s["version"], APP_VERSION)
        self.assertTrue(s["revisions"] and s["dependencies"])


class WelcomeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def test_no_log_means_none(self):
        self.sql("DELETE FROM activity_log")
        with database.connection(self.db) as conn:
            self.assertIsNone(welcome.activity_entries(conn))

    def test_entries_are_newest_first_with_a_space_in_the_time(self):
        self.sql("DELETE FROM activity_log")
        for et, label, at in (("color_added", "A", "2026-01-01T09:00:00"), ("mix_saved", "B", "2026-01-03T09:00:00"),
                              ("card_created", "C", "2026-01-02T09:00:00")):
            self.sql("INSERT INTO activity_log (event_type, label, created_at) VALUES (?, ?, ?)", et, label, at)
        with database.connection(self.db) as conn:
            entries = welcome.activity_entries(conn)
        self.assertEqual([e["label"] for e in entries], ["B", "C", "A"])
        self.assertEqual(entries[0], {"event_type": "mix_saved", "label": "B", "at": "2026-01-03 09:00:00"})

    def test_every_logged_event_kind_has_a_name(self):
        import re
        root = Path(__file__).resolve().parents[1]
        kinds = set()
        for path in (root / "colorbench").rglob("*.py"):
            kinds |= set(re.findall(r'log_activity\(\s*conn,\s*"([a-z_]+)"', path.read_text()))
        self.assertTrue(kinds)
        self.assertEqual(kinds - set(welcome.CATEGORY_NAMES), set())

    def test_launch_shows_only_when_the_setting_is_on_and_records_the_time(self):
        self.sql("UPDATE settings SET welcome_at_launch = 0, last_launch_at = NULL")
        with database.connection(self.db) as conn:
            self.assertFalse(welcome.launch_welcome(conn))
        self.assertIsNone(self.sql("SELECT last_launch_at FROM settings")[0][0])
        self.sql("UPDATE settings SET welcome_at_launch = 1")
        with database.connection(self.db) as conn:
            self.assertTrue(welcome.launch_welcome(conn))
        self.assertRegex(self.sql("SELECT last_launch_at FROM settings")[0][0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")


if __name__ == "__main__":
    unittest.main()
