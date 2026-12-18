# rev 1.0
"""Bad input produces a clean refusal, not a crash or a leaked temp file (hex values, non-finite numbers, oversized or
corrupt photos, project cleanup). Runs the core against a copy of the fixture database."""
import io
import shutil
import sqlite3
import struct
import tempfile
import unittest
import zlib
from contextlib import closing
from pathlib import Path

from PIL import Image

from colorbench.core import color_edit, database, images, inspect_photo, measurement, projects
from fixture_db import fixture_db_path


def _png_header_only(width, height):
    """A PNG that claims width x height pixels (header only, nothing to decode)."""
    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


class HardeningTests(unittest.TestCase):
    def setUp(self):
        images.configure_pillow()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db = root / "colorbench.db"
        shutil.copy2(fixture_db_path(), self.db)
        self.photos = root / "photos"; self.photos.mkdir()
        self.calibration = root / "calibration"; self.calibration.mkdir()

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall(); c.commit(); return rows

    # --- hex validation --------------------------------------------------
    def test_a_bad_hex_is_an_error_on_the_hex_field(self):
        for bad in ("ZZZ", "#12345", "nothex"):
            parsed = color_edit.parse_form({"name": "Bad Hex Test", "hex_value": bad})
            self.assertIn("hex_value", parsed.errors, bad)
            self.assertNotIn("hex_value", parsed.updates, bad)

    def test_shorthand_hex_is_accepted_and_normalised(self):
        parsed = color_edit.parse_form({"name": "Short Hex Test", "hex_value": "f80"})
        self.assertEqual((parsed.errors, parsed.updates["hex_value"]), ({}, "#FF8800"))

    def test_hex_is_required_for_a_new_color_only_when_asked(self):
        self.assertIn("hex_value", color_edit.parse_form({"name": "x"}, require_hex=True).errors)
        self.assertEqual(color_edit.parse_form({"name": "x"}).errors, {})

    # --- non-finite numbers ---------------------------------------------
    def test_lab_to_hex_rejects_nan_inf_and_out_of_range(self):
        for L, a, b in (("nan", "0", "0"), ("50", "inf", "0"), ("500", "0", "0"), ("", "", "")):
            with self.assertRaises(ValueError, msg=(L, a, b)):
                color_edit.hex_from_lab(L, a, b)
        self.assertRegex(color_edit.hex_from_lab("50", "10", "-10"), r"^#[0-9A-F]{6}$")

    def test_a_reading_with_a_nan_lab_falls_back_to_the_hex(self):
        with database.connection(self.db) as conn:
            measurement.record_reading(conn, "6-1", "#336699", ("nan", "1", "2"))
        lab = self.sql("SELECT measured_lab_l, measured_lab_a, measured_lab_b FROM colors WHERE number='6-1'")[0]
        self.assertTrue(all(v == v and abs(v) < 1000 for v in lab), lab)
        self.assertNotEqual(lab, (None, None, None))

    # --- uploads --------------------------------------------------------
    def test_decompression_bomb_is_a_clean_error(self):
        bomb = self.photos / "bomb.png"
        bomb.write_bytes(_png_header_only(30000, 30000))      # claims 900 megapixels
        with self.assertRaises(images.IMAGE_ERRORS):
            inspect_photo.measure_image(bomb)

    def test_calibration_bomb_is_refused_and_leaves_no_temp_file(self):
        bomb = self.photos / "bomb.png"
        bomb.write_bytes(_png_header_only(30000, 30000))
        with database.connection(self.db) as conn:
            with self.assertRaises(measurement.MeasurementError):
                measurement.record_photo(conn, "6-1", bomb, self.calibration)
        self.assertEqual(list(self.calibration.iterdir()), [])
        self.assertIsNone(self.sql("SELECT measured_hex FROM colors WHERE number='6-1'")[0][0])

    def test_bomb_is_rejected_by_the_cap_not_by_luck(self):
        self.assertLessEqual(Image.MAX_IMAGE_PIXELS * 2, 130_000_000)
        with self.assertRaises(Image.DecompressionBombError):
            Image.open(io.BytesIO(_png_header_only(12000, 12000)))   # 144 MP

    # --- project cleanup -----------------------------------------------
    def test_deleting_a_project_removes_its_extraction_source_image(self):
        pid = self.sql("INSERT INTO projects (name, brand) VALUES ('P', 'Golden Heavy Body') RETURNING id")[0][0]
        self.sql("UPDATE projects SET extraction_source_image = ? WHERE id = ?", f".extraction_source_{pid}.png", pid)
        source = self.photos / f".extraction_source_{pid}.png"
        source.write_bytes(b"png")
        other = self.photos / ".extraction_source_9999.png"
        other.write_bytes(b"png")
        with database.connection(self.db) as conn:
            result = projects.delete(conn, pid)
        projects.remove_source_image(result["source_image"], self.photos)
        self.assertFalse(source.exists())
        self.assertTrue(other.exists(), "another project's source image must stay")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM projects WHERE id = ?", pid), [(0,)])


if __name__ == "__main__":
    unittest.main()
