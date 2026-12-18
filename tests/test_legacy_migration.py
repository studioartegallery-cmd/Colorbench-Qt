# rev 1.0
"""Qt migration step 2f: upgrading an old-format database (colors.number
still INTEGER) must not lose rows from tables that point at colors."""
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from colorbench.core import colors as core_colors, database, renumber, schema, settings as core_settings
from fixture_db import fixture_db_path


def build_legacy_db(dest):
    """Fixture DB rewritten the way the very first versions stored it:
    colors.number INTEGER, every reference to it a plain integer."""
    shutil.copy2(fixture_db_path(), dest)
    with closing(sqlite3.connect(dest)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = OFF")
        old_numbers = [r[0] for r in conn.execute("SELECT number FROM colors ORDER BY rowid")]
        mapping = {n: i + 1 for i, n in enumerate(old_numbers)}
        cols = conn.execute("PRAGMA table_info(colors)").fetchall()
        defs = []
        for c in cols:
            if c["name"] == "number":
                defs.append("number INTEGER PRIMARY KEY")
            else:
                defs.append(f'{c["name"]} {c["type"]}' + (" NOT NULL" if c["notnull"] else ""))
        names = [c["name"] for c in cols]
        select = ", ".join("ROW_NUMBER() OVER (ORDER BY rowid)" if n == "number" else n for n in names)
        conn.execute(f"CREATE TABLE colors_old ({', '.join(defs)})")
        conn.execute(f"INSERT INTO colors_old ({', '.join(names)}) SELECT {select} FROM colors")
        conn.execute("DROP TABLE colors")
        conn.execute("ALTER TABLE colors_old RENAME TO colors")
        for table, col in renumber.MAPPING_TARGETS[1:]:
            for old, new in mapping.items():
                conn.execute(f"UPDATE {table} SET {col} = ? WHERE {col} = ?", (new, old))
        conn.commit()
    return mapping


class LegacyMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "colorbench.db"
        self.mapping = build_legacy_db(self.db)
        schema.use_database(self.db)

    def _counts(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("colors", "recipes", "card_exports", "project_colors", "projects")}

    def test_rows_pointing_at_colors_survive_the_number_format_migration(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("INSERT INTO projects (name, brand) VALUES ('Legacy project', 'Liquitex Basics Acrylic')")
            pid = conn.execute("SELECT id FROM projects").fetchone()[0]
            conn.execute("INSERT INTO project_colors (project_id, color_number) VALUES (?, ?)", (pid, 3))
            conn.execute("INSERT INTO project_colors (project_id, color_number) VALUES (?, ?)", (pid, 4))
            conn.commit()
        before = self._counts()
        self.assertEqual(before["project_colors"], 2)
        schema.migrate_db()
        after = self._counts()
        self.assertEqual(after, before)
        with closing(sqlite3.connect(self.db)) as conn:
            kinds = {r[0] for r in conn.execute("SELECT typeof(number) FROM colors")}
            self.assertEqual(kinds, {"text"})
            numbers = [r[0] for r in conn.execute("SELECT color_number FROM project_colors ORDER BY color_number")]
            self.assertTrue(all("-" in str(n) for n in numbers), numbers)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_foreign_keys_are_back_on_for_later_connections(self):
        schema.migrate_db()
        conn = schema.connect()
        try:
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        finally:
            conn.close()


class MediumRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "colorbench.db"
        shutil.copy2(fixture_db_path(), self.db)
        schema.use_database(self.db)

    def _mediums(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return {r[0] for r in conn.execute("SELECT name FROM mediums")}

    def test_every_medium_in_use_is_registered(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("DELETE FROM mediums WHERE name = 'Watercolor'")
            conn.commit()
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM colors WHERE medium='Watercolor'").fetchone()[0], 0)
        schema.init_mediums()
        self.assertIn("Watercolor", self._mediums())
        with database.connection(self.db) as conn:
            self.assertIn("Watercolor", {m["name"] for m in core_settings.mediums(conn)})

    def test_the_fixture_library_registers_watercolor_after_import(self):
        self.assertIn("Watercolor", self._mediums())

    def test_init_mediums_does_not_invent_blank_or_null_mediums(self):
        schema.init_mediums()
        names = self._mediums()
        self.assertNotIn("", names)
        self.assertNotIn(None, names)


class NumberRaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "colorbench.db"
        shutil.copy2(fixture_db_path(), self.db)
        schema.use_database(self.db)

    def _row(self, name, brand="Liquitex Basics Acrylic"):
        return {"name": name, "brand": brand, "family": "blues", "hex_value": "#123456"}

    def test_named_brand_inserts_already_serialize_on_the_write_lock(self):
        """register_brand() writes before the number is read, so a second
        connection waits instead of racing (and a short timeout is an honest
        'database is locked', never a duplicate number)."""
        conn = schema.connect()
        core_colors.next_color_number(conn, "Liquitex Basics Acrylic")
        other = sqlite3.connect(self.db, timeout=0.1)
        with self.assertRaises(sqlite3.OperationalError):
            other.execute("INSERT INTO colors (number, name, brand, family, hex_value) VALUES ('9-9','x','y','blues','#000000')")
        other.close()
        conn.rollback()
        conn.close()

    def test_a_taken_number_is_retried_not_reported_as_an_error(self):
        """A blank brand skips _register_brand (no write lock), so this is the
        path where another connection can take the number in between."""
        real = core_colors.next_color_number
        calls = []
        conn = schema.connect()
        stale = real(conn, "")
        conn.rollback()

        def racing(c, brand):
            calls.append(1)
            if len(calls) == 1:
                other = sqlite3.connect(self.db)
                other.execute("INSERT INTO colors (number, name, brand, family, hex_value) VALUES (?, 'Rival', '', 'blues', '#000000')",
                              (stale,))
                other.commit()
                other.close()
                return stale                     # what we computed before the rival committed
            return real(c, brand)

        with mock.patch.object(core_colors, "next_color_number", racing):
            number = core_colors.insert_color(conn, self._row("Mine", brand=""))
        conn.commit()
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(number, stale)
        names = sorted(r[0] for r in conn.execute("SELECT name FROM colors WHERE name IN ('Mine','Rival')"))
        conn.close()
        self.assertEqual(names, ["Mine", "Rival"])

    def test_other_integrity_errors_are_not_swallowed(self):
        conn = schema.connect()
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                core_colors.insert_color(conn, {"name": None, "brand": "Liquitex Basics Acrylic", "family": "blues", "hex_value": "#123456"})
        finally:
            conn.close()

    def test_a_failed_retry_keeps_the_callers_earlier_work(self):
        conn = schema.connect()
        first = core_colors.insert_color(conn, self._row("First"))
        with mock.patch.object(core_colors, "next_color_number", lambda c, b: first):
            with self.assertRaises(sqlite3.IntegrityError):
                core_colors.insert_color(conn, self._row("Doomed"))
        self.assertIsNotNone(conn.execute("SELECT 1 FROM colors WHERE number = ?", (first,)).fetchone())
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    unittest.main()
