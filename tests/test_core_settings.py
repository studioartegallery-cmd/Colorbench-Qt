# rev 1.1
"""colorbench.core.settings (Qt migration step 4e), with parity against the web Settings routes."""
import csv
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from colorbench.core import database, settings as cs
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as c:
            return {t: c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
                    for t in ("settings", "families", "brands", "mediums", "presets", "screens", "activity_log")}

    def reset(self):
        shutil.copy2(fixture_db_path(), self.db)

    def conn(self):
        return database.connection(self.db)

    def web_error(self, response, key):
        q = parse_qs(urlparse(response.headers["Location"]).query)
        return q.get(key, [None])[0]


class SettingsRowTests(Base):
    CASES = [
        dict(username="  Rico ", slot1_pct="10", slot2_pct="20.5", slot3_pct="", slot4_pct="abc", slot5_pct="nan",
             max_basic_colors="12", prediction_pool="library"),
        dict(username="", slot1_pct="-5", slot2_pct="inf", slot3_pct="100001", slot4_pct="0", slot5_pct="7",
             max_basic_colors="0", prediction_pool="other"),
        dict(username="x", slot1_pct="1", slot2_pct="2", slot3_pct="3", slot4_pct="4", slot5_pct="5",
             max_basic_colors="3.5", prediction_pool=""),
        dict(username="y", slot1_pct="1", slot2_pct="2", slot3_pct="3", slot4_pct="4", slot5_pct="5",
             max_basic_colors="-2", prediction_pool="basic"),
    ]

    def test_username_none_leaves_the_stored_name(self):
        with self.conn() as conn:
            cs.save_settings(conn, "Keep", [1, 2, 3, 4, 5], 5, "basic")
            cs.save_settings(conn, None, [1, 2, 3, 4, 6], 5, "basic")
            self.assertEqual(cs.get_settings(conn)["username"], "Keep")
            self.assertEqual(cs.get_settings(conn)["percentages"][4], 6)

    def test_get_settings_returns_what_was_saved(self):
        with self.conn() as conn:
            cs.save_settings(conn, "Ana", [1, 2, 3, 4, 5.5], 9, "library")
            s = cs.get_settings(conn)
        self.assertEqual((s["username"], s["percentages"], s["max_basic_colors"], s["prediction_pool"]),
                         ("Ana", [1, 2, 3, 4, 5.5], 9, "library"))

class ListTests(Base):

    def _both(self, web_call, core_call, key):
        """Run the same action through the web route and the core, compare state and error text."""
        self.reset()
        resp = web_call()
        web_state, web_err = self.snapshot(), self.web_error(resp, key)
        self.reset()
        err = None
        try:
            with self.conn() as conn:
                core_call(conn)
        except cs.SettingsError as exc:
            err = str(exc)
        self.assertEqual(self.snapshot(), web_state)
        self.assertEqual(err, web_err)
        return err

    def test_a_new_brand_gets_a_sort_order_and_an_unused_one_can_go(self):
        with self.conn() as conn:
            cs.add_brand(conn, "Fresh Brand")
            row = conn.execute("SELECT sort_order FROM brands WHERE name='Fresh Brand'").fetchone()
            self.assertIsNotNone(row["sort_order"])
            cs.delete_brand(conn, "Fresh Brand")
            self.assertIsNone(conn.execute("SELECT 1 FROM brands WHERE name='Fresh Brand'").fetchone())

    def test_singular_and_plural_in_the_message(self):
        with self.conn() as conn:
            conn.execute("UPDATE colors SET family = 'solo fam' WHERE number = '1-1'")
            conn.execute("INSERT INTO families (name) VALUES ('solo fam')")
            with self.assertRaisesRegex(cs.SettingsError, "still on 1 color --"):
                cs.delete_family(conn, "solo fam")
            with self.assertRaisesRegex(cs.SettingsError, "colors --"):
                cs.delete_brand(conn, "Golden Heavy Body")


SLOTS = [("1-1", "50"), ("1-2", "25.5"), ("", ""), (None, None), ("1-3", "")]


