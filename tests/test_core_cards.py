# rev 1.0
"""colorbench.core.cards and card_pdf (Qt migration step 4p)."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import numpy as np
from PIL import Image

from colorbench.core import card_pdf, cards, database
from fixture_db import fixture_db_path

ING = json.dumps([
    {"number": "1-9", "name": "Ultramarine Blue", "brand": "Golden Heavy Body", "hex": "#353463", "percentage": 60.0},
    {"number": "1-45", "name": "Phthalo Blue", "brand": "", "hex": "#123D6B", "percentage": 40.0}])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.photos, self.cards = self.dir / "photos", self.dir / "cards"
        self.photos.mkdir()
        a = np.zeros((80, 120, 3)); a[:, :60] = (200, 40, 30); a[:, 60:] = (30, 90, 180)
        self.big = self.dir / "a.png"
        Image.fromarray(a.astype("uint8")).save(self.big)
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, target_hex, achieved_hex, delta_e) "
                 "VALUES ('1-9', '2026-01-01T10:00:00', ?, '#223366', '#353463', 4.2)", ING)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def do(self, fn, *a, **k):
        with database.connection(self.db) as conn:
            return fn(conn, *a, **k)

    def recipe(self, number="1-9"):
        return self.sql("SELECT verification_state, photo_filename, original_photo_filename, measured_hex, verified_at "
                        "FROM recipes WHERE color_number = ? ORDER BY id DESC LIMIT 1", number)[0]


class GetCardTests(Base):
    def test_a_color_without_a_recipe_has_no_card(self):
        card = self.do(cards.get_card, "1-45")
        self.assertEqual((card["variant"], card["recipe"], card["ingredients"]), ("none", None, []))
        self.assertEqual(card["color"]["number"], "1-45")

    def test_unknown_color(self):
        self.assertIsNone(self.do(cards.get_card, "9-999"))

    def test_a_mix_card(self):
        card = self.do(cards.get_card, "1-9")
        self.assertEqual(card["variant"], "mix")
        self.assertEqual([i["number"] for i in card["ingredients"]], ["1-9", "1-45"])
        self.assertEqual(card["match_tier"], {"cls": "fair", "label": "Fair match"})
        self.assertIsNone(card["photo_crop_filename"])
        self.assertIsNone(card["state"])

    def test_tiers(self):
        for de, cls in ((0.5, "good"), (2, "good"), (3, "fair"), (5, "fair"), (9, "rough")):
            self.assertEqual(cards.match_tier(de)["cls"], cls)
        self.assertIsNone(cards.match_tier(None))

    def test_photo_only_and_physical_mix_variants_and_the_crop_name(self):
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only, photo_filename) "
                 "VALUES ('1-45', '2026-01-02', ?, 1, '1-45.png')", ING)
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only, physical_mix) "
                 "VALUES ('1-1', '2026-01-03', ?, 1, 1)", ING)
        a, b = self.do(cards.get_card, "1-45"), self.do(cards.get_card, "1-1")
        self.assertEqual((a["variant"], a["photo_crop_filename"]), ("photo_only", "1-45_crop.jpg"))
        self.assertEqual((b["variant"], b["photo_crop_filename"]), ("physical_mix", None))

    def test_the_latest_recipe_wins(self):
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json) VALUES ('1-9', '2026-02-02', '[]')")
        self.assertEqual(self.do(cards.get_card, "1-9")["ingredients"], [])


class CropTests(Base):
    def test_region_and_average(self):
        region, hex_value = cards.crop_region(self.big, 0, 0, 60)
        self.assertEqual((region.size, hex_value), ((60, 60), "#C8281E"))
        _, right = cards.crop_region(self.big, 60, 10, 40)
        self.assertEqual(right, "#1E5AB4")

    def test_the_square_is_clamped_to_the_photo(self):
        region, _ = cards.crop_region(self.big, 100, 60, 60)
        self.assertEqual(region.size, (20, 20))
        region, _ = cards.crop_region(self.big, -10, -10, 30)
        self.assertEqual(region.size, (20, 20))

    def test_a_square_outside_the_photo_is_refused(self):
        for crop in ((500, 500, 40), (0, 0, 0), (120, 0, 10)):
            with self.assertRaisesRegex(ValueError, "falls outside the photo"):
                cards.crop_region(self.big, *crop)

    def test_crop_and_measure_writes_an_srgb_jpeg_crop(self):
        out = self.dir / "o.jpg"
        self.assertEqual(cards.crop_and_measure(self.big, 0, 0, 60, out), "#C8281E")
        img = Image.open(out)
        self.assertEqual(img.size, (60, 60))
        self.assertIsNotNone(img.info.get("icc_profile"))

    def test_preview_image_is_shrunk_but_reports_the_natural_size(self):
        img, natural = cards.preview_image(self.big, max_side=60)
        self.assertEqual((natural, max(img.size), img.mode), ((120, 80), 60, "RGB"))
        img, natural = cards.preview_image(self.big)
        self.assertEqual(img.size, (120, 80))

    def test_both_preview_and_measuring_convert_to_srgb_first(self):
        from unittest import mock
        from colorbench.core import images
        with mock.patch.object(images, "to_srgb", wraps=images.to_srgb) as conv:
            cards.preview_image(self.big)
            cards.crop_region(self.big, 0, 0, 10)
        self.assertEqual(conv.call_count, 2)

    def test_preview_image_reads_tiff(self):
        tif = self.dir / "t.tif"
        Image.fromarray(np.full((10, 10, 3), 50, dtype="uint8")).save(tif)
        self.assertEqual(cards.preview_image(tif)[1], (10, 10))


class DecisionTests(Base):
    def test_keep_stamps_the_time_and_changes_nothing_else(self):
        self.sql("UPDATE recipes SET photo_filename = '1-9.png', measured_hex = '#111111', original_photo_filename = 'x.png'")
        res = self.do(cards.record_decision, "1-9", "keep", self.photos)
        state, photo, original, measured, when = self.recipe()
        self.assertEqual((state, photo, original, measured), ("keep", "1-9.png", "x.png", "#111111"))
        self.assertEqual((when, res["verified_at"]), (res["verified_at"], when))
        self.assertTrue(when)
        self.assertEqual(list(self.photos.iterdir()), [])

    def test_replace_keeps_the_photo_and_a_crop_and_measures_the_crop(self):
        res = self.do(cards.record_decision, "1-9", "replace", self.photos, photo=self.big, crop=(0, 0, 60))
        self.assertEqual((res["state"], res["photo_filename"], res["measured_hex"]), ("replace", "1-9.png", "#C8281E"))
        self.assertEqual(self.recipe()[:4], ("replace", "1-9.png", "a.png", "#C8281E"))
        self.assertEqual(sorted(p.name for p in self.photos.iterdir()), ["1-9.png", "1-9_crop.jpg"])
        self.assertEqual(Image.open(self.photos / "1-9_crop.jpg").size, (60, 60))
        self.assertEqual((self.photos / "1-9.png").read_bytes(), self.big.read_bytes())

    def test_a_new_photo_of_another_type_replaces_the_old_pair(self):
        self.do(cards.record_decision, "1-9", "replace", self.photos, photo=self.big, crop=(0, 0, 60))
        jpg = self.dir / "b.JPG"
        Image.fromarray(np.full((50, 50, 3), (90, 160, 40), dtype="uint8")).save(jpg, "JPEG")
        self.do(cards.record_decision, "1-9", "replace", self.photos, photo=jpg, crop=(0, 0, 50))
        self.assertEqual(sorted(p.name for p in self.photos.iterdir()), ["1-9.jpg", "1-9_crop.jpg"])
        self.assertEqual(self.recipe()[1:3], ("1-9.jpg", "b.JPG"))

    def test_a_photo_of_an_unlisted_type_is_kept_as_jpg(self):
        bmp = self.dir / "x.bmp"
        Image.fromarray(np.full((20, 20, 3), 90, dtype="uint8")).save(bmp)
        res = self.do(cards.record_decision, "1-9", "replace", self.photos, photo=bmp, crop=(0, 0, 10))
        self.assertEqual(res["photo_filename"], "1-9.jpg")
        self.assertEqual(sorted(p.name for p in self.photos.iterdir()), ["1-9.jpg", "1-9_crop.jpg"])

    def test_a_bad_photo_or_crop_leaves_everything_as_it_was(self):
        self.do(cards.record_decision, "1-9", "replace", self.photos, photo=self.big, crop=(0, 0, 60))
        before = (self.recipe(), {p.name: p.read_bytes() for p in self.photos.iterdir()})
        junk = self.dir / "junk.png"
        junk.write_bytes(b"nope")
        for photo, crop, pattern in ((junk, (0, 0, 10), "^could not read that photo"),
                                     (self.big, (0, 0, 0), "crop square is empty"),
                                     (self.big, (500, 500, 40), "could not read that photo -- the crop square falls"),
                                     (self.big, (0, 0), "crop position"),
                                     (self.big, ("a", 0, 5), "crop position"),
                                     (None, (0, 0, 10), "no photo was attached"),
                                     (self.dir / "missing.png", (0, 0, 10), "^could not read that photo")):
            with self.assertRaisesRegex(cards.CardError, pattern):
                self.do(cards.record_decision, "1-9", "replace", self.photos, photo=photo, crop=crop)
            self.assertEqual((self.recipe(), {p.name: p.read_bytes() for p in self.photos.iterdir()}), before, pattern)

    def test_refusals(self):
        for args, pattern in ((("1-9", "bogus"), "unrecognised"), (("9-999", "keep"), "no color numbered"),
                              (("1-45", "keep"), "has no recipe")):
            with self.assertRaisesRegex(cards.CardError, pattern):
                self.do(cards.record_decision, *args[:1], args[1], self.photos)

    def test_the_photos_folder_is_made_when_missing(self):
        target = self.dir / "new" / "photos"
        self.do(cards.record_decision, "1-9", "replace", target, photo=self.big, crop=(0, 0, 60))
        self.assertTrue((target / "1-9_crop.jpg").exists())


class ExportTests(Base):
    def export(self, number="1-9", force=False):
        return self.do(cards.export_card, number, self.cards, self.photos, force=force)

    def test_the_first_export_is_revision_one_and_is_logged(self):
        res = self.export()
        self.assertEqual((res["written"], res["revision"]), (True, 1))
        name = self.sql("SELECT name FROM colors WHERE number = '1-9'")[0][0]
        self.assertEqual(res["filename"], f"{name} rev1.pdf")
        self.assertTrue((self.cards / res["filename"]).read_bytes().startswith(b"%PDF"))
        self.assertEqual(self.sql("SELECT revision, filename FROM card_exports"), [(1, res["filename"])])
        self.assertEqual(self.sql("SELECT label FROM activity_log WHERE event_type = 'card_created'"), [(name,)])
        self.assertEqual(res["message"], f'Saved as "{res["filename"]}" in the cards folder.')

    def test_nothing_changed_means_nothing_written_unless_forced(self):
        first = self.export()
        again = self.export()
        self.assertEqual((again["written"], again["revision"], again["filename"]), (False, 1, first["filename"]))
        self.assertIn("No changes since the last export", again["message"])
        forced = self.export(force=True)
        self.assertEqual((forced["written"], forced["revision"]), (True, 1))
        self.assertEqual(len(self.sql("SELECT * FROM activity_log WHERE event_type = 'card_created'")), 2)

    def test_each_kind_of_change_makes_a_new_revision(self):
        self.export()
        steps = (("UPDATE colors SET name = 'Renamed' WHERE number = '1-9'", 2),
                 ("UPDATE colors SET hex_value = '#010203' WHERE number = '1-9'", 3),
                 ("UPDATE recipes SET ingredients_json = '[]' WHERE color_number = '1-9'", 4),
                 ("UPDATE recipes SET verification_state = 'keep' WHERE color_number = '1-9'", 5),
                 ("UPDATE recipes SET measured_hex = '#111111' WHERE color_number = '1-9'", 6))
        for q, rev in steps:
            self.sql(q)
            res = self.export()
            self.assertEqual((res["written"], res["revision"]), (True, rev), q)
        self.assertEqual(self.sql("SELECT revision, name_snapshot FROM card_exports"), [(6, "Renamed")])
        self.assertIn("Renamed rev6.pdf", [p.name for p in self.cards.iterdir()])

    def test_changes_that_do_not_show_on_the_card_do_not_count(self):
        self.export()
        self.sql("UPDATE recipes SET delta_e = 1.0, target_hex = '#000000' WHERE color_number = '1-9'")
        self.sql("UPDATE colors SET munsell = 'N 5' WHERE number = '1-9'")
        self.assertFalse(self.export()["written"])

    def test_refusals(self):
        with self.assertRaisesRegex(cards.CardError, "no color numbered 9-999"):
            self.export("9-999")
        with self.assertRaisesRegex(cards.CardError, "has no recipe"):
            self.export("1-45")
        self.assertFalse(self.cards.exists() and list(self.cards.iterdir()))

    def test_unsafe_names_become_safe_filenames(self):
        self.sql("UPDATE colors SET name = 'A/B: \"C\"?' WHERE number = '1-9'")
        res = self.export()
        self.assertNotIn("/", res["filename"])
        self.assertTrue((self.cards / res["filename"]).exists())

    def test_the_snapshot_is_the_same_for_text_and_parsed_ingredients(self):
        self.assertEqual(cards.card_snapshot("n", "#1", ING, "keep", None), cards.card_snapshot("n", "#1", json.loads(ING), "keep", None))
        self.assertNotEqual(cards.card_snapshot("n", "#1", ING, "keep", None), cards.card_snapshot("n", "#1", ING, "replace", None))


class PdfVariantTests(Base):
    """Every variant of the card draws without error and differs from the others."""

    def test_all_variants_render(self):
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only, photo_filename, measured_hex, "
                 "verified_at, original_photo_filename, achieved_hex, delta_e) VALUES ('1-45', '2026-01-02', ?, 1, '1-45.png', "
                 "'#445566', '2026-01-02T10:00:00', 'x.jpg', '#123D6B', 1.5)", ING)
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only, physical_mix, measured_hex, verified_at) "
                 "VALUES ('1-1', '2026-01-03', ?, 1, 1, '#778899', '2026-01-03T10:00:00')", ING)
        self.sql("INSERT INTO recipes (color_number, created_at, ingredients_json, photo_only) VALUES ('1-2', '2026-01-03', '[]', 1)")
        self.do(cards.record_decision, "1-9", "replace", self.photos, photo=self.big, crop=(0, 0, 60))
        shutil.copy2(self.photos / "1-9_crop.jpg", self.photos / "1-45_crop.jpg")
        sizes = {}
        for number in ("1-9", "1-45", "1-1", "1-2"):
            res = self.do(cards.export_card, number, self.cards, self.photos)
            sizes[number] = (self.cards / res["filename"]).stat().st_size
            self.assertGreater(sizes[number], 1000, number)
        self.assertEqual(len(set(sizes.values())), 4, sizes)

    def test_wrapped_text_stays_inside_its_width(self):
        class Canvas:
            lines = []
            def setFont(self, *a): pass
            def setFillColorRGB(self, *a): pass
            def drawString(self, x, y, text): self.lines.append((x, y, text))
        c = Canvas()
        end = card_pdf.draw_wrapped(c, "one two three four five six seven", 10, 100, "Times-Roman", 10, 60, (0, 0, 0))
        self.assertGreater(len(c.lines), 1)
        self.assertEqual(end, 100 - 13.5 * len(c.lines))
        self.assertEqual(card_pdf.draw_wrapped(c, "", 0, 55, "Times-Roman", 10, 60, (0, 0, 0)), 55)


if __name__ == "__main__":
    unittest.main()
