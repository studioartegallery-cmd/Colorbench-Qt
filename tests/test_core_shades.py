# rev 1.1
"""colorbench.core.shades, pdf_style, filenames and projects.list_projects (Qt migration step 4h)."""
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from colorbench.core import database, filenames, pdf_style, projects, shades
from fixture_db import fixture_db_path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "c.db"
        self.shades_dir = self.dir / "shades"
        shutil.copy2(fixture_db_path(), self.db)
        self.shades_dir.mkdir()
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO projects (name, brand) VALUES ('Sunset', 'Golden Heavy Body')")
            c.execute("INSERT INTO projects (name, brand) VALUES ('alpine', 'Golden Heavy Body')")
            c.execute("INSERT INTO projects (name, brand) VALUES ('Other', 'Liquitex')")
            c.commit()
            self.pid = c.execute("SELECT id FROM projects WHERE name='Sunset'").fetchone()[0]

    def conn(self):
        return database.connection(self.db)

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            rows = c.execute(q, a).fetchall()
            c.commit()
            return rows


class GradientTests(unittest.TestCase):
    def test_twenty_steps_with_exact_endpoints_and_shares(self):
        steps = shades.cielab_gradient("#FFFFFF", "#000000")
        self.assertEqual(len(steps), 20)
        self.assertEqual([s["index"] for s in steps], list(range(1, 21)))
        self.assertEqual((steps[0]["hex"], steps[-1]["hex"]), ("#FFFFFF", "#000000"))
        self.assertEqual((steps[0]["percent_start"], steps[0]["percent_end"]), (100, 0))
        self.assertEqual((steps[-1]["percent_start"], steps[-1]["percent_end"]), (0, 100))
        self.assertTrue(all(s["percent_start"] + s["percent_end"] == 100 for s in steps))

    def test_the_middle_is_lab_interpolation_not_an_rgb_average(self):
        mid = shades.cielab_gradient("#FFFFFF", "#000000", 3)[1]["hex"]
        self.assertEqual(mid, "#777777", "L* 50 is #777777; an RGB average would be #808080")

    def test_a_single_step_is_the_start(self):
        self.assertEqual(shades.cielab_gradient("#102030", "#FFFFFF", 1)[0]["hex"], "#102030")

    def test_captions(self):
        steps = shades.cielab_gradient("#FFFFFF", "#000000")
        self.assertEqual(shades.step_caption(steps[0], "A", "B"), "100% A")
        self.assertEqual(shades.step_caption(steps[-1], "A", "B"), "100% B")
        self.assertEqual(shades.step_caption(steps[4], "A", "B"), f"{steps[4]['percent_start']}% / {steps[4]['percent_end']}%")

    def test_normalise_hex(self):
        self.assertEqual(shades.normalise_hex(" a3c29b "), "#A3C29B")
        self.assertEqual(shades.normalise_hex("#A3C29B"), "#A3C29B")
        for bad in ("", None, "#12345", "GGGGGG", "##A3C29B", "#A3C29B1"):
            self.assertIsNone(shades.normalise_hex(bad))

    def test_file_names(self):
        self.assertEqual(shades.filename_stub("Titanium White", "Blue: Marine?"), "TitaniumWhite_to_BlueMarine_20step")
        self.assertEqual(filenames.sanitize_filename('a/b\\c:d*e?f"g<h>i|j'), "abcdefghij")
        self.assertEqual(filenames.sanitize_filename("  "), "Untitled")
        self.assertEqual(filenames.sanitize_filename(None), "Untitled")


class GenerateTests(Base):
    def gen(self, **kw):
        with self.conn() as conn:
            return shades.generate(conn, **kw)

    def test_library_colors_and_typed_hex_both_work(self):
        d = self.gen(start_number="1-1", end_number="1-9")
        self.assertEqual((d["start"]["number"], d["end"]["number"]), ("1-1", "1-9"))
        self.assertEqual(d["steps"][0]["hex"], d["start"]["hex"])
        d = self.gen(start_hex="112233", end_number="1-9")
        self.assertEqual((d["start"]["number"], d["start"]["name"], d["start"]["hex"]),
                         (None, "Custom hex #112233", "#112233"))

    def test_a_number_wins_over_a_hex(self):
        d = self.gen(start_number="1-1", start_hex="#123456", end_number="1-9")
        self.assertEqual(d["start"]["number"], "1-1")

    def test_refusals(self):
        for kw, text in [
            (dict(start_number="1-1", end_number="1-1"), "two different colors"),
            (dict(start_hex="#112233", end_hex="112233"), "two different colors"),
            (dict(start_hex="zz", end_hex="#112233"), "choose a start and an end color first"),
            (dict(), "choose a start and an end color first"),
            (dict(start_number="99-99", end_number="1-1"), "no longer exists"),
        ]:
            with self.assertRaisesRegex(shades.ShadesError, text):
                self.gen(**kw)

    def test_a_library_color_and_a_hex_of_the_same_value_are_different_ends(self):
        with self.conn() as conn:
            hx = conn.execute("SELECT hex_value FROM colors WHERE number='1-1'").fetchone()[0]
        self.assertEqual(self.gen(start_number="1-1", end_hex=hx)["steps"][-1]["hex"], hx)

