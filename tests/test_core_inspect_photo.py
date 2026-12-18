# rev 1.0
"""colorbench.core.inspect_photo (Qt migration step 4n)."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms

from colorbench.core import database, inspect_photo as I, mixing
from fixture_db import fixture_db_path

BRAND = "Golden Heavy Body"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.photos = self.dir / "photos"
        self.photos.mkdir()

    def photo(self, name, array, fmt=None, **kw):
        path = self.dir / name
        Image.fromarray(np.asarray(array).astype("uint8")).save(path, fmt, **kw)
        return path

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def accept(self, path, ingredients=(), name="", **kw):
        kw.setdefault("photos_dir", self.photos)
        with database.connection(self.db) as conn:
            return I.accept(conn, path, path.name, list(ingredients), "Acrylic", BRAND, name_override=name, **kw)

    def ingredients(self):
        with database.connection(self.db) as conn:
            return mixing.slots_to_ingredients(conn, [("1-9", "60"), ("1-45", "40")], "Acrylic")[0]


class MeasureTests(Base):
    def test_the_average_of_every_pixel(self):
        a = np.zeros((10, 20, 3)); a[:, :10] = (200, 0, 0); a[:, 10:] = (0, 100, 50)
        self.assertEqual(I.measure_image(self.photo("a.png", a)), "#643219")

    def test_a_flat_photo_is_exact(self):
        for fmt, name in (("PNG", "a.png"), ("WEBP", "a.webp"), ("TIFF", "a.tif")):
            kw = {"lossless": True} if fmt == "WEBP" else {}
            self.assertEqual(I.measure_image(self.photo(name, np.full((9, 9, 3), (40, 90, 160)), fmt, **kw)), "#285AA0", fmt)

    def test_an_embedded_profile_is_converted_not_ignored(self):
        path = self.dir / "p.png"
        img = Image.fromarray(np.full((8, 8, 3), (200, 60, 60), dtype="uint8"))
        lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        img.save(path, icc_profile=lab)
        self.assertEqual(I.measure_image(path), "#C83C3C", "an sRGB profile changes nothing")

    def test_measuring_and_the_display_copy_both_go_through_the_profile_conversion(self):
        from unittest import mock
        path = self.photo("p.png", np.full((8, 8, 3), (200, 60, 60)))
        with mock.patch.object(I.images, "to_srgb", wraps=I.images.to_srgb) as conv:
            I.measure_image(path)
            self.assertEqual(conv.call_count, 1)
            I.promote_photo(path, "1-5", self.photos)
            self.assertEqual(conv.call_count, 2)

    def test_unreadable_photos_raise(self):
        junk = self.dir / "junk.png"
        junk.write_bytes(b"nope")
        with self.assertRaises(I.images.IMAGE_ERRORS):
            I.measure_image(junk)
        with self.assertRaises(I.images.IMAGE_ERRORS):
            I.measure_image(self.dir / "missing.png")

    def test_crop_filename(self):
        self.assertEqual(I.crop_filename("129.png"), "129_crop.jpg")
        self.assertEqual(I.crop_filename("1-129.TIFF"), "1-129_crop.jpg")
        self.assertIsNone(I.crop_filename(""))
        self.assertIsNone(I.crop_filename(None))


class PromoteTests(Base):
    def test_keeps_the_original_and_a_jpeg_display_copy(self):
        src = self.photo("x.png", np.full((12, 12, 3), (10, 200, 10)))
        name = I.promote_photo(src, "1-5", self.photos)
        self.assertEqual(name, "1-5.png")
        self.assertEqual((self.photos / "1-5.png").read_bytes(), src.read_bytes())
        crop = Image.open(self.photos / "1-5_crop.jpg")
        self.assertEqual((crop.format, crop.size), ("JPEG", (12, 12)))
        self.assertTrue(src.exists(), "the source stays where it was")

    def test_the_photos_folder_is_made_when_missing(self):
        src = self.photo("x.png", np.full((6, 6, 3), 90))
        target = self.dir / "new" / "photos"
        I.promote_photo(src, "1-8", target)
        self.assertTrue((target / "1-8.png").exists() and (target / "1-8_crop.jpg").exists())

    def test_extensions_are_lowercased_and_odd_ones_become_jpg(self):
        src = self.photo("X.PNG", np.full((6, 6, 3), 90))
        self.assertEqual(I.promote_photo(src, "1-6", self.photos), "1-6.png")
        odd = self.dir / "photo.bmp"
        Image.fromarray(np.full((6, 6, 3), 90, dtype="uint8")).save(odd)
        self.assertEqual(I.promote_photo(odd, "1-7", self.photos), "1-7.jpg")


class AcceptTests(Base):
    def test_a_photo_only_color(self):
        path = self.photo("warm.png", np.full((20, 20, 3), (190, 120, 60)))
        res = self.accept(path, name="Warm Photo")
        self.assertTrue(res["ok"])
        self.assertEqual((res["name"], res["hex"]), ("Warm Photo", "#BE783C"))
        n = res["number"]
        color = self.sql("SELECT name, brand, family, hex_value, medium, is_custom_mix, in_brand_library FROM colors WHERE number = ?", n)[0]
        self.assertEqual(color[:2] + color[3:], ("Warm Photo", BRAND, "#BE783C", "Acrylic", 1, 1))
        rec = self.sql("SELECT ingredients_json, verification_state, photo_filename, original_photo_filename, measured_hex, photo_only, "
                       "achieved_hex, delta_e, verified_at FROM recipes WHERE color_number = ?", n)[0]
        self.assertEqual(rec[:8], ("[]", "replace", f"{n}.png", "warm.png", "#BE783C", 1, None, None))
        self.assertIsNotNone(rec[8])
        self.assertTrue((self.photos / f"{n}.png").exists() and (self.photos / f"{n}_crop.jpg").exists())
        log = self.sql("SELECT event_type, label FROM activity_log")
        self.assertIn(("color_added", f"Warm Photo ({BRAND})"), log)
        self.assertIn(("mix_saved", "Warm Photo"), log)
        self.assertEqual(self.sql("SELECT is_basic FROM colors WHERE number = ?", n)[0][0], 1, "joins the Palette if there is room")

    def test_with_a_recipe_the_achieved_color_and_delta_e_are_recomputed(self):
        path = self.photo("cool.png", np.full((20, 20, 3), (40, 90, 160)))
        ing = self.ingredients()
        res = self.accept(path, ing, name="Blue Mix")
        rec = self.sql("SELECT ingredients_json, achieved_hex, delta_e, photo_only FROM recipes WHERE color_number = ?", res["number"])[0]
        self.assertEqual(json.loads(rec[0]), ing)
        achieved = mixing.compute_mix(ing)
        self.assertEqual(rec[1], achieved)
        from solver import delta_e
        self.assertEqual(rec[2], round(delta_e("#285AA0", achieved), 1))
        self.assertEqual(rec[3], 1)

    def test_the_default_name_and_family_come_from_the_measured_color(self):
        from color_guess import hex_to_family
        from mix_naming import generate_mix_name
        path = self.photo("g.png", np.full((10, 10, 3), (90, 160, 40)))
        res = self.accept(path)
        fam = hex_to_family("#5AA028")
        self.assertEqual(res["name"], generate_mix_name("#5AA028", fam))
        self.assertEqual(self.sql("SELECT family FROM colors WHERE number = ?", res["number"])[0][0], fam)

    def test_family_override_only_when_valid(self):
        path = self.photo("g.png", np.full((10, 10, 3), (90, 160, 40)))
        res = self.accept(path, name="One", family_override=" Reds ")
        self.assertEqual(self.sql("SELECT family FROM colors WHERE number = ?", res["number"])[0][0], "reds")
        res = self.accept(path, name="Two", family_override="nonsense")
        self.assertNotEqual(self.sql("SELECT family FROM colors WHERE number = ?", res["number"])[0][0], "nonsense")

    def test_a_name_that_already_has_a_card_is_refused_not_renamed(self):
        path = self.photo("g.png", np.full((10, 10, 3), (90, 160, 40)))
        first = self.accept(path, name="Same Name")
        colors = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        files = sorted(p.name for p in self.photos.iterdir())
        res = self.accept(path, name="  same name ")
        self.assertEqual(res, {"ok": False, "duplicate": True, "existing_number": first["number"],
                               "existing_name": "Same Name", "proposed_name": "same name"})
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], colors)
        self.assertEqual(sorted(p.name for p in self.photos.iterdir()), files)

    def test_a_plain_library_color_with_the_same_name_does_not_count(self):
        name = self.sql("SELECT name FROM colors WHERE number = '1-9'")[0][0]
        res = self.accept(self.photo("g.png", np.full((10, 10, 3), 90)), name=name)
        self.assertTrue(res["ok"], "only colors that already have a recipe card block a name")

    def test_problems(self):
        res = self.accept(self.dir / "gone.png")
        self.assertEqual(res["ok"], False)
        self.assertIn("no longer there", res["error"])
        junk = self.dir / "junk.png"
        junk.write_bytes(b"nope")
        res = self.accept(junk)
        self.assertTrue(res["error"].startswith("could not read that photo -- "))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE is_custom_mix = 1")[0][0], 0)

    def test_save_to_project_follows_the_open_project_of_the_same_brand(self):
        self.sql("INSERT INTO projects (name, brand) VALUES ('Sunset', ?)", BRAND)
        self.sql("UPDATE settings SET active_project_id = 1")
        path = self.photo("g.png", np.full((10, 10, 3), (90, 160, 40)))
        res = self.accept(path, name="In P", save_to_project=True)
        self.assertEqual(res["added_to_project"], "Sunset")
        self.assertEqual(self.sql("SELECT color_number FROM project_colors"), [(res["number"],)])
        res = self.accept(path, name="Not In P")
        self.assertIsNone(res["added_to_project"])

    def test_the_original_name_is_trimmed_and_blank_means_none(self):
        path = self.photo("g.png", np.full((10, 10, 3), (90, 160, 40)))
        with database.connection(self.db) as conn:
            res = I.accept(conn, path, "  IMG_1.jpg ", [], "Acrylic", BRAND, name_override="A", photos_dir=self.photos)
            res2 = I.accept(conn, path, "  ", [], "Acrylic", BRAND, name_override="B", photos_dir=self.photos)
        self.assertEqual(self.sql("SELECT original_photo_filename FROM recipes WHERE color_number = ?", res["number"]), [("IMG_1.jpg",)])
        self.assertEqual(self.sql("SELECT original_photo_filename FROM recipes WHERE color_number = ?", res2["number"]), [(None,)])


if __name__ == "__main__":
    unittest.main()
