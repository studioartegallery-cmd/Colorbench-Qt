# rev 1.1
"""colorbench.core.search (Qt migration step 4d), with parity against /api/search."""
import json
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import database, search
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE colors SET is_custom_mix = 1, name = 'Sunset 50%_Mix' WHERE number = '1-6'")
            c.execute("UPDATE colors SET is_extracted = 1, name = 'Extracted Sky' WHERE number = '1-7'")
            c.execute("UPDATE colors SET is_custom_mix = 1, is_extracted = 1, name = 'Both Flags' WHERE number = '1-8'")
            c.execute("INSERT INTO projects (id, name, brand, notes) VALUES (1, 'Harbour Sunset', 'Golden Heavy Body', 'for 100% light'), "
                      "(2, 'Other', '', 'nothing')")
            c.execute("INSERT INTO shades_exports (start_number, start_name, end_number, end_name, steps_count, project_id) "
                      "VALUES (1, 'Zinc White', 2, 'Yellow Oxide', 7, NULL), (3, 'Titan', 4, 'Sunset Red', 5, 1)")
            c.execute("INSERT INTO recipes (color_number, ingredients_json) VALUES ('1-6', ?)",
                      (json.dumps([{"name": "Zinc White", "pct": 60}, {"name": "Cadmium Red", "pct": 40}]),))
            c.execute("INSERT INTO recipes (color_number, ingredients_json) VALUES ('1-7', 'not json')")
            c.execute("INSERT INTO extraction_swatches (project_id, swatch_number, lab_l, lab_a, lab_b, hex_value, family, "
                      "added_to_library) VALUES (1, 1, 60, 30, 40, '#C98A4B', 'oranges', 0), "
                      "(1, 2, 20, 0, 0, '#333333', 'blacks', 1)")
            c.commit()

    def run_search(self, term, area="all"):
        with database.connection(self.db) as conn:
            return search.run_search(conn, term, area)