class SaveTests(Base):
    def write_png(self, path):
        path.write_bytes(b"\x89PNG fake")

    def test_save_image_writes_the_file_and_records_the_pair(self):
        with self.conn() as conn:
            name = shades.save_image(conn, self.shades_dir, "1-1", "1-9", self.write_png)
        self.assertTrue((self.shades_dir / name).is_file())
        self.assertRegex(name, r"_to_.*_20step\.png$")
        row = self.sql("SELECT start_number, end_number, png_filename, pdf_filename, project_id, steps_count FROM shades_exports")
        self.assertEqual(row, [("1-1", "1-9", name, None, None, 20)])
        self.assertEqual(self.sql("SELECT event_type FROM activity_log WHERE event_type='shade_exported'"), [("shade_exported",)])

    def test_png_and_pdf_of_a_pair_share_one_row_and_keep_each_others_names(self):
        with self.conn() as conn:
            png = shades.save_image(conn, self.shades_dir, "1-1", "1-9", self.write_png)
        with self.conn() as conn:
            pdf = shades.save_pdf(conn, self.shades_dir, "1-1", "1-9")
        rows = self.sql("SELECT png_filename, pdf_filename FROM shades_exports")
        self.assertEqual(rows, [(png, pdf)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log WHERE event_type='shade_exported'")[0][0], 2,
                         "every save is logged, even a re-save of the same pair")

    def test_the_pdf_is_a_real_one_page_pdf_drawn_from_the_library(self):
        with self.conn() as conn:
            name = shades.save_pdf(conn, self.shades_dir, "1-1", "1-9")
        data = (self.shades_dir / name).read_bytes()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertEqual(data.count(b"/Type /Page\n"), 1)
        self.assertGreater(len(data), 2000)

    def test_saving_needs_two_different_library_colors(self):
        with self.conn() as conn:
            for a, b, text in [("", "1-9", "add both colors"), ("1-1", "", "add both colors"),
                               ("1-1", "1-1", "two different colors"), ("1-1", "99-99", "no longer exists")]:
                for call in (lambda: shades.save_pdf(conn, self.shades_dir, a, b),
                             lambda: shades.save_image(conn, self.shades_dir, a, b, self.write_png),
                             lambda: shades.save_to_project(conn, a, b, self.pid)):
                    with self.assertRaisesRegex(shades.ShadesError, text):
                        call()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 0)
        self.assertEqual(list(self.shades_dir.iterdir()), [])

    def test_a_failed_write_is_reported_and_nothing_is_recorded(self):
        def boom(path):
            raise OSError("disk full")
        with self.conn() as conn:
            with self.assertRaisesRegex(shades.ShadesError, "could not save the image -- disk full"):
                shades.save_image(conn, self.shades_dir, "1-1", "1-9", boom)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 0)

    def test_save_to_project_uses_the_open_project_or_the_one_named(self):
        with self.conn() as conn:
            with self.assertRaisesRegex(shades.ShadesError, "no project open"):
                shades.save_to_project(conn, "1-1", "1-9")
            with self.assertRaisesRegex(shades.ShadesError, "no project open"):
                shades.save_to_project(conn, "1-1", "1-9", 9999)
            res = shades.save_to_project(conn, "1-1", "1-9", self.pid)
        self.assertEqual(res, {"project_id": self.pid, "project_name": "Sunset"})
        self.sql("UPDATE settings SET active_project_id = ?", self.pid)
        other = self.sql("SELECT id FROM projects WHERE name='alpine'")[0][0]
        with self.conn() as conn:
            self.assertEqual(shades.save_to_project(conn, "1-2", "1-3")["project_id"], self.pid)
            self.assertEqual(shades.save_to_project(conn, "1-2", "1-3", other)["project_name"], "alpine")
        labels = [r[0] for r in self.sql("SELECT label FROM activity_log WHERE event_type='shade_exported' ORDER BY id")]
        self.assertTrue(labels[0].endswith("(saved to Sunset)"))
        self.assertTrue(labels[-1].endswith("(saved to alpine)"))

    def test_a_plain_resave_keeps_the_project_link(self):
        with self.conn() as conn:
            shades.save_to_project(conn, "1-1", "1-9", self.pid)
            shades.save_pdf(conn, self.shades_dir, "1-1", "1-9")
        self.assertEqual(self.sql("SELECT project_id FROM shades_exports")[0][0], self.pid)

    def test_unlinking_and_deleting(self):
        with self.conn() as conn:
            shades.save_to_project(conn, "1-1", "1-9", self.pid)
            pdf = shades.save_pdf(conn, self.shades_dir, "1-1", "1-9")
        sid = self.sql("SELECT id FROM shades_exports")[0][0]
        with self.conn() as conn:
            with self.assertRaisesRegex(shades.ShadesError, "no longer linked"):
                shades.remove_from_project(conn, sid, self.pid + 1)
            with self.assertRaisesRegex(shades.ShadesError, "no longer exists"):
                shades.remove_from_project(conn, 999, self.pid)
            shades.remove_from_project(conn, sid, self.pid)
        self.assertIsNone(self.sql("SELECT project_id FROM shades_exports")[0][0])
        self.assertTrue((self.shades_dir / pdf).is_file(), "unlinking never touches the files")
        with self.conn() as conn:
            shades.delete_saved(conn, self.shades_dir, sid)
            with self.assertRaisesRegex(shades.ShadesError, "already deleted"):
                shades.delete_saved(conn, self.shades_dir, sid)
        self.assertFalse((self.shades_dir / pdf).exists())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM activity_log WHERE event_type='shade_deleted'")[0][0], 1)

    def test_deleting_with_the_files_already_gone_still_clears_the_row(self):
        with self.conn() as conn:
            pdf = shades.save_pdf(conn, self.shades_dir, "1-1", "1-9")
        (self.shades_dir / pdf).unlink()
        sid = self.sql("SELECT id FROM shades_exports")[0][0]
        with self.conn() as conn:
            shades.delete_saved(conn, self.shades_dir, sid)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM shades_exports")[0][0], 0)

    def test_the_list_is_newest_first_filters_by_project_and_survives_a_deleted_color(self):
        with self.conn() as conn:
            shades.save_pdf(conn, self.shades_dir, "1-1", "1-9")
            shades.save_to_project(conn, "1-2", "1-3", self.pid)
        self.sql("UPDATE shades_exports SET created_at = '2020-01-01 00:00' WHERE start_number = '1-1'")
        with self.conn() as conn:
            allrows = shades.list_saved(conn)
            mine = shades.list_saved(conn, self.pid)
        self.assertEqual([r["start_number"] for r in allrows], ["1-2", "1-1"])
        self.assertEqual([r["start_number"] for r in mine], ["1-2"])
        self.assertTrue(allrows[0]["start_hex"].startswith("#"))
        self.sql("PRAGMA foreign_keys=OFF")
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("DELETE FROM colors WHERE number = '1-9'")
            c.commit()
        with self.conn() as conn:
            gone = [r for r in shades.list_saved(conn) if r["end_number"] == "1-9"][0]
        self.assertIsNone(gone["end_hex"])

