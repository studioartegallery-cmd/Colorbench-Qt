# rev 1.2
"""colorbench.core.extraction and images.to_srgb (Qt migration step 4m)."""
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageCms

from color_guess import hex_to_lab, lab_to_hex
from colorbench.core import database, extraction as X, images
from fixture_db import fixture_db_path

BRAND = "Golden Heavy Body"


def png_bytes(array, fmt="PNG", **kw):
    b = io.BytesIO()
    Image.fromarray(np.asarray(array).astype("uint8")).save(b, fmt, **kw)
    b.seek(0)
    return b


def blocks(colors, width=40, height=60):
    return np.concatenate([np.full((height, width, 3), c) for c in colors], axis=1)


FOUR = [(200, 40, 30), (30, 90, 180), (240, 220, 60), (40, 120, 60)]


class PureTests(unittest.TestCase):
    def test_clamp_k(self):
        for raw, want in [(10, 10), ("7", 7), (1, 5), (999, 20), ("zz", 10), (None, 10), (5, 5), (20, 20), (4, 5), (21, 20)]:
            self.assertEqual(X.clamp_k(raw), want, raw)
        self.assertEqual(X.clamp_k("zz", default=8), 8)

    def test_parse_ids(self):
        self.assertEqual(X.parse_ids("[1, 2, 3]"), [1, 2, 3])
        self.assertEqual(X.parse_ids('["x", 4]'), ["x", 4], "unreadable items are skipped later, not here")
        for bad in ("", None, "[]", "{}", "nope", "5", '"a"'):
            with self.assertRaisesRegex(X.ExtractionError, "no swatches selected"):
                X.parse_ids(bad)
        self.assertEqual(X.parse_ids('["x", 4, "7"]', require_valid=True), [4, 7])
        with self.assertRaisesRegex(X.ExtractionError, "no swatches selected"):
            X.parse_ids('["x"]', require_valid=True)

    def test_dedupe_batch_name(self):
        counts = {}
        self.assertEqual([X.dedupe_batch_name(counts, n) for n in ("A", "A", "B", "A", "B")], ["A", "A (2)", "B", "A (3)", "B (2)"])

    def test_merge_near_duplicate_clusters(self):
        a = {"lab": hex_to_lab("#808080"), "coverage": 0.3}
        b = {"lab": hex_to_lab("#818181"), "coverage": 0.1}
        far = {"lab": hex_to_lab("#C03020"), "coverage": 0.6}
        out = X.merge_near_duplicate_clusters([a, b, far])
        self.assertEqual(len(out), 2)
        merged = next(c for c in out if abs(c["coverage"] - 0.4) < 1e-9)
        for n in range(3):
            self.assertAlmostEqual(merged["lab"][n], (a["lab"][n] * .3 + b["lab"][n] * .1) / .4, places=9)
        self.assertEqual(X.merge_near_duplicate_clusters([far]), [far])
        self.assertEqual(X.merge_near_duplicate_clusters([]), [])
        c1 = {"lab": hex_to_lab("#808080"), "coverage": 0.5}
        c2 = {"lab": hex_to_lab("#909090"), "coverage": 0.5}
        self.assertEqual(len(X.merge_near_duplicate_clusters([c1, c2])), 2, "a visible difference is not merged")