class RuleTests(Base):
    def test_empty_term_returns_empty_lists_for_the_searched_areas(self):
        self.assertEqual(self.run_search("  "), {c: [] for c in search.CATEGORIES})
        self.assertEqual(self.run_search("", "recipes"), {"recipes": []})

    def test_unknown_area_means_all(self):
        self.assertEqual(search.normalise_area("bogus"), "all")
        self.assertEqual(search.normalise_area(" Library "), "library")
        self.assertEqual(set(self.run_search("zinc", "bogus")), set(search.CATEGORIES))

    def test_library_custom_extracted_partition_with_extracted_winning_only_for_flags(self):
        lib = [r["label"] for r in self.run_search("a", "library")["library"]]
        self.assertFalse(any("Sunset" in l or "Extracted Sky" in l for l in lib))
        cus = [r["target"]["number"] for r in self.run_search("", "custom")["custom"]]
        self.assertEqual(cus, [])
        custom = [r["target"]["number"] for r in self.run_search("sunset", "custom")["custom"]]
        self.assertEqual(custom, ["1-6"])
        ext = {r["target"].get("number") for r in self.run_search("sky", "extracted")["extracted"]}
        self.assertEqual(ext, {"1-7"})

    def test_percent_and_underscore_are_literal(self):
        self.assertEqual([r["target"]["number"] for r in self.run_search("50%_", "custom")["custom"]], ["1-6"])
        self.assertEqual(self.run_search("5%%", "custom")["custom"], [])
        self.assertEqual(self.run_search("%_M", "custom")["custom"][0]["target"]["number"], "1-6")
        self.assertEqual(self.run_search("S_nset", "custom")["custom"], [])

    def test_case_insensitive_and_matches_brand_family_pigment(self):
        self.assertTrue(self.run_search("ZINC WHITE", "library")["library"])
        self.assertTrue(self.run_search("golden heavy", "library")["library"])
        self.assertTrue(self.run_search("PW4", "library")["library"])

    def test_results_are_sorted_by_name_nocase_and_shaped(self):
        res = self.run_search("blue", "library")["library"]
        names = [r["label"].split(" — ", 1)[1].lower() for r in res]
        self.assertEqual(names, sorted(names))
        r = res[0]
        self.assertTrue(r["label"].startswith("#"))
        self.assertEqual(r["target"]["page"], "library")
        self.assertIn("Golden Heavy Body", r["subtitle"])

    def test_hex_term_matches_only_hex(self):
        res = self.run_search("#F2F4", "library")["library"]
        self.assertEqual([r["target"]["number"] for r in res], ["1-1"])
        self.assertEqual(self.run_search("F2F4", "library")["library"], [], "no # means never match inside a hex")
        for area in ("recipes", "shades", "projects"):
            self.assertEqual(self.run_search("#", area)[area], [])
        self.assertEqual(self.run_search("#zinc", "recipes")["recipes"], [])

    def test_a_hex_term_does_not_search_ingredient_names_even_if_they_contain_it(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO recipes (color_number, ingredients_json) VALUES ('1-1', ?)",
                      (json.dumps([{"name": "Ink #5", "pct": 100}]),))
            c.commit()
        self.assertEqual(self.run_search("#5", "recipes")["recipes"], [])
        self.assertEqual(len(self.run_search("ink #5", "recipes")["recipes"]), 1)

    def test_sort_ignores_case(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE colors SET name = 'zzTop Quinn' WHERE number = '1-2'")
            c.execute("UPDATE colors SET name = 'Zz Alpha Quinn' WHERE number = '1-3'")
            c.execute("UPDATE colors SET name = 'aa Quinn' WHERE number = '1-4'")
            c.commit()
        names = [r["label"].split(" — ")[1] for r in self.run_search("quinn", "library")["library"]]
        self.assertEqual(names, ["aa Quinn", "Zz Alpha Quinn", "zzTop Quinn"])

    def test_pending_extraction_swatches_are_found_by_family_and_hex_but_committed_are_not(self):
        by_family = self.run_search("oranges", "extracted")["extracted"]
        pend = [r for r in by_family if r["subtitle"].startswith("pending")]
        self.assertEqual(len(pend), 1)
        self.assertEqual(pend[0]["subtitle"], "pending in Harbour Sunset")
        self.assertEqual(pend[0]["target"], {"page": "project", "id": 1})
        self.assertEqual(pend[0]["hex"], "#C98A4B")
        by_hex = self.run_search("#c98a", "extracted")["extracted"]
        self.assertTrue(any(r["subtitle"].startswith("pending") for r in by_hex))
        self.assertFalse(any(r["hex"] == "#333333" for r in self.run_search("#3333", "extracted")["extracted"]))

    def test_recipes_by_ingredient_skipping_bad_json(self):
        res = self.run_search("cadmium", "recipes")["recipes"]
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["subtitle"], "made with Cadmium Red")
        self.assertEqual(res[0]["target"], {"page": "library", "number": "1-6"})
        self.assertEqual(self.run_search("xyz", "recipes")["recipes"], [])

    def test_shades_link_to_their_project_or_the_shades_page(self):
        res = self.run_search("→", "shades")["shades"]
        self.assertEqual(res, [])
        res = self.run_search("zinc", "shades")["shades"]
        self.assertEqual(res[0]["label"], "Zinc White → Yellow Oxide")
        self.assertEqual(res[0]["subtitle"], "7 steps")
        self.assertEqual(res[0]["target"]["page"], "shades")
        res = self.run_search("sunset", "shades")["shades"]
        self.assertEqual(res[0]["target"], {"page": "project", "id": 1})

    def test_projects_by_name_or_notes(self):
        self.assertEqual([r["label"] for r in self.run_search("harbour", "projects")["projects"]], ["Harbour Sunset"])
        self.assertEqual([r["label"] for r in self.run_search("100%", "projects")["projects"]], ["Harbour Sunset"])
        self.assertEqual(self.run_search("1_0", "projects")["projects"], [])
        r = self.run_search("other", "projects")["projects"][0]
        self.assertEqual(r["subtitle"], "")


def target_from_link(link):
    m = re.search(r"highlight=(.+)$", link)
    if m:
        return {"page": "library", "number": m.group(1)}
    m = re.search(r"open=(\d+)$", link)
    if m:
        return {"page": "project", "id": int(m.group(1))}
    m = re.search(r"open_shade=(\d+)$", link)
    if m:
        return {"page": "shades", "id": int(m.group(1))}
    raise AssertionError(link)


if __name__ == "__main__":
    unittest.main()