class ProjectListTests(Base):
    def test_projects_of_the_working_brand_with_counts_and_the_open_flag(self):
        self.sql("UPDATE settings SET active_brand = 'Golden Heavy Body', active_project_id = ?", self.pid)
        self.sql("INSERT INTO project_colors (project_id, color_number) VALUES (?, '1-1')", self.pid)
        with self.conn() as conn:
            res = projects.list_projects(conn)
        self.assertEqual([p["name"] for p in res["projects"]], ["alpine", "Sunset"], "by name, case-insensitive")
        sunset = [p for p in res["projects"] if p["name"] == "Sunset"][0]
        self.assertEqual((sunset["color_count"], sunset["is_open"]), (1, True))
        self.assertEqual(res["open_project_id"], self.pid)


class PdfStyleTests(unittest.TestCase):
    def test_palette_and_font(self):
        self.assertEqual(pdf_style.pdf_color("#FFFFFF"), (1.0, 1.0, 1.0))
        self.assertAlmostEqual(pdf_style.PDF_INK[0], 0x2b / 255)
        from reportlab.pdfbase import pdfmetrics
        self.assertIn("TenorSans", pdfmetrics.getRegisteredFontNames())
        pdf_style.register_fonts()


if __name__ == "__main__":
    unittest.main()