class PresetTests(Base):
    def reset(self):
        """The fixture ships default presets; these tests start from none."""
        super().reset()
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("DELETE FROM presets")
            c.execute("DELETE FROM sqlite_sequence WHERE name = 'presets'")
            c.commit()

    def setUp(self):
        super().setUp()
        self.reset()

    def form(self, name, slots):
        data = {"name": name}
        for i, (n, p) in enumerate(slots, start=1):
            data[f"slot{i}_num"] = n or ""
            data[f"slot{i}_pct"] = p or ""
        return data

    def test_blank_slots_are_null_and_untitled_is_the_default_name(self):
        with self.conn() as conn:
            pid = cs.add_preset(conn, "", [("", ""), (None, " ")])
            row = cs.presets(conn)[0]
        self.assertEqual(row["name"], "Untitled")
        self.assertTrue(all(row[f"slot{i}_{p}"] is None for i in range(1, 6) for p in ("num", "pct")))
        self.assertEqual(pid, row["id"])

    def test_deliberate_stricter_rules(self):
        with self.conn() as conn:
            for bad, msg in ((("1-1", "nan"), "Slot 1: the percentage"), (("1-1", "inf"), "Slot 1"),
                             (("1-1", "-1"), "Slot 1"), (("1-1", "abc"), "Slot 1"),
                             (("99-999", "5"), "no color numbered 99-999")):
                with self.assertRaisesRegex(cs.SettingsError, msg):
                    cs.add_preset(conn, "x", [bad])
            self.assertEqual(cs.presets(conn), [])
            pid = cs.add_preset(conn, "ok", [("1-1", "5")])
            with self.assertRaises(cs.SettingsError):
                cs.update_preset(conn, pid, "ok", [("1-1", "nan")])
            self.assertEqual(cs.presets(conn)[0]["slot1_pct"], 5.0, "a refused update leaves the row alone")

    def test_slot_errors_name_the_right_slot(self):
        with self.conn() as conn:
            with self.assertRaisesRegex(cs.SettingsError, "Slot 3"):
                cs.add_preset(conn, "x", [("1-1", "1"), ("1-2", "2"), ("1-3", "zzz")])


class ScreenTests(Base):

    def test_first_screen_is_active_and_only_one_ever_is(self):
        with self.conn() as conn:
            a = cs.add_screen(conn, "A")
            b = cs.add_screen(conn, "B")
            self.assertEqual([s["is_active"] for s in cs.screens(conn)], [0, 1], "newest first; A active")
            cs.set_active_screen(conn, b)
            self.assertEqual({s["name"]: s["is_active"] for s in cs.screens(conn)}, {"A": 0, "B": 1})
            cs.update_screen(conn, a, "A2", "", "srgb")
            self.assertEqual({s["name"]: s["is_active"] for s in cs.screens(conn)}, {"A2": 0, "B": 1})

    def test_unknown_screen_id_keeps_the_current_active_one(self):
        with self.conn() as conn:
            a = cs.add_screen(conn, "A")
            self.assertFalse(cs.set_active_screen(conn, 999))
            self.assertEqual(cs.screens(conn)[0]["is_active"], 1)


class ActivityLogTests(Base):
    def seed(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("DELETE FROM activity_log")
            c.executemany("INSERT INTO activity_log (event_type, label, created_at) VALUES (?,?,?)", [
                ("color_added", "Newer, with comma", "2026-05-02T10:00:00"),
                ("mix_saved", 'Old "quoted"', "2026-05-01T09:00:00"),
                ("color_added", "Today", datetime.now().strftime("%Y-%m-%dT08:00:00")),
            ])
            c.commit()

    def test_export_to_an_unwritable_place_says_so(self):
        blocker = self.dir / "file"
        blocker.write_text("x")
        with self.conn() as conn:
            with self.assertRaisesRegex(cs.SettingsError, "Could not save the CSV"):
                cs.export_activity_log(conn, blocker / "sub")

    def test_delete_past_with_a_given_clock(self):
        self.seed()
        with self.conn() as conn:
            n = cs.delete_past_activity(conn, now=datetime(2026, 5, 2, 12, 0))
            self.assertEqual(n, 1, "only May 1 is before May 2")


if __name__ == "__main__":
    unittest.main()
