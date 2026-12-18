# rev 1.1
"""colorbench.core.library (Qt migration step 4a), including parity with the
web Library route it replaces."""
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import database, library
from fixture_db import fixture_db_path


def colors():
    with database.connection(fixture_db_path()) as conn:
        return library.load_colors(conn)


COLORS = colors()
INDEX = library.LibraryIndex.build(COLORS)


class RuleTests(unittest.TestCase):
    def test_effective_medium_defaults_to_acrylic(self):
        self.assertEqual(library.effective_medium(None), "Acrylic")
        self.assertEqual(library.effective_medium(""), "Acrylic")
        self.assertEqual(library.effective_medium("Oil"), "Oil")

    def test_number_order_is_numeric_not_textual(self):
        order = [c["number"] for c in library.sort_colors(
            [{"number": n} for n in ("10-2", "2-11", "2-2", "10-11", "1-100")], "number")]
        self.assertEqual(order, ["1-100", "2-2", "2-11", "10-2", "10-11"])
        self.assertEqual(library.number_key("garbage"), (10 ** 9, 0))

    def test_loaded_colors_come_in_number_order(self):
        keys = [library.number_key(c["number"]) for c in COLORS]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(len(COLORS), 864)

    def test_index_lists_only_brands_that_exist_under_each_medium(self):
        self.assertIn("Golden Heavy Body", INDEX.brands_for("Acrylic"))
        self.assertNotIn("Golden Heavy Body", INDEX.brands_for("Oil"))
        self.assertEqual(INDEX.brands_for("Nope"), [])
        self.assertEqual(set(INDEX.mediums), {"Acrylic", "Oil", "Watercolor"})

    def test_resolve_context_keeps_a_valid_pair(self):
        self.assertEqual(library.resolve_context(INDEX, "Oil", INDEX.brands_for("Oil")[0]),
                         ("Oil", INDEX.brands_for("Oil")[0]))

    def test_resolve_context_repairs_an_impossible_pair(self):
        medium, brand = library.resolve_context(INDEX, "Oil", "Golden Heavy Body")
        self.assertEqual(medium, "Oil")
        self.assertEqual(brand, INDEX.brands_for("Oil")[0])

    def test_resolve_context_repairs_unknown_values_and_empty_library(self):
        medium, brand = library.resolve_context(INDEX, "Gouache", "Whatever")
        self.assertEqual(medium, INDEX.mediums[0])
        self.assertIn(brand, INDEX.brands_for(medium))
        self.assertEqual(library.resolve_context(library.LibraryIndex(), None, None), ("", ""))

    def test_filter_requires_exact_medium_and_brand(self):
        got = library.filter_colors(COLORS, "Acrylic", "Golden Heavy Body")
        self.assertEqual(len(got), 128)
        self.assertTrue(all(c["brand"] == "Golden Heavy Body" and c["medium_effective"] == "Acrylic" for c in got))

    def test_text_filter_matches_name_number_pigment_hex_and_munsell(self):
        base = library.filter_colors(COLORS, "Acrylic", "Golden Heavy Body")
        first = base[1]
        for needle in (first["name"][:5].upper(), first["number"], first["hex_value"].lower(),
                       (first["pigment_code"] or "")[:3], (first["munsell"] or "")[:4]):
            if needle:
                hit = library.filter_colors(COLORS, "Acrylic", "Golden Heavy Body", text=needle)
                self.assertIn(first["number"], [c["number"] for c in hit], needle)
        self.assertEqual(library.filter_colors(COLORS, "Acrylic", "Golden Heavy Body", text="zzzqqq"), [])
        self.assertEqual(len(library.filter_colors(COLORS, "Acrylic", "Golden Heavy Body", text="   ")), 128)

    def test_family_filter(self):
        got = library.filter_colors(COLORS, "Acrylic", "Golden Heavy Body", family="blues")
        self.assertTrue(got and all(c["family"] == "blues" for c in got))

    def test_sorting_is_stable_case_insensitive_and_blanks_last(self):
        sample = [{"number": "1-3", "name": "beta", "family": ""}, {"number": "1-1", "name": "Alpha", "family": "x"},
                  {"number": "1-2", "name": "alpha", "family": "x"}]
        asc = [c["number"] for c in library.sort_colors(sample, "name")]
        self.assertEqual(asc, ["1-1", "1-2", "1-3"])
        desc = [c["number"] for c in library.sort_colors(sample, "name", True)]
        self.assertEqual(desc, ["1-3", "1-2", "1-1"])
        fam = [c["number"] for c in library.sort_colors(sample, "family")]
        self.assertEqual(fam[-1], "1-3", "blank family last")
        fam_desc = [c["number"] for c in library.sort_colors(sample, "family", True)]
        self.assertEqual(fam_desc[-1], "1-3", "blank family last in both directions")
        self.assertEqual(library.sort_colors(sample, "bogus"), library.sort_colors(sample, "number"))

    def test_status_letter_priority(self):
        self.assertEqual(library.status_letter({"verified_at": "x", "is_custom_mix": 1}), "✓")
        self.assertEqual(library.status_letter({"is_custom_mix": 1, "is_extracted": 1}), "M")
        self.assertEqual(library.status_letter({"is_extracted": 1}), "E")
        self.assertEqual(library.status_letter({}), "")


class ContextPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)

    def test_round_trip(self):
        with database.connection(self.db) as conn:
            library.save_context(conn, "Oil", INDEX.brands_for("Oil")[0])
        with database.connection(self.db) as conn:
            self.assertEqual(library.read_context(conn), ("Oil", INDEX.brands_for("Oil")[0]))

    def test_changing_brand_closes_a_project_of_another_brand_only(self):
        with database.connection(self.db) as conn:
            conn.execute("INSERT INTO projects (name, brand) VALUES ('P', 'Golden Heavy Body')")
            conn.execute("UPDATE settings SET active_project_id = (SELECT id FROM projects) WHERE id = 1")
            library.save_context(conn, "Acrylic", "Golden Heavy Body")
            self.assertIsNotNone(conn.execute("SELECT active_project_id FROM settings").fetchone()[0])
            library.save_context(conn, "Acrylic", "Liquitex Basics Acrylic")
            self.assertIsNone(conn.execute("SELECT active_project_id FROM settings").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