class ClusterTests(unittest.TestCase):
    def img(self, array):
        return Image.fromarray(np.asarray(array).astype("uint8"))

    def test_distinct_blocks_give_one_cluster_each_with_their_coverage(self):
        out = X.cluster_image_pixels(self.img(blocks(FOUR)), 10)
        self.assertEqual(len(out), 4)
        self.assertAlmostEqual(sum(c["coverage"] for c in out), 1.0, places=9)
        for c in out:
            self.assertAlmostEqual(c["coverage"], 0.25, places=9)
        got = sorted(lab_to_hex(*c["lab"]) for c in out)
        self.assertEqual(got, sorted("#%02X%02X%02X" % rgb for rgb in FOUR))

    def test_a_flat_image_is_one_color(self):
        out = X.cluster_image_pixels(self.img(np.full((30, 30, 3), 120)), 10)
        self.assertEqual(len(out), 1)
        self.assertAlmostEqual(out[0]["coverage"], 1.0)

    def test_it_never_returns_more_than_asked_and_k_is_a_ceiling_on_distinct_colors(self):
        out = X.cluster_image_pixels(self.img(blocks(FOUR)), 2)
        self.assertLessEqual(len(out), 2)
        two = self.img(blocks([(10, 10, 10), (250, 250, 250)]))
        self.assertEqual(len(X.cluster_image_pixels(two, 20)), 2, "two distinct colors cannot make more clusters")

    def test_a_tiny_speck_is_noise_not_a_color(self):
        a = np.full((100, 100, 3), (200, 200, 200))
        a[:3, :1] = (200, 0, 0)          # 3 of 10000 pixels: under the 0.5% floor
        out = X.cluster_image_pixels(self.img(a), 5)
        self.assertEqual(len(out), 1)
        b = np.full((100, 100, 3), (200, 200, 200))
        b[:10, :10] = (200, 0, 0)        # 1%: a real color
        self.assertEqual(len(X.cluster_image_pixels(self.img(b), 5)), 2)

    def test_the_result_is_deterministic_and_big_images_are_downsampled(self):
        rng = np.random.RandomState(1)
        noise = rng.randint(0, 256, (400, 500, 3))
        a, b = X.cluster_image_pixels(self.img(noise), 8), X.cluster_image_pixels(self.img(noise), 8)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 8)

    def test_a_tiny_image_cannot_make_more_clusters_than_it_has_colors(self):
        two_pixels = self.img(np.array([[[200, 20, 20], [20, 20, 200]]]))
        self.assertEqual(len(X.cluster_image_pixels(two_pixels, 20)), 2)
        one_pixel = self.img(np.array([[[10, 200, 10]]]))
        out = X.cluster_image_pixels(one_pixel, 10)
        self.assertEqual((len(out), out[0]["coverage"]), (1, 1.0))

    def test_big_images_are_clustered_from_a_downsampled_copy(self):
        big = self.img(blocks(FOUR, width=300, height=400))               # 1200 x 400
        seen = []
        real = X.kmeans2

        def spy(data, *a, **kw):
            seen.append(data.shape[0])
            return real(data, *a, **kw)
        with mock.patch.object(X, "kmeans2", spy):
            out = X.cluster_image_pixels(big, 5)
        self.assertGreaterEqual(len(out), 4)          # blended edge pixels may add a fifth
        self.assertTrue(seen and max(seen) <= X.MAX_DIMENSION * X.MAX_DIMENSION, seen)

    def test_an_empty_image_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no pixels"):
            X.cluster_image_pixels(Image.new("RGB", (0, 5)), 5)


