# rev 1.0
"""Tests for colorbench/core/validation.py and housekeeping.py."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from colorbench.core import housekeeping
from colorbench.core.validation import finite_float, normalize_hex, require_hex


class NormalizeHexTests(unittest.TestCase):
    def test_valid_forms(self):
        for given, expected in [
            ("#a1b2c3", "#A1B2C3"), ("A1B2C3", "#A1B2C3"), ("  #ffffff ", "#FFFFFF"),
            ("#f80", "#FF8800"), ("f80", "#FF8800"), ("#000000", "#000000"),
        ]:
            self.assertEqual(normalize_hex(given), expected, given)

    def test_invalid_forms(self):
        for bad in ["", "#", "ZZZ", "#GG0000", "#12345", "#1234567", "12 34 56", "#fff;", None, 123, [], "red"]:
            self.assertIsNone(normalize_hex(bad), repr(bad))

    def test_require_hex_raises(self):
        self.assertEqual(require_hex("abc"), "#AABBCC")
        with self.assertRaises(ValueError):
            require_hex("nope")


class FiniteFloatTests(unittest.TestCase):
    def test_accepts_numbers(self):
        self.assertEqual(finite_float("12.5"), 12.5)
        self.assertEqual(finite_float(3), 3.0)
        self.assertEqual(finite_float(" -4 "), -4.0)

    def test_rejects_non_finite_and_garbage(self):
        for bad in ["nan", "NaN", "inf", "-inf", "Infinity", "", "abc", None, True, [], float("nan"), float("inf")]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                finite_float(bad)

    def test_range(self):
        self.assertEqual(finite_float("50", 0, 100), 50.0)
        with self.assertRaises(ValueError):
            finite_float("-1", 0, 100)
        with self.assertRaises(ValueError):
            finite_float("101", 0, 100)


class HousekeepingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _file(self, name, age_seconds):
        path = self.dir / name
        path.write_bytes(b"x")
        old = time.time() - age_seconds
        os.utime(path, (old, old))
        return path

    def test_removes_only_stale_temp_files(self):
        stale_inspect = self._file(".inspect_" + "a" * 32 + ".tif", 2 * housekeeping.DAY)
        fresh_inspect = self._file(".inspect_" + "b" * 32 + ".png", 60)
        stale_upload = self._file(".10-5.uploading.jpg", 2 * housekeeping.HOUR)
        fresh_upload = self._file(".10-6.uploading.jpg", 60)
        real_photo = self._file("10-5.jpg", 10 * housekeeping.DAY)
        real_crop = self._file("10-5_crop.jpg", 10 * housekeeping.DAY)
        extraction = self._file(".extraction_source_3.png", 10 * housekeeping.DAY)
        removed = housekeeping.sweep(self.dir, housekeeping.PHOTO_TEMP_RULES)
        self.assertCountEqual(removed, [stale_inspect, stale_upload])
        for kept in (fresh_inspect, fresh_upload, real_photo, real_crop, extraction):
            self.assertTrue(kept.exists(), kept.name)

    def test_backup_staging_files(self):
        stale = self._file(".restore-" + "c" * 32 + ".db", 3 * housekeeping.HOUR)
        backup = self._file("colorbench-2026-01-01_00-00-00_000001-manual.db", 30 * housekeeping.DAY)
        housekeeping.sweep(self.dir, housekeeping.BACKUP_TEMP_RULES)
        self.assertFalse(stale.exists())
        self.assertTrue(backup.exists(), "a real backup must never be swept")

    def test_missing_folder_and_subfolders_are_safe(self):
        self.assertEqual(housekeeping.sweep(self.dir / "nope", housekeeping.PHOTO_TEMP_RULES), [])
        sub = self.dir / ".inspect_dir"
        sub.mkdir()
        self.assertEqual(housekeeping.sweep(self.dir, housekeeping.PHOTO_TEMP_RULES), [])
        self.assertTrue(sub.exists())


if __name__ == "__main__":
    unittest.main()
