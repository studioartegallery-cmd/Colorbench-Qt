# rev 1.0
"""The documentation stays true to the program: links and pictures resolve, and the manual names every page, every Admin
operation, every Settings section, the menus and the environment variables the code reads."""
import re
import unittest
from pathlib import Path

from colorbench.core import admin, paths
from colorbench.qt import pages

ROOT = Path(__file__).resolve().parents[1]
DOCS = ["README.md", "INSTALL.md", "MANUAL.md"]
LINK = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s]+)\)")
IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


def slug(heading):
    text = re.sub(r"[`*]", "", heading.strip().lower())
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"\s", "-", text)


def headings(path):
    out = set()
    in_code = False
    for line in (ROOT / path).read_text().splitlines():
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code and re.match(r"#{1,6} ", line):
            out.add(slug(line.lstrip("#")))
    return out


class LinkTests(unittest.TestCase):
    def test_every_relative_link_and_anchor_resolves(self):
        for doc in DOCS:
            text = (ROOT / doc).read_text()
            for target in LINK.findall(text):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                file, _, anchor = target.partition("#")
                path = ROOT / file if file else ROOT / doc
                self.assertTrue(path.exists(), f"{doc}: {target} points at a missing file")
                if anchor and path.suffix == ".md":
                    self.assertIn(anchor, headings(path.relative_to(ROOT)), f"{doc}: {target} points at a missing heading")

    def test_every_picture_exists_and_is_used(self):
        used = set()
        for doc in DOCS:
            for target in IMAGE.findall((ROOT / doc).read_text()):
                self.assertTrue((ROOT / target).is_file(), f"{doc}: missing picture {target}")
                used.add(Path(target).name)
        on_disk = {p.name for p in (ROOT / "docs" / "images").glob("*.png")}
        self.assertEqual(on_disk - used, set(), "pictures nobody shows")

    def test_the_manual_contents_list_matches_its_chapters(self):
        text = (ROOT / "MANUAL.md").read_text()
        contents = re.findall(r"^\d+\. \[([^\]]+)\]\(#([^)]+)\)", text, re.M)
        chapters = re.findall(r"^## (\d+)\. (.+)$", text, re.M)
        self.assertEqual(len(contents), len(chapters))
        for (title, anchor), (number, heading) in zip(contents, chapters):
            self.assertEqual(title, heading)
            self.assertEqual(anchor, slug(f"{number}. {heading}"))

    def test_chapter_numbers_other_docs_rely_on_are_right(self):
        manual = (ROOT / "MANUAL.md").read_text()
        self.assertRegex(manual, r"## 13\. Settings, backups and your data")
        self.assertRegex(manual, r"## 14\. Adding more paint catalogs")
        self.assertIn("(manual, section 13)", (ROOT / "INSTALL.md").read_text())


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.manual = (ROOT / "MANUAL.md").read_text()

    def test_every_sidebar_page_is_named(self):
        for spec in pages.PAGES:
            self.assertIn(f"**{spec.title}**", self.manual, f"the manual never names the {spec.title} page")

    def test_every_admin_operation_is_described(self):
        for op in admin.OPERATIONS:
            self.assertIn(f"**{op['name']}**", self.manual, op["name"])

    def test_every_settings_section_is_described(self):
        for name in ("Welcome screen and activity log", "Mixer, Palette, Prediction and Shades defaults", "Family management",
                     "Brand management", "Medium management", "Container presets", "Screens"):
            self.assertIn(f"**{name}**", self.manual, name)

    def test_the_menus_and_shortcuts_are_documented(self):
        for item in ("**Quit**", "**Show sidebar**", "**Default**", "**Light**", "**Dark**", "**Tutorial**",
                     "**Welcome screen**", "**About ColorBench**", "`Ctrl+Q`", "`Ctrl+B`"):
            self.assertIn(item, self.manual, item)

    def test_the_library_folders_are_listed(self):
        for folder in paths.FOLDERS:
            self.assertIn(f"`{folder}/`", self.manual, folder)
            self.assertIn(f"{folder}/", (ROOT / "INSTALL.md").read_text(), folder)

    def test_every_environment_variable_is_documented(self):
        install = (ROOT / "INSTALL.md").read_text()
        for var in ("COLORBENCH_DATA", "COLORBENCH_DEBUG", "XDG_DATA_HOME", "PYTHON"):
            self.assertIn(f"`{var}`", install, var)

    def test_the_numbers_quoted_match_the_code(self):
        from colorbench.core import backups, extraction, mixing, prediction, projects
        self.assertIn(f"chroma < {mixing.MUD_CHROMA_STRONG} strong, < {mixing.MUD_CHROMA_CAUTION} caution", self.manual)
        self.assertIn(f"ΔE 2000 ≤ {prediction.GOOD_DELTA_E} / ≤ {prediction.FAIR_DELTA_E}", self.manual)
        self.assertIn(f"| Backups kept | {backups.DEFAULT_RETENTION} routine (start-up, manual); {backups.DEFAULT_PROTECTED_RETENTION} safety copies", self.manual)
        self.assertIn(f"| ΔE {extraction.TIGHT_MATCH_THRESHOLD} |", self.manual)
        self.assertIn(f"up to {projects.NOTES_MAX_WORDS:,} words", self.manual)


class ProjectFileTests(unittest.TestCase):
    def test_the_requirements_have_no_flask_and_the_docs_say_what_is_installed(self):
        requirements = (ROOT / "requirements.txt").read_text().lower()
        self.assertNotIn("flask", requirements)
        readme = (ROOT / "README.md").read_text().lower()
        for lib in ("pyside6", "numpy", "scipy", "pillow", "reportlab", "colour-science", "pymixbox"):
            self.assertIn(lib, requirements)
            self.assertIn(lib, readme)

    def test_no_document_tells_you_to_use_the_removed_flask_files(self):
        for doc in DOCS:
            text = (ROOT / doc).read_text()
            for stale in ("app.py", "templates/", "run-colorbench-qt.sh", "127.0.0.1", "localhost:"):
                self.assertNotIn(stale, text, f"{doc} mentions {stale}")


if __name__ == "__main__":
    unittest.main()
