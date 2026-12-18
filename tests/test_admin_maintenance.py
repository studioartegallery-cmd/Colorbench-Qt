# rev 1.2
"""Regression coverage for the ColorBench 4.0 Admin subsystem."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import admin_maintenance as maintenance
from colorbench.core import colors as core_colors
from fixture_db import fixture_db_path
from color_guess import hex_to_family, hex_to_lab, hex_to_lch
from mix_naming import generate_color_name


ROOT = Path(__file__).resolve().parents[1]


def make_connection():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript("""
        CREATE TABLE colors (
            number TEXT PRIMARY KEY, name TEXT NOT NULL, brand TEXT, family TEXT,
            hex_value TEXT NOT NULL, lab_l REAL, lab_a REAL, lab_b REAL,
            is_custom_mix INTEGER, is_extracted INTEGER
        );
        CREATE TABLE projects (id INTEGER PRIMARY KEY, name TEXT NOT NULL, brand TEXT NOT NULL);
        CREATE TABLE recipes (id INTEGER PRIMARY KEY, color_number TEXT, ingredients_json TEXT NOT NULL);
        CREATE TABLE card_exports (color_number TEXT PRIMARY KEY, revision INTEGER NOT NULL);
        CREATE TABLE project_colors (project_id INTEGER, color_number TEXT);
        CREATE TABLE extraction_swatches (id INTEGER PRIMARY KEY, project_id INTEGER, added_to_library INTEGER DEFAULT 0, library_color_number TEXT);
        CREATE TABLE presets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            slot1_num TEXT, slot2_num TEXT, slot3_num TEXT, slot4_num TEXT, slot5_num TEXT);
        CREATE TABLE settings (id INTEGER PRIMARY KEY, compare_slot_1 TEXT, compare_slot_2 TEXT, active_project_id INTEGER);
        CREATE TABLE shades_exports (id INTEGER PRIMARY KEY AUTOINCREMENT, start_number TEXT, end_number TEXT, project_id INTEGER);
        CREATE TABLE activity_log (id INTEGER PRIMARY KEY AUTOINCREMENT, event_type TEXT NOT NULL, label TEXT NOT NULL, created_at TEXT NOT NULL);
        INSERT INTO settings(id) VALUES (1);
    """)
    return conn


def add_color(conn, number, name, value, custom=0, extracted=0, family=None, lab=None, brand="Test"):
    lab = lab or (None, None, None)
    conn.execute(
        "INSERT INTO colors(number,name,brand,family,hex_value,lab_l,lab_a,lab_b,is_custom_mix,is_extracted) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (number, name, brand, family, value, lab[0], lab[1], lab[2], custom, extracted),
    )


class AdminMaintenanceReportTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_connection()

    def tearDown(self):
        self.conn.close()

    def test_exact_and_near_duplicate_detection(self):
        add_color(self.conn, "1-1", "Black A", "#000000")
        add_color(self.conn, "1-2", "Black B", "#000000", custom=1)
        add_color(self.conn, "1-3", "Red", "#FF0000")
        add_color(self.conn, "1-4", "Near Red", "#FE0000", extracted=1)
        exact = maintenance.exact_duplicates(self.conn)
        self.assertEqual(len(exact), 1)
        self.assertEqual({c["number"] for c in exact[0]["colors"]}, {"1-1", "1-2"})
        near = maintenance.near_duplicates(self.conn, 2.0)
        self.assertTrue(any({p["first"]["number"], p["second"]["number"]} == {"1-3", "1-4"} for p in near["pairs"]))
        self.assertFalse(any(p["first"]["hex"] == p["second"]["hex"] for p in near["pairs"]))

    def test_orphan_and_integrity_reports_are_read_only(self):
        add_color(self.conn, "1-1", "Red", "#FF0000")
        self.conn.execute("INSERT INTO recipes VALUES (1,'missing','[]')")
        before = self.conn.total_changes
        orphans = maintenance.orphan_report(self.conn)
        report = maintenance.integrity_report(self.conn)
        self.assertTrue(any(g["relationship"] == "recipes.color_number → colors.number" for g in orphans))
        self.assertFalse(report["ok"])
        self.assertEqual(self.conn.total_changes, before)

    def test_naming_and_metadata_use_production_logic(self):
        for column in ("electronic_hex TEXT", "electronic_lab_l REAL", "electronic_lab_a REAL", "electronic_lab_b REAL",
                       "measured_hex TEXT", "measured_lab_l REAL", "measured_lab_a REAL", "measured_lab_b REAL"):
            self.conn.execute(f"ALTER TABLE colors ADD COLUMN {column}")
        add_color(self.conn, "1-1", "Old generated name", "#CC5533", custom=1, family="blues")
        self.conn.execute("UPDATE colors SET electronic_hex='#123456', measured_hex='#654321' WHERE number='1-1'")
        naming = maintenance.naming_preview(self.conn)
        L, C, h = hex_to_lch("#CC5533")
        expected_name = generate_color_name(L, C, h, hex_to_family("#CC5533"))
        self.assertEqual(naming["changes"][0]["proposed_name"], expected_name)
        metadata = maintenance.metadata_preview(self.conn)
        self.assertNotIn("family", metadata["changes"][0]["after"], "your own color keeps the family you chose")
        for actual, expected in zip(
            [metadata["changes"][0]["after"][k] for k in ("lab_l", "lab_a", "lab_b")],
            hex_to_lab("#CC5533"),
        ):
            self.assertAlmostEqual(actual, expected)
        for prefix, value in (("electronic", "#123456"), ("measured", "#654321")):
            expected = hex_to_lab(value)
            for axis, component in zip(("l", "a", "b"), expected):
                self.assertAlmostEqual(metadata["changes"][0]["after"][f"{prefix}_lab_{axis}"], component)

    def test_range_validation_and_preview(self):
        for number in ("1-1", "1-2", "1-3", "2-1"):
            add_color(self.conn, number, number, "#112233")
        preview = maintenance.range_preview(self.conn, "1-2", "2-1")
        self.assertEqual([c["number"] for c in preview["colors"]], ["1-2", "1-3", "2-1"])
        with self.assertRaises(ValueError):
            maintenance.range_preview(self.conn, "bad", "2-1")
        with self.assertRaises(ValueError):
            maintenance.range_preview(self.conn, "2-1", "1-1")

    def test_brand_scope_applies_to_all_color_diagnostics_and_rebuilds(self):
        correct_lab = hex_to_lab("#FF0000")
        add_color(self.conn, "1-1", "Old A", "#FF0000", custom=1, family="reds", lab=correct_lab, brand="Brand A")
        add_color(self.conn, "1-2", "Duplicate A", "#FF0000", family="reds", lab=correct_lab, brand="Brand A")
        add_color(self.conn, "2-1", "Cross-brand", "#FF0000", family="reds", lab=correct_lab, brand="Brand B")
        add_color(self.conn, "2-2", "Near B", "#FE0000", extracted=1, family="reds", lab=(None,None,None), brand="Brand B")
        self.assertEqual(maintenance.data_audit(self.conn, "Brand A")["examined"], 2)
        self.assertEqual(len(maintenance.exact_duplicates(self.conn, "Brand A")), 1)
        self.assertEqual(len(maintenance.exact_duplicates(self.conn, "Brand B")), 0)
        self.assertEqual(maintenance.exact_duplicates(self.conn, "All")[0]["count"], 3)
        self.assertTrue(maintenance.near_duplicates(self.conn, 2, "Brand B")["pairs"])
        self.assertFalse(maintenance.near_duplicates(self.conn, 2, "Brand A")["pairs"])
        self.assertEqual(maintenance.naming_preview(self.conn, "Brand A")["examined"], 1)
        self.assertEqual(maintenance.naming_preview(self.conn, "Brand B")["examined"], 1)
        self.assertEqual(maintenance.metadata_preview(self.conn, "Brand A")["examined"], 2)
        self.assertEqual(maintenance.metadata_preview(self.conn, "Brand B")["examined"], 2)

    def test_metadata_counts_only_real_changes_and_preserves_physical_lab(self):
        source_lab = (10.0, 20.0, 30.0)
        add_color(self.conn, "1-1", "Physical", "#FF0000", family="reds", lab=source_lab)
        derived = hex_to_lab("#00FF00")
        add_color(self.conn, "1-2", "Current custom", "#00FF00", custom=1, family=hex_to_family("#00FF00"), lab=derived)
        add_color(self.conn, "1-3", "Stale custom", "#0000FF", custom=1, family="reds", lab=(None,None,None))
        report = maintenance.metadata_preview(self.conn, "All")
        self.assertEqual((report["examined"], report["unchanged"], report["count"], len(report["errors"])), (3, 2, 1, 0))
        self.assertEqual(report["changes"][0]["number"], "1-3")
        self.assertEqual(report["changes"][0]["hex"], "#0000FF")

    def test_safe_deletion_cleans_actual_relationships(self):
        add_color(self.conn, "1-1", "Delete", "#112233", custom=1)
        self.conn.execute("INSERT INTO projects VALUES (1,'P','Test')")
        self.conn.execute("INSERT INTO recipes VALUES (1,'1-1','[]')")
        self.conn.execute("INSERT INTO card_exports VALUES ('1-1',1)")
        self.conn.execute("INSERT INTO project_colors VALUES (1,'1-1')")
        self.conn.execute("INSERT INTO extraction_swatches VALUES (1,1,1,'1-1')")
        self.conn.execute("INSERT INTO presets(name,slot1_num) VALUES ('P','1-1')")
        self.conn.execute("UPDATE settings SET compare_slot_1='1-1'")
        self.conn.execute("INSERT INTO shades_exports(start_number,end_number,project_id) VALUES ('1-1','1-1',1)")
        result = core_colors.delete_colors(self.conn, ["1-1"])
        self.conn.commit()
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM card_exports").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM project_colors").fetchone()[0], 0)
        self.assertIsNone(self.conn.execute("SELECT library_color_number FROM extraction_swatches").fetchone()[0])
        self.assertIsNone(self.conn.execute("SELECT slot1_num FROM presets").fetchone()[0])
        self.assertIsNone(self.conn.execute("SELECT compare_slot_1 FROM settings").fetchone()[0])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM shades_exports").fetchone()[0], 0)

    def test_custom_and_extracted_scopes_do_not_cross(self):
        add_color(self.conn, "1-1", "Physical", "#111111")
        add_color(self.conn, "1-2", "Custom", "#222222", custom=1)
        add_color(self.conn, "1-3", "Extracted", "#333333", extracted=1)
        custom = maintenance.flag_delete_preview(self.conn, "is_custom_mix")
        self.assertEqual([item["number"] for item in custom["colors"]], ["1-2"])
        core_colors.delete_colors(self.conn, [item["number"] for item in custom["colors"]])
        self.conn.commit()
        self.assertEqual(
            {row[0] for row in self.conn.execute("SELECT number FROM colors")},
            {"1-1", "1-3"},
        )
        extracted = maintenance.flag_delete_preview(self.conn, "is_extracted")
        self.assertEqual([item["number"] for item in extracted["colors"]], ["1-3"])

    def test_failed_deletion_can_be_rolled_back(self):
        add_color(self.conn, "1-1", "Protected", "#112233", custom=1)
        self.conn.execute("CREATE TRIGGER stop_delete BEFORE DELETE ON colors BEGIN SELECT RAISE(ABORT, 'simulated failure'); END")
        self.conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            try:
                core_colors.delete_colors(self.conn, ["1-1"])
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM colors").fetchone()[0], 1)


