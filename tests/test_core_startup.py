# rev 1.0
"""Startup, logging, migrations and data safety (these began life as the Flask smoke tests): the library in a copy
survives startup, an old integer-numbered database migrates after an automatic backup, the legacy StudioArte colors
become a real project, the log rotates, and Admin stays off unless asked for."""
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from colorbench.core import backups, logs, paths, schema
from fixture_db import fixture_db_path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def ensure_project_fixture(database_path):
    """Make a copied database independent of the user's current projects."""
    with closing(sqlite3.connect(database_path)) as conn:
        brand = conn.execute("SELECT COALESCE(brand, 'Test Brand') FROM colors LIMIT 1").fetchone()[0]
        if conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0:
            conn.execute("INSERT INTO projects(name,brand,created_at) VALUES ('Fixture Project',?,datetime('now'))", (brand,))
        conn.commit()


class StartupTests(unittest.TestCase):
    def test_the_rotating_application_log_records_messages(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(logs, "LOG_MAX_BYTES", 180):
                logs.configure_logging(temp_dir)
                for index in range(12):
                    logging.getLogger("colorbench.test").info("rotation test message %s %s", index, "x" * 50)
                for handler in logging.getLogger().handlers:
                    handler.flush()
            self.assertTrue((Path(temp_dir) / "colorbench.log").is_file())
            self.assertTrue((Path(temp_dir) / "colorbench.log.1").is_file())
            combined = "".join(p.read_text() for p in Path(temp_dir).glob("colorbench.log*"))
            self.assertIn("rotation test message", combined)
            for handler in list(logging.getLogger().handlers):
                if getattr(handler, "_colorbench_file_handler", False):
                    logging.getLogger().removeHandler(handler)
                    handler.close()

    def test_configuring_the_log_twice_does_not_stack_handlers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            logs.configure_logging(temp_dir); logs.configure_logging(temp_dir)
            ours = [h for h in logging.getLogger().handlers if getattr(h, "_colorbench_file_handler", False)]
            self.assertEqual(len(ours), 1)
            for h in ours:
                logging.getLogger().removeHandler(h); h.close()

    def test_admin_is_off_by_default_and_opt_in_with_the_environment(self):
        script = "from colorbench.core import version; print(version.DEBUG_MODE)"
        env = os.environ.copy(); env.pop("COLORBENCH_DEBUG", None)
        run = lambda e: subprocess.run([sys.executable, "-c", script], cwd=PROJECT_ROOT, env=e, check=True,
                                       capture_output=True, text=True).stdout.strip()
        self.assertEqual(run(env), "False")
        self.assertEqual(run({**env, "COLORBENCH_DEBUG": "1"}), "True")
        self.assertEqual(run({**env, "COLORBENCH_DEBUG": "yes"}), "False", "only the documented value turns it on")

    def test_the_data_folder_can_be_chosen_with_the_environment(self):
        with mock.patch.dict(os.environ, {"COLORBENCH_DATA": "/tmp/somewhere"}):
            self.assertEqual(paths.data_root(), Path("/tmp/somewhere"))
        env = {k: v for k, v in os.environ.items() if k not in ("COLORBENCH_DATA", "XDG_DATA_HOME")}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(paths.data_root(), Path.home() / ".local" / "share" / "colorbench")
        with mock.patch.dict(os.environ, {**env, "XDG_DATA_HOME": "/srv/data"}, clear=True):
            self.assertEqual(paths.data_root(), Path("/srv/data/colorbench"))
        with mock.patch.dict(os.environ, {**env, "XDG_DATA_HOME": "relative/dir"}, clear=True):
            self.assertEqual(paths.data_root(), Path.home() / ".local" / "share" / "colorbench", "a relative XDG path is ignored")

    def test_the_data_folders_are_created_next_to_the_database(self):
        with tempfile.TemporaryDirectory() as d:
            paths.ensure_folders(Path(d) / "lib")
            self.assertEqual(sorted(p.name for p in (Path(d) / "lib").iterdir()), sorted(paths.FOLDERS))
            paths.ensure_folders(Path(d) / "lib")            # safe to repeat


class DatabaseSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.db = self.root / "colorbench.db"
        self.backups_dir = self.root / "backups"
        shutil.copy2(fixture_db_path(), self.db)
        ensure_project_fixture(self.db)

    def counts(self, path):
        with closing(sqlite3.connect(path)) as conn:
            return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("colors", "recipes", "projects")}

    def test_the_current_database_survives_startup_in_a_copy(self):
        before = self.counts(self.db)
        schema.init_db(self.db, self.backups_dir)
        self.assertEqual(self.counts(self.db), before)
        with closing(sqlite3.connect(self.db)) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue({"colors", "recipes", "projects", "project_colors", "settings"} <= tables)
        self.assertEqual(len(list(self.backups_dir.glob("colorbench-*-startup.db"))), 1)
        self.assertTrue(all((self.root / f).is_dir() for f in paths.FOLDERS))

    def test_starting_twice_adds_a_second_safety_backup_and_changes_nothing(self):
        schema.init_db(self.db, self.backups_dir)
        first = self.counts(self.db)
        schema.init_db(self.db, self.backups_dir)
        self.assertEqual(self.counts(self.db), first)
        self.assertGreaterEqual(len(list(self.backups_dir.glob("colorbench-*-startup.db"))), 1)

    def test_a_brand_new_library_gets_the_golden_catalog(self):
        fresh = self.root / "fresh"
        db = paths.db_path(fresh)
        paths.ensure_folders(fresh)
        schema.init_db(db, fresh / "backups")
        with closing(sqlite3.connect(db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM colors").fetchone()[0], 128)
            self.assertEqual(conn.execute("SELECT DISTINCT brand FROM colors").fetchall(), [("Golden Heavy Body",)])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0], 1)

    def test_an_old_integer_schema_migrates_after_an_automatic_backup(self):
        self.db.unlink()
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("""CREATE TABLE colors (number INTEGER PRIMARY KEY AUTOINCREMENT,
                            name TEXT NOT NULL, brand TEXT, family TEXT, hex_value TEXT NOT NULL)""")
            conn.execute("INSERT INTO colors (name, brand, family, hex_value) VALUES ('Legacy test color', 'Legacy Brand', 'neutral', '#445566')")
            conn.execute("""CREATE TABLE recipes (id INTEGER PRIMARY KEY AUTOINCREMENT, color_number INTEGER NOT NULL,
                            created_at TEXT, ingredients_json TEXT NOT NULL, verification_state TEXT, photo_filename TEXT,
                            measured_hex TEXT, verified_at TEXT)""")
            conn.execute("INSERT INTO recipes (color_number, ingredients_json) VALUES (1, '[]')")
            conn.execute("""CREATE TABLE card_exports (color_number INTEGER PRIMARY KEY, revision INTEGER NOT NULL,
                            name_snapshot TEXT, hex_snapshot TEXT, ingredients_snapshot TEXT, verification_state_snapshot TEXT,
                            measured_hex_snapshot TEXT, filename TEXT, exported_at TEXT)""")
            conn.execute("INSERT INTO card_exports (color_number, revision) VALUES (1, 1)")
            conn.execute("""CREATE TABLE settings (id INTEGER PRIMARY KEY CHECK (id = 1), default_brand TEXT,
                            slot1_pct REAL, slot2_pct REAL, slot3_pct REAL, slot4_pct REAL, slot5_pct REAL)""")
            conn.execute("INSERT INTO settings VALUES (1, 'Legacy User', 20, 20, 20, 20, 20)")
            conn.commit()
        schema.init_db(self.db, self.backups_dir)
        made = list(self.backups_dir.glob("colorbench-*-startup.db"))
        self.assertEqual(len(made), 1)
        with closing(sqlite3.connect(made[0])) as conn:
            old_type = next(r[2] for r in conn.execute("PRAGMA table_info(colors)") if r[1] == "number")
            self.assertEqual(old_type.upper(), "INTEGER", "the backup is the database as it was")
        with closing(sqlite3.connect(self.db)) as conn:
            new_type = next(r[2] for r in conn.execute("PRAGMA table_info(colors)") if r[1] == "number")
            row = conn.execute("SELECT number, name FROM colors WHERE name = 'Legacy test color'").fetchone()
            self.assertEqual(new_type.upper(), "TEXT")
            self.assertRegex(row[0], r"^\d+-\d+$")
            self.assertEqual(conn.execute("SELECT color_number FROM recipes").fetchone()[0], row[0])
            self.assertEqual(conn.execute("SELECT color_number FROM card_exports").fetchone()[0], row[0])
            self.assertEqual(conn.execute("SELECT username FROM settings WHERE id = 1").fetchone()[0], "Legacy User")
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_a_legacy_studioarte_color_migrates_to_a_real_project(self):
        number = "0-999"
        with closing(sqlite3.connect(self.db)) as conn:
            context = conn.execute("SELECT brand FROM projects ORDER BY id LIMIT 1").fetchone()[0]
            conn.execute("INSERT INTO colors (number, name, brand, family, hex_value, mix_brand_context) "
                         "VALUES (?, 'Legacy StudioArte test', 'StudioArte', 'neutral', '#667788', ?)", (number, context))
            conn.commit()
        schema.init_db(self.db, self.backups_dir)
        with closing(sqlite3.connect(self.db)) as conn:
            color = conn.execute("SELECT brand, is_custom_mix, in_brand_library FROM colors WHERE number = ?", (number,)).fetchone()
            project = conn.execute("SELECT id FROM projects WHERE name = 'StudioArte' AND brand = ?", (context,)).fetchone()
            membership = conn.execute("SELECT 1 FROM project_colors WHERE project_id = ? AND color_number = ?",
                                      (project[0], number)).fetchone()
        self.assertEqual(color, (context, 1, 1))
        self.assertIsNotNone(membership)

    def test_backup_restore_round_trip_preserves_a_safety_copy(self):
        with closing(sqlite3.connect(self.db)) as conn:
            original = conn.execute("SELECT name FROM projects ORDER BY id LIMIT 1").fetchone()[0]
        backup = backups.create_backup(self.db, self.backups_dir, "manual")
        self.assertEqual(backups.database_integrity(backup), "ok")
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE projects SET name = 'Changed after backup' WHERE id = (SELECT MIN(id) FROM projects)")
            conn.commit()
        safety = backups.restore_backup(self.db, self.backups_dir, backup.name)
        self.assertIsNotNone(safety)
        self.assertEqual(backups.database_integrity(safety), "ok")
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT name FROM projects ORDER BY id LIMIT 1").fetchone()[0], original)

    def test_backup_retention_and_restore_path_validation(self):
        for _ in range(5):
            backups.create_backup(self.db, self.backups_dir, "retention-test", retention=3)
        self.assertEqual(len(backups.list_backups(self.backups_dir)), 3)
        with self.assertRaises(ValueError):
            backups.restore_backup(self.db, self.backups_dir, "../colorbench.db")


if __name__ == "__main__":
    unittest.main()
