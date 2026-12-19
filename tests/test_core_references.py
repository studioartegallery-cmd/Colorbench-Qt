# rev 1.1
"""Tests for colorbench/core/references.py and the renumber/delete paths."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import cards, colors as core_colors, database, references, renumber
from fixture_db import fixture_db_path


def _ing(number, name="X", pct=50.0):
    return {"number": number, "name": name, "brand": "B", "hex": "#112233", "percentage": pct}


class NumberReuseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "library.db"
        shutil.copy2(fixture_db_path(), db)
        self.conn = database.connect(db)
        self.addCleanup(self.conn.close)

    def _add(self, name):
        return core_colors.insert_color(
            self.conn, {"name": name, "brand": "Liquitex Basics Acrylic", "family": "blues", "hex_value": "#123456"})

    def test_a_number_a_saved_recipe_mentions_is_not_given_out_again(self):
        holder, gone = self._add("Holder"), self._add("Gone")
        self.conn.execute("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES (?, 'now', ?)",
                          (holder, json.dumps([_ing(gone, "Gone")])))
        core_colors.delete_colors(self.conn, [gone])
        self.assertNotEqual(self._add("New"), gone)

    def test_a_number_nothing_mentions_is_free_again(self):
        gone = self._add("Gone")
        core_colors.delete_colors(self.conn, [gone])
        self.assertEqual(self._add("New"), gone)


class RemapSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE recipes (id INTEGER PRIMARY KEY, ingredients_json TEXT)")
        self.conn.execute("CREATE TABLE card_exports (id INTEGER PRIMARY KEY, ingredients_snapshot TEXT)")
        self.conn.execute("CREATE TABLE extraction_swatches (id INTEGER PRIMARY KEY, nearest_json TEXT, recipe_json TEXT)")
        self.addCleanup(self.conn.close)

    def _put(self, table, column, data):
        raw = data if isinstance(data, str) else json.dumps(data)
        self.conn.execute(f"INSERT INTO {table} ({column}) VALUES (?)", (raw,))

    def _get(self, table, column):
        return json.loads(self.conn.execute(f"SELECT {column} FROM {table}").fetchone()[0])

    def test_remaps_every_saved_json_location(self):
        self._put("recipes", "ingredients_json", [_ing("10-5"), _ing("10-6")])
        self._put("card_exports", "ingredients_snapshot", [_ing("10-5")])
        self.conn.execute("INSERT INTO extraction_swatches (nearest_json, recipe_json) VALUES (?, ?)",
                          (json.dumps(_ing("10-5")), json.dumps([_ing("10-6")])))
        changed = references.remap_snapshot_numbers(self.conn, {"10-5": "10-1", "10-6": "10-2"})
        self.assertEqual(changed, 4)
        self.assertEqual([i["number"] for i in self._get("recipes", "ingredients_json")], ["10-1", "10-2"])
        self.assertEqual(self._get("card_exports", "ingredients_snapshot")[0]["number"], "10-1")
        row = self.conn.execute("SELECT nearest_json, recipe_json FROM extraction_swatches").fetchone()
        self.assertEqual(json.loads(row[0])["number"], "10-1")
        self.assertEqual(json.loads(row[1])[0]["number"], "10-2")

    def test_a_swap_does_not_chain(self):
        self._put("recipes", "ingredients_json", [_ing("1-1"), _ing("1-2")])
        references.remap_snapshot_numbers(self.conn, {"1-1": "1-2", "1-2": "1-1"})
        self.assertEqual([i["number"] for i in self._get("recipes", "ingredients_json")], ["1-2", "1-1"])

    def test_unmapped_numbers_and_other_fields_are_untouched(self):
        original = [_ing("9-9", name="Keep", pct=12.5)]
        self._put("recipes", "ingredients_json", original)
        changed = references.remap_snapshot_numbers(self.conn, {"1-1": "2-2"})
        self.assertEqual(changed, 0)
        self.assertEqual(self._get("recipes", "ingredients_json"), original)

    def test_other_fields_survive_a_remap(self):
        self._put("recipes", "ingredients_json", [{**_ing("1-1"), "mix_hex": "#FFF7FC", "custom": False}])
        references.remap_snapshot_numbers(self.conn, {"1-1": "7-7"})
        entry = self._get("recipes", "ingredients_json")[0]
        self.assertEqual((entry["number"], entry["mix_hex"], entry["custom"], entry["percentage"]),
                         ("7-7", "#FFF7FC", False, 50.0))

    def test_integer_numbers_from_the_legacy_format_are_remapped(self):
        self._put("recipes", "ingredients_json", [_ing(5)])
        references.remap_snapshot_numbers(self.conn, {"5": "3-5"})
        self.assertEqual(self._get("recipes", "ingredients_json")[0]["number"], "3-5")

    def test_bad_json_and_nulls_are_skipped(self):
        self._put("recipes", "ingredients_json", "not json {")
        self.conn.execute("INSERT INTO recipes (ingredients_json) VALUES (NULL)")
        self.assertEqual(references.remap_snapshot_numbers(self.conn, {"1-1": "2-2"}), 0)

    def test_missing_tables_are_tolerated(self):
        bare = sqlite3.connect(":memory:")
        self.addCleanup(bare.close)
        self.assertEqual(references.remap_snapshot_numbers(bare, {"1-1": "2-2"}), 0)
        self.assertEqual(references.ingredient_reference_count(bare, ["1-1"]), 0)

    def test_reference_count(self):
        self._put("recipes", "ingredients_json", [_ing("1-1"), _ing("1-2")])
        self._put("recipes", "ingredients_json", [_ing("1-2")])
        self.assertEqual(references.ingredient_reference_count(self.conn, ["1-1"]), 1)
        self.assertEqual(references.ingredient_reference_count(self.conn, ["1-2"]), 2)
        self.assertEqual(references.ingredient_reference_count(self.conn, ["1-1", "1-2"]), 2)
        self.assertEqual(references.ingredient_reference_count(self.conn, []), 0)


class RenumberAndDeleteIntegrationTests(unittest.TestCase):
    """Runs the real renumber and delete paths against a copy of the fixture database."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "colorbench.db"
        shutil.copy2(fixture_db_path(), self.db)
        cm = database.connection(self.db)
        self.conn = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)

    def _seed_mix(self, ingredient_numbers):
        """A saved mix whose recipe and exported card both list these ingredients."""
        ings = []
        for n in ingredient_numbers:
            row = self.conn.execute("SELECT name, brand, hex_value FROM colors WHERE number=?", (n,)).fetchone()
            ings.append({"number": n, "name": row["name"], "brand": row["brand"],
                         "hex": row["hex_value"], "percentage": 50.0})
        self.conn.execute(
            "INSERT INTO colors (number, name, brand, family, hex_value, is_custom_mix) "
            "VALUES ('999-1','Test Mix','Golden Heavy Body','blues','#123456',1)")
        raw = json.dumps(ings)
        self.conn.execute("INSERT INTO recipes (color_number, ingredients_json, created_at) VALUES ('999-1', ?, 'now')", (raw,))
        self.conn.execute(
            "INSERT INTO card_exports (color_number, revision, name_snapshot, hex_snapshot, ingredients_snapshot) "
            "VALUES ('999-1', 1, 'Test Mix', '#123456', ?)", (raw,))
        self.conn.commit()
        return ings

    def test_renumber_mapping_updates_saved_ingredient_lists(self):
        numbers = [r["number"] for r in self.conn.execute(
            "SELECT number FROM colors WHERE brand='Golden Heavy Body' ORDER BY number LIMIT 2")]
        self._seed_mix(numbers)
        mapping = {numbers[0]: "900-1", numbers[1]: "900-2"}
        renumber.apply_mapping(self.conn, mapping)
        recipe = json.loads(self.conn.execute("SELECT ingredients_json FROM recipes").fetchone()[0])
        card = json.loads(self.conn.execute("SELECT ingredients_snapshot FROM card_exports").fetchone()[0])
        self.assertEqual([i["number"] for i in recipe], ["900-1", "900-2"])
        self.assertEqual(recipe, card, "recipe and exported-card snapshot must stay identical")
        # the colors themselves moved too, so each ingredient still resolves
        for i in recipe:
            self.assertIsNotNone(self.conn.execute("SELECT 1 FROM colors WHERE number=?", (i["number"],)).fetchone())

    def test_renumber_keeps_recipe_and_card_snapshot_consistent(self):
        numbers = [r["number"] for r in self.conn.execute(
            "SELECT number FROM colors WHERE brand='Golden Heavy Body' ORDER BY number LIMIT 2")]
        self._seed_mix(numbers)
        before = cards.card_snapshot("Test Mix", "#123456",
                                    self.conn.execute("SELECT ingredients_json FROM recipes").fetchone()[0], None, None)
        stored_before = cards.card_snapshot("Test Mix", "#123456",
                                           self.conn.execute("SELECT ingredients_snapshot FROM card_exports").fetchone()[0], None, None)
        self.assertEqual(before, stored_before)
        renumber.apply_mapping(self.conn, {numbers[0]: "900-1"})
        after = cards.card_snapshot("Test Mix", "#123456",
                                   self.conn.execute("SELECT ingredients_json FROM recipes").fetchone()[0], None, None)
        stored_after = cards.card_snapshot("Test Mix", "#123456",
                                          self.conn.execute("SELECT ingredients_snapshot FROM card_exports").fetchone()[0], None, None)
        self.assertEqual(after, stored_after, "recipe and last exported card must still agree")

    def test_delete_reports_ingredient_references_and_keeps_the_frozen_record(self):
        numbers = [r["number"] for r in self.conn.execute(
            "SELECT number FROM colors WHERE brand='Golden Heavy Body' ORDER BY number LIMIT 2")]
        ings = self._seed_mix(numbers)
        result = core_colors.delete_colors(self.conn, [numbers[0]])
        self.conn.commit()
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["dependents"]["ingredient_references"], 2)  # recipe + card snapshot
        recipe = json.loads(self.conn.execute("SELECT ingredients_json FROM recipes").fetchone()[0])
        self.assertEqual(recipe, ings, "history of what the mix was made from is kept")


if __name__ == "__main__":
    unittest.main()