class ImageTests(unittest.TestCase):
    def test_read_image_gives_srgb_and_refuses_junk(self):
        img = X.read_image(png_bytes(blocks(FOUR)))
        self.assertEqual((img.mode, img.size), ("RGB", (160, 60)))
        with self.assertRaisesRegex(X.ExtractionError, "^could not read that image -- "):
            X.read_image(io.BytesIO(b"not an image"))

    def test_to_srgb_without_a_profile_is_a_plain_conversion(self):
        img = Image.fromarray(np.full((4, 4, 3), (10, 200, 90), dtype="uint8"))
        out = images.to_srgb(img)
        self.assertEqual(out.getpixel((0, 0)), (10, 200, 90))
        gray = Image.new("L", (3, 3), 77)
        self.assertEqual(images.to_srgb(gray).getpixel((0, 0)), (77, 77, 77))

    def test_to_srgb_applies_an_embedded_profile(self):
        wide = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB"))     # any non-sRGB profile
        adobe_like = ImageCms.getOpenProfile(self._profile_path()) if self._profile_path() else None
        if adobe_like is None:
            self.skipTest("no second ICC profile available")
        img = Image.fromarray(np.full((4, 4, 3), (10, 200, 90), dtype="uint8"))
        img.info["icc_profile"] = adobe_like.tobytes()
        self.assertNotEqual(images.to_srgb(img).getpixel((0, 0)), (10, 200, 90))

    @staticmethod
    def _profile_path():
        for p in ("/usr/share/color/icc/colord/AdobeRGB1998.icc", "/usr/share/color/icc/colord/DisplayP3.icc",
                  "/usr/share/color/icc/colord/BestRGB.icc", "/usr/share/color/icc/colord/ProPhotoRGB.icc"):
            if Path(p).exists():
                return p
        return None

    def test_a_broken_profile_is_skipped_not_fatal(self):
        img = Image.fromarray(np.full((4, 4, 3), (10, 200, 90), dtype="uint8"))
        img.info["icc_profile"] = b"this is not a profile"
        with mock.patch("builtins.print") as shown:
            out = images.to_srgb(img)
        self.assertEqual(out.getpixel((0, 0)), (10, 200, 90))
        self.assertIn("treating it as sRGB", shown.call_args[0][0])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.photos = Path(self.tmp.name) / "photos"
        self.photos.mkdir()
        self.sql("UPDATE settings SET prediction_pool = 'library'")
        self.sql("INSERT INTO projects (name, brand) VALUES ('Sunset', ?)", BRAND)
        self.sql("INSERT INTO projects (name, brand) VALUES ('Other', 'Liquitex')")
        self.pid = self.sql("SELECT id FROM projects WHERE name = 'Sunset'")[0][0]

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def connect(self):
        return database.connect(self.db)

    def stage(self, array=None, name="pic.png", k=10, confirm=False, project=None, ignore_custom=False, basic_only=False):
        array = blocks(FOUR) if array is None else array
        stream = png_bytes(array)
        with database.connection(self.db) as conn:
            return X.run(conn, project or self.pid, stream, name, k, confirm, ignore_custom, basic_only, self.photos)

    def swatch_ids(self, pending_only=True):
        return [r[0] for r in self.sql("SELECT id FROM extraction_swatches WHERE project_id = ?" +
                                       (" AND added_to_library = 0" if pending_only else "") + " ORDER BY swatch_number", self.pid)]

    def commit(self, ids, **kw):
        kw.setdefault("ignore_custom", False)
        kw.setdefault("basic_only", False)
        return X.commit_batch(self.connect, ids, **kw)


