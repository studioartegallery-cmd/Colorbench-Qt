# rev 1.0
"""colorbench.core.measurement (Qt migration step 4o)."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import numpy as np
from PIL import Image

from color_guess import hex_to_lab
from colorbench.core import database, measurement as M
from fixture_db import fixture_db_path

SLOTS = [("1-9", "60"), ("1-45", "40")]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.cal, self.photos = self.dir / "cal", self.dir / "photos"
        self.photos.mkdir()

    def photo(self, name, rgb, fmt=None):
        p = self.dir / name
        Image.fromarray(np.full((10, 12, 3), rgb, dtype="uint8")).save(p, fmt)
        return p

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows

    def do(self, fn, *a, **k):
        with database.connection(self.db) as conn:
            return fn(conn, *a, **k)

    def color(self, number="1-9"):
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory = sqlite3.Row
            return dict(c.execute("SELECT * FROM colors WHERE number = ?", (number,)).fetchone())


class SnapshotTests(Base):
    def test_the_first_reading_freezes_the_catalog_value_and_later_ones_do_not(self):
        before = self.color()
        self.do(M.record_reading, "1-9", "#112233")
        c = self.color()
        self.assertEqual((c["electronic_hex"], c["electronic_munsell"]), (before["hex_value"], before["munsell"]))
        L, a, b = hex_to_lab(before["hex_value"])
        self.assertEqual((c["electronic_lab_l"], c["electronic_lab_a"], c["electronic_lab_b"]), (round(L, 2), round(a, 2), round(b, 2)))
        self.sql("UPDATE colors SET hex_value = '#000001' WHERE number = '1-9'")
        self.do(M.record_reading, "1-9", "#445566")
        self.assertEqual(self.color()["electronic_hex"], before["hex_value"], "never overwritten")


class RecordReadingTests(Base):
    def test_a_reading_with_its_own_lab(self):
        res = self.do(M.record_reading, "1-9", "a1b2c3", ("30", "5.123", "-9"))
        self.assertEqual((res["measured_hex"], res["measured_lab"]), ("#A1B2C3", {"L": 30.0, "a": 5.12, "b": -9.0}))
        c = self.color()
        self.assertEqual((c["measured_hex"], c["measured_lab_l"], c["measured_lab_a"], c["measured_lab_b"]), ("#A1B2C3", 30.0, 5.12, -9.0))
        self.assertEqual(c["measured_munsell"], res["measured_munsell"])
        self.assertEqual(c["verified_at"], res["verified_at"])
        self.assertEqual(res["electronic_hex"], c["electronic_hex"])

    def test_without_a_usable_lab_it_is_derived_from_the_hex(self):
        L, a, b = hex_to_lab("#445566")
        for lab in (None, ("500", "1", "2"), ("10", "x", "2"), ("10", "1"), (None, None, None)):
            res = self.do(M.record_reading, "1-9", "#445566", lab)
            self.assertEqual(res["measured_lab"], {"L": round(L, 2), "a": round(a, 2), "b": round(b, 2)}, lab)

    def test_bad_hex_and_unknown_color(self):
        for bad in ("zzz", "", None, "#12345", "#1234567"):
            with self.assertRaisesRegex(M.MeasurementError, "not a valid hex color"):
                self.do(M.record_reading, "1-9", bad)
        with self.assertRaisesRegex(M.MeasurementError, "no color numbered 9-999"):
            self.do(M.record_reading, "9-999", "#112233")
        self.assertIsNone(self.color()["measured_hex"])

    def test_the_photo_is_left_alone(self):
        self.do(M.record_photo, "1-9", self.photo("a.png", (10, 20, 30)), self.cal)
        self.do(M.record_reading, "1-9", "#112233")
        self.assertEqual(self.color()["calibration_photo_filename"], "1-9.png")
        self.assertTrue((self.cal / "1-9.png").exists())

    def test_normalise_hex(self):
        self.assertEqual(M.normalise_hex(" a1b2c3 "), "#A1B2C3")
        self.assertEqual(M.normalise_hex("#a1b2c3"), "#A1B2C3")
        self.assertIsNone(M.normalise_hex("a1b2c"))


class RecordPhotoTests(Base):
    def test_the_photo_is_measured_kept_and_recorded(self):
        res = self.do(M.record_photo, "1-9", self.photo("a.png", (200, 60, 40)), self.cal)
        self.assertEqual(res["measured_hex"], "#C83C28")
        self.assertEqual((self.cal / "1-9.png").read_bytes(), (self.dir / "a.png").read_bytes())
        c = self.color()
        self.assertEqual((c["measured_hex"], c["calibration_photo_filename"]), ("#C83C28", "1-9.png"))
        self.assertEqual(res["measured_munsell"], c["measured_munsell"])
        self.assertIsNotNone(c["electronic_hex"])
        self.assertEqual(sorted(p.name for p in self.cal.iterdir()), ["1-9.png"], "no temporary file is left")

    def test_a_new_photo_replaces_an_older_one_of_another_type(self):
        self.do(M.record_photo, "1-9", self.photo("a.png", (200, 60, 40)), self.cal)
        self.do(M.record_photo, "1-9", self.photo("b.jpg", (40, 60, 200), "JPEG"), self.cal)
        self.assertEqual(sorted(p.name for p in self.cal.iterdir()), ["1-9.jpg"])
        self.assertEqual(self.color()["calibration_photo_filename"], "1-9.jpg")

    def test_a_bad_photo_never_destroys_a_good_one(self):
        self.do(M.record_photo, "1-9", self.photo("a.png", (200, 60, 40)), self.cal)
        junk = self.dir / "junk.png"
        junk.write_bytes(b"nope")
        before = self.color()
        with self.assertRaisesRegex(M.MeasurementError, "^could not read that photo"):
            self.do(M.record_photo, "1-9", junk, self.cal)
        self.assertEqual(sorted(p.name for p in self.cal.iterdir()), ["1-9.png"])
        self.assertEqual(self.color()["measured_hex"], before["measured_hex"])

    def test_odd_extensions_are_saved_as_jpg_and_unknown_colors_refused(self):
        bmp = self.dir / "x.bmp"
        Image.fromarray(np.full((5, 5, 3), 90, dtype="uint8")).save(bmp)
        self.do(M.record_photo, "1-9", bmp, self.cal)
        self.assertEqual(self.color()["calibration_photo_filename"], "1-9.jpg")
        with self.assertRaisesRegex(M.MeasurementError, "no color numbered"):
            self.do(M.record_photo, "9-999", bmp, self.cal)


class CsvTests(unittest.TestCase):
    PLAIN = "name,D65_10_L,D65_10_a,D65_10_b,D65_10_hex\r\nx,50.1,2.2,-3.3,a1b2c3\r\n"
    PAIR = ("std_D65_10_L,std_D65_10_a,std_D65_10_b,std_D65_10_hex,smp_D65_10_L,smp_D65_10_a,smp_D65_10_b,smp_D65_10_hex\n"
            "50,1,2,#aabbcc,51,3,4,112233\n")

    def test_a_plain_reading(self):
        self.assertEqual(M.parse_colormuse_csv(self.PLAIN),
                         {"ok": True, "compare": False, "hex": "#A1B2C3", "L": "50.1", "a": "2.2", "b": "-3.3"})

    def test_a_standard_and_sample_pair(self):
        r = M.parse_colormuse_csv(self.PAIR)
        self.assertEqual((r["ok"], r["compare"]), (True, True))
        self.assertEqual(r["std"], {"L": "50", "a": "1", "b": "2", "hex": "#AABBCC"})
        self.assertEqual(r["smp"], {"L": "51", "a": "3", "b": "4", "hex": "#112233"})

    def test_problems(self):
        self.assertEqual(M.parse_colormuse_csv("")["error"], "That file has no data row.")
        self.assertEqual(M.parse_colormuse_csv("a,b\n")["error"], "That file has no data row.")
        self.assertIn("Couldn't find D65 10", M.parse_colormuse_csv("a,b\n1,2\n")["error"])
        bad = M.parse_colormuse_csv("D65_10_hex,D65_10_L\nnothex,1\n")
        self.assertEqual((bad["ok"], bad["hex"]), (True, None))

    def test_a_short_data_row_is_tolerated(self):
        r = M.parse_colormuse_csv("D65_10_L,D65_10_a,D65_10_b,D65_10_hex\n50,1\n")
        self.assertEqual((r["hex"], r["L"], r["b"]), (None, "50", None))

    def test_the_pair_wins_over_a_plain_column(self):
        text = self.PAIR.replace("std_D65_10_L", "D65_10_hex,std_D65_10_L").replace("50,1,2", "ffffff,50,1,2", 1)
        self.assertTrue(M.parse_colormuse_csv(text)["compare"])


class DeleteTests(Base):
    def test_restores_the_electronic_value_and_removes_everything(self):
        before = self.color()
        self.do(M.record_photo, "1-9", self.photo("a.png", (200, 60, 40)), self.cal)
        self.sql("UPDATE colors SET hex_value = '#C83C28', munsell = 'X 1/1' WHERE number = '1-9'")
        res = self.do(M.delete_calibration, "1-9", self.cal)
        self.assertEqual(res, {"hex_value": before["hex_value"], "munsell": before["munsell"]})
        c = self.color()
        for col in ("measured_hex", "measured_lab_l", "measured_munsell", "electronic_hex", "electronic_lab_l",
                    "electronic_munsell", "calibration_photo_filename", "verified_at"):
            self.assertIsNone(c[col], col)
        self.assertEqual((c["hex_value"], c["munsell"]), (before["hex_value"], before["munsell"]))
        self.assertEqual(list(self.cal.iterdir()), [])

    def test_without_a_snapshot_it_keeps_what_is_there(self):
        self.sql("UPDATE colors SET measured_hex = '#111111', hex_value = '#222222', munsell = 'N 2' WHERE number = '1-9'")
        res = self.do(M.delete_calibration, "1-9", self.cal)
        self.assertEqual(res, {"hex_value": "#222222", "munsell": "N 2"})
        self.assertIsNone(self.color()["measured_hex"])

    def test_a_missing_file_and_a_missing_color(self):
        self.sql("UPDATE colors SET calibration_photo_filename = 'gone.png' WHERE number = '1-9'")
        self.do(M.delete_calibration, "1-9", self.cal)
        with self.assertRaisesRegex(M.MeasurementError, "no color numbered 9-999"):
            self.do(M.delete_calibration, "9-999", self.cal)


class PhysicalMixTests(Base):
    def measured(self, number="1-9", photo=True):
        if photo:
            self.do(M.record_photo, number, self.photo("a.png", (200, 60, 40)), self.cal)
        else:
            self.do(M.record_reading, number, "#C83C28")

    def test_a_measured_card_from_a_photo(self):
        self.measured()
        ing = self.do(M.set_physical_mix, "1-9", SLOTS + [("", "")], self.cal, self.photos)
        self.assertEqual([i["number"] for i in ing], ["1-9", "1-45"])
        rec = self.sql("SELECT ingredients_json, photo_filename, measured_hex, verified_at, photo_only, physical_mix "
                       "FROM recipes WHERE color_number = '1-9'")[0]
        self.assertEqual(json.loads(rec[0]), ing)
        self.assertEqual((rec[1], rec[2], rec[4], rec[5]), ("1-9.png", "#C83C28", 1, 1))
        self.assertEqual(rec[3], self.color()["verified_at"])
        self.assertTrue((self.photos / "1-9.png").exists() and (self.photos / "1-9_crop.jpg").exists())
        self.assertTrue((self.cal / "1-9.png").exists(), "the calibration photo stays")

    def test_from_a_reading_there_is_no_photo(self):
        self.measured(photo=False)
        self.do(M.set_physical_mix, "1-9", SLOTS, self.cal, self.photos)
        self.assertIsNone(self.sql("SELECT photo_filename FROM recipes")[0][0])
        self.assertEqual(list(self.photos.iterdir()), [])

    def test_refusals(self):
        with self.assertRaisesRegex(M.MeasurementError, "no measured calibration data yet"):
            self.do(M.set_physical_mix, "1-9", SLOTS, self.cal, self.photos)
        self.measured(photo=False)
        with self.assertRaisesRegex(M.MeasurementError, "enter at least one ingredient"):
            self.do(M.set_physical_mix, "1-9", [("", ""), ("", "")], self.cal, self.photos)
        with self.assertRaises(M.MeasurementError):
            self.do(M.set_physical_mix, "1-9", [("9-999", "50")], self.cal, self.photos)
        with self.assertRaises(M.MeasurementError):
            self.do(M.set_physical_mix, "1-9", [("1-9", "x")], self.cal, self.photos)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM recipes")[0][0], 0)
        self.do(M.set_physical_mix, "1-9", SLOTS, self.cal, self.photos)
        with self.assertRaisesRegex(M.MeasurementError, "already has a recipe"):
            self.do(M.set_physical_mix, "1-9", SLOTS, self.cal, self.photos)
        with self.assertRaisesRegex(M.MeasurementError, "no color numbered"):
            self.do(M.set_physical_mix, "9-999", SLOTS, self.cal, self.photos)


if __name__ == "__main__":
    unittest.main()