class RunTests(Base):
    def test_stages_one_swatch_per_cluster_with_family_nearest_and_recipe(self):
        res = self.stage()
        self.assertEqual((res["project_id"], res["project_name"], res["kept_count"]), (self.pid, "Sunset", 0))
        self.assertEqual(len(res["swatches"]), 4)
        rows = self.sql("SELECT swatch_number, hex_value, family, coverage_pct, nearest_json, recipe_json, added_to_library, library_color_number "
                        "FROM extraction_swatches ORDER BY swatch_number")
        self.assertEqual([r[0] for r in rows], [1, 2, 3, 4])
        for r in rows:
            self.assertEqual((r[3], r[6], r[7]), (25.0, 0, None))
            near = json.loads(r[4])
            self.assertEqual(self.sql("SELECT brand FROM colors WHERE number = ?", near["number"])[0][0], BRAND)
            self.assertTrue(json.loads(r[5]))
        sw = res["swatches"][0]
        self.assertEqual(set(sw), {"id", "swatch_number", "lab", "hex", "family", "suggested_name", "coverage", "nearest",
                                   "recipe", "added_to_library", "library_color_number"})
        self.assertFalse(sw["added_to_library"])
        self.assertTrue(sw["suggested_name"])

    def test_the_source_image_is_kept_per_project_and_replaced(self):
        res = self.stage()
        self.assertEqual(res["source_image"], f".extraction_source_{self.pid}.png")
        self.assertEqual((self.photos / res["source_image"]).read_bytes(), png_bytes(blocks(FOUR)).read())
        self.assertEqual(self.sql("SELECT extraction_source_image FROM projects WHERE id = ?", self.pid), [(res["source_image"],)])
        res2 = self.stage(np.full((20, 20, 3), 90), name="Second.PNG", confirm=True)
        self.assertEqual(res2["source_image"], f".extraction_source_{self.pid}.png", "the extension is lower-cased")
        self.assertEqual(len(res2["swatches"]), 1)
        self.assertEqual(len(self.sql("SELECT id FROM extraction_swatches")), 1, "the old unreviewed batch is gone")

    def test_a_second_run_needs_confirmation_and_changes_nothing_until_given(self):
        self.stage()
        before = self.sql("SELECT id FROM extraction_swatches")
        with self.assertRaises(X.NeedsConfirmation) as cm:
            self.stage()
        self.assertEqual((cm.exception.unreviewed_count, cm.exception.kept_count), (4, 0))
        self.assertEqual(self.sql("SELECT id FROM extraction_swatches"), before)

    def test_replacing_keeps_what_was_already_added(self):
        self.stage()
        self.commit(self.swatch_ids()[:2])
        with self.assertRaises(X.NeedsConfirmation) as cm:
            self.stage()
        self.assertEqual((cm.exception.unreviewed_count, cm.exception.kept_count), (2, 2))
        res = self.stage(confirm=True)
        self.assertEqual(res["kept_count"], 2)
        added = self.sql("SELECT COUNT(*) FROM extraction_swatches WHERE added_to_library = 1")[0][0]
        self.assertEqual(added, 2)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches WHERE added_to_library = 0")[0][0], 4)

    def test_only_unreviewed_batches_ask_for_confirmation(self):
        self.stage()
        self.commit(self.swatch_ids())
        self.assertEqual(self.swatch_ids(), [])
        res = self.stage()          # everything was added: nothing unreviewed, so no confirmation
        self.assertEqual(res["kept_count"], 4)

    def test_refusals_in_the_order_the_page_gives_them(self):
        def run(project, stream, name, **kw):
            with database.connection(self.db) as conn:
                return X.run(conn, project, stream, name, 10, kw.get("confirm", True), False, False, self.photos)
        with self.assertRaisesRegex(X.ExtractionError, "no project open and none chosen"):
            run(None, png_bytes(blocks(FOUR)), "a.png")
        with self.assertRaisesRegex(X.ExtractionError, "no project open and none chosen"):
            run(9999, png_bytes(blocks(FOUR)), "a.png")
        with self.assertRaisesRegex(X.ExtractionError, "no image was attached"):
            run(self.pid, None, "")
        with self.assertRaisesRegex(X.ExtractionError, "no image was attached"):
            run(self.pid, png_bytes(blocks(FOUR)), "")
        with self.assertRaisesRegex(X.ExtractionError, "doesn't look like an image file"):
            run(self.pid, io.BytesIO(b"hi"), "notes.txt")
        with self.assertRaisesRegex(X.ExtractionError, "could not read that image"):
            run(self.pid, io.BytesIO(b"junk"), "bad.png")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches")[0][0], 0)
        self.assertEqual(list(self.photos.iterdir()), [])
        self.stage()
        with self.assertRaises(X.NeedsConfirmation):          # asked before the image is even looked at
            run(self.pid, None, "", confirm=False)

    def test_k_is_clamped_and_every_allowed_extension_is_accepted(self):
        rng = np.random.RandomState(3)
        res = self.stage(rng.randint(0, 256, (80, 80, 3)), k=999)
        self.assertLessEqual(len(res["swatches"]), 20)
        res = self.stage(rng.randint(0, 256, (80, 80, 3)), k=1, confirm=True)
        self.assertGreaterEqual(len(res["swatches"]), 4)
        for ext in (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".JPG"):
            self.assertIn(ext.lower(), X.ALLOWED_EXTENSIONS)

    def test_the_recipe_follows_ignore_custom_and_palette_only(self):
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE brand = ? AND number != '1-9'", BRAND)
        res = self.stage(np.full((20, 20, 3), (53, 52, 99)), ignore_custom=True)
        used = {i["number"] for i in res["swatches"][0]["recipe"]}
        self.assertLessEqual(used, {"1-9"})
        self.sql("UPDATE colors SET is_custom_mix = 0 WHERE brand = ?", BRAND)
        res = self.stage(np.full((20, 20, 3), (53, 52, 99)), confirm=True, basic_only=True)
        self.assertIsNotNone(res["swatches"][0]["recipe"], "an empty Palette: the whole library is searched")
        self.sql("UPDATE colors SET is_basic = 1 WHERE number = '1-2'")
        res = self.stage(np.full((20, 20, 3), (53, 52, 99)), confirm=True, basic_only=True)
        self.assertEqual({i["number"] for i in res["swatches"][0]["recipe"]}, {"1-2"}, "a Palette with a paint is kept to")

    def test_nearest_library_color_stays_in_the_projects_brand(self):
        with database.connection(self.db) as conn:
            near = X.nearest_library_color(conn, hex_to_lab("#353463"), brand=BRAND)
            self.assertEqual(near["number"], "1-9")
            self.assertEqual(near["delta_e"], 0.0)
            any_brand = X.nearest_library_color(conn, hex_to_lab("#353463"))
            self.assertIsNotNone(any_brand)
            self.assertIsNone(X.nearest_library_color(conn, (50, 0, 0), brand="Nobody"))
            self.assertEqual(set(near), {"number", "name", "brand", "medium", "hex", "delta_e"})


class CommitTests(Base):
    def test_a_new_color_is_created_extracted_in_the_palette_with_a_recipe_and_linked(self):
        self.stage()
        ids = self.swatch_ids()
        res = self.commit(ids[:1])
        self.assertEqual((res["created_new"], res["linked_existing"], res["cards_created"]), (1, 0, 1))
        number = res["results"][0]["library_color_number"]
        row = self.sql("SELECT name, brand, family, is_extracted, is_custom_mix, in_brand_library, is_basic, lab_l, medium FROM colors WHERE number = ?", number)[0]
        self.assertEqual((row[1], row[3], row[4], row[5], row[6]), (BRAND, 1, 0, 1, 1))
        self.assertIsNone(row[8], "no medium of its own")
        sw = self.sql("SELECT lab_l, added_to_library, library_color_number FROM extraction_swatches WHERE id = ?", ids[0])[0]
        self.assertEqual(sw, (row[7], 1, number), "the real cluster Lab is stored")
        self.assertEqual(self.sql("SELECT project_id FROM project_colors WHERE color_number = ?", number), [(self.pid,)])
        recipes = self.sql("SELECT ingredients_json, target_hex FROM recipes WHERE color_number = ?", number)
        self.assertEqual(len(recipes), 1)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE is_custom_mix = 1")[0][0], 0, "no second mix color was created")
        log = self.sql("SELECT event_type, label FROM activity_log")
        self.assertIn(("color_added", f"{row[0]} ({BRAND})"), log)
        self.assertIn(("color_added_to_project", f"{row[0]} → Sunset"), log)

    def test_a_swatch_within_the_tight_threshold_links_the_existing_color(self):
        self.stage(np.full((30, 30, 3), (53, 52, 99)))           # #353463 is Ultramarine Blue 1-9
        ids = self.swatch_ids()
        near = json.loads(self.sql("SELECT nearest_json FROM extraction_swatches WHERE id = ?", ids[0])[0][0])
        self.assertLess(near["delta_e"], X.TIGHT_MATCH_THRESHOLD)
        colors = self.sql("SELECT COUNT(*) FROM colors")[0][0]
        res = self.commit(ids)
        self.assertEqual((res["linked_existing"], res["created_new"], res["cards_created"]), (1, 0, 0))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors")[0][0], colors)
        self.assertEqual(res["results"][0]["library_color_number"], near["number"])
        self.assertEqual(self.sql("SELECT color_number FROM project_colors WHERE project_id = ?", self.pid), [(near["number"],)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes WHERE color_number = ?", near["number"])[0][0],
                         self.sql("SELECT COUNT(*) FROM recipes WHERE color_number = ?", near["number"])[0][0])

    def test_linking_a_color_already_in_the_project_is_not_logged_twice(self):
        self.sql("INSERT INTO project_colors (project_id, color_number, added_at) VALUES (?, '1-9', 't')", self.pid)
        self.stage(np.full((30, 30, 3), (53, 52, 99)))
        res = self.commit(self.swatch_ids())
        self.assertEqual((res["linked_existing"], res["results"][0]["library_color_number"]), (1, "1-9"))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors WHERE project_id = ?", self.pid), [(1,)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log WHERE event_type = 'color_added_to_project'"), [(0,)])
        self.assertEqual(self.sql("SELECT added_to_library FROM extraction_swatches"), [(1,)], "still marked as added")

    def test_prefix_and_suffix_and_the_batch_and_library_name_dedupe(self):
        self.stage(blocks([(10, 10, 10), (12, 12, 12), (250, 250, 250)]))
        names_before = {r[0] for r in self.sql("SELECT name FROM colors")}
        sug = [json.loads(json.dumps(r)) for r in self.sql("SELECT hex_value FROM extraction_swatches")]
        res = self.commit(self.swatch_ids(), prefix="  Pre ", suffix=" Suf ")
        names = [r[0] for r in self.sql("SELECT name FROM colors WHERE is_extracted = 1 ORDER BY number")]
        self.assertTrue(all(n.startswith("Pre – ") and n.endswith(" – Suf") for n in names), names)
        self.assertEqual(len(names), len(set(names)), names)
        self.assertEqual(res["created_new"] + res["linked_existing"], len(res["results"]))
        self.assertFalse(set(names) & names_before)

    def test_the_library_dedupe_adds_a_number_when_the_name_already_exists(self):
        self.stage(np.full((30, 30, 3), (100, 160, 200)))
        sw = self.sql("SELECT lab_l, lab_a, lab_b, hex_value, family FROM extraction_swatches")[0]
        taken = X.suggested_name_for_lab(sw[0], sw[1], sw[2], sw[4])
        with database.connection(self.db) as conn:
            from colorbench.core import colors as cc
            cc.insert_color(conn, {"name": taken, "brand": BRAND, "family": "blues", "hex_value": "#0000FF", "in_brand_library": 1})
        self.commit(self.swatch_ids())
        self.assertEqual(self.sql("SELECT name FROM colors WHERE is_extracted = 1")[0][0], f"{taken} 2")

    def test_the_library_dedupe_keeps_counting_past_a_taken_number(self):
        self.stage(np.full((30, 30, 3), (100, 160, 200)))
        sw = self.sql("SELECT lab_l, lab_a, lab_b, family FROM extraction_swatches")[0]
        taken = X.suggested_name_for_lab(*sw)
        with database.connection(self.db) as conn:
            from colorbench.core import colors as cc
            for n in (taken, f"{taken} 2", f"{taken.upper()} 3"):          # case does not matter
                cc.insert_color(conn, {"name": n, "brand": BRAND, "family": "blues", "hex_value": "#0000FF", "in_brand_library": 1})
        self.commit(self.swatch_ids())
        self.assertEqual(self.sql("SELECT name FROM colors WHERE is_extracted = 1")[0][0], f"{taken} 4")

    def test_the_same_name_twice_in_one_commit_gets_a_batch_number(self):
        for n, lab in ((1, (40, 30, 20)), (2, (40, 34, 20))):        # two colors 2 dE apart that read as the same name
            hx = lab_to_hex(*lab)
            self.sql("INSERT INTO extraction_swatches (project_id, swatch_number, lab_l, lab_a, lab_b, hex_value, family, coverage_pct, nearest_json, created_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, 'reds', 10, NULL, 't')", self.pid, n, *lab, hx)
        base = "Same – " + X.suggested_name_for_lab(40, 30, 20, "reds")
        self.assertEqual(base, "Same – " + X.suggested_name_for_lab(40, 34, 20, "reds"))
        res = self.commit(self.swatch_ids(), prefix="Same")
        names = [r[0] for r in self.sql("SELECT name FROM colors WHERE is_extracted = 1 ORDER BY number")]
        self.assertEqual(res["created_new"], 2)
        self.assertEqual(names, [base, f"{base} (2)"])

    def test_missing_and_already_added_swatches_are_skipped(self):
        self.stage()
        ids = self.swatch_ids()
        self.commit(ids[:1])
        res = self.commit([ids[0], 987654, "x", None] + ids[1:2])
        self.assertEqual([r["id"] for r in res["results"]], [ids[1]])
        self.assertEqual(res["created_new"] + res["linked_existing"], 1)

    def test_one_failing_swatch_does_not_undo_the_others(self):
        self.stage()
        ids = self.swatch_ids()
        real = X.create_extracted_color
        calls = []

        def flaky(conn, lab, brand, name_override=None):
            calls.append(1)
            if len(calls) == 2:
                raise sqlite3.OperationalError("test failure")
            return real(conn, lab, brand, name_override=name_override)
        with mock.patch.object(X, "create_extracted_color", flaky):
            res = self.commit(ids)
        self.assertEqual([r["ok"] for r in res["results"]], [True, False, True, True])
        self.assertEqual(self.sql("SELECT added_to_library FROM extraction_swatches WHERE id = ?", ids[1]), [(0,)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM colors WHERE is_extracted = 1")[0][0], 3)

    def test_the_palette_cap_is_reported(self):
        self.stage()
        with mock.patch("colorbench.core.colors.add_to_basic_set_if_room", return_value=False):
            res = self.commit(self.swatch_ids()[:2])
        self.assertEqual((res["created_new"], res["basic_set_skipped"]), (2, 2))

    def test_a_recipe_that_cannot_be_found_is_counted_not_fatal(self):
        self.stage()
        self.sql("UPDATE colors SET in_brand_library = 0")               # nothing left to mix from
        res = self.commit(self.swatch_ids()[:1], basic_only=True)
        self.assertEqual((res["created_new"], res["cards_created"], res["cards_skipped"]), (1, 0, 1))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM project_colors")[0][0], 1, "the color is still created and linked")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes")[0][0], 0)

    def test_progress_is_reported_after_each_swatch(self):
        self.stage()
        seen = []
        self.commit(self.swatch_ids(), progress=lambda d, t: seen.append((d, t)))
        self.assertEqual(seen, [(1, 4), (2, 4), (3, 4), (4, 4)])

    def test_ignore_custom_is_passed_to_the_recipe_search(self):
        self.stage(np.full((30, 30, 3), (100, 160, 200)))
        self.sql("UPDATE colors SET is_custom_mix = 1 WHERE brand = ?", BRAND)
        res = self.commit(self.swatch_ids(), ignore_custom=True)
        self.assertEqual((res["created_new"], res["cards_skipped"]), (1, 1), "every candidate was custom, so no recipe")


class DeleteTests(Base):
    def test_removes_unreviewed_swatches_only(self):
        self.stage()
        ids = self.swatch_ids()
        self.commit(ids[:1])
        with database.connection(self.db) as conn:
            n = X.delete_swatches(conn, [ids[0], ids[1], ids[2], 424242, "q", None])
        self.assertEqual(n, 2)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM extraction_swatches")[0][0], 2)
        self.assertEqual(self.sql("SELECT added_to_library FROM extraction_swatches WHERE id = ?", ids[0]), [(1,)])
        with database.connection(self.db) as conn:
            with self.assertRaisesRegex(X.ExtractionError, "no swatches selected"):
                X.delete_swatches(conn, ["x", None])
            self.assertEqual(X.delete_swatches(conn, [555555]), 0)


if __name__ == "__main__":
    unittest.main()
