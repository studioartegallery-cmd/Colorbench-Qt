# rev 1.0
"""The Linux launcher and installer (step 6): they run, write a valid menu entry with a working Stop action, and remove it."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "packaging" / "linux" / "install.sh"
LAUNCH = ROOT / "run-colorbench.sh"


def run(cmd, **env):
    return subprocess.run(cmd, cwd=ROOT, env={**os.environ, **env}, capture_output=True, text=True, timeout=120)


class LauncherTests(unittest.TestCase):
    def test_check_reports_the_environment_and_the_library_folder(self):
        with tempfile.TemporaryDirectory() as d:
            r = run([str(LAUNCH), "--check"], COLORBENCH_DATA=d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("environment OK", r.stdout)
        self.assertIn(d, r.stdout)

    def test_stop_with_nothing_running_exits_with_a_message(self):
        with tempfile.TemporaryDirectory() as d:
            r = run([str(LAUNCH), "--stop"], COLORBENCH_DATA=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not running", r.stderr)

    def test_the_launcher_works_through_a_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            link = Path(d) / "colorbench"
            link.symlink_to(LAUNCH)
            r = run([str(link), "--check"], COLORBENCH_DATA=d)
        self.assertEqual(r.returncode, 0, r.stderr)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.entry = self.home / "applications" / "colorbench-qt.desktop"

    def install(self, *args):
        return run([str(INSTALL), "--no-venv", *args], XDG_DATA_HOME=str(self.home), COLORBENCH_DATA=str(self.home / "lib"))

    def test_the_menu_entry_points_at_this_folder_and_has_a_stop_action(self):
        r = self.install("--name", "ColorBench Test")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.entry.read_text()
        self.assertIn(f'Exec="{ROOT}/run-colorbench.sh"', text)
        self.assertIn(f'Exec="{ROOT}/run-colorbench.sh" --stop', text)
        self.assertIn("Name=Stop ColorBench Test", text)
        self.assertNotIn("@", text, "every placeholder was filled in")
        self.assertTrue((self.home / "icons" / "hicolor" / "scalable" / "apps" / "colorbench-qt.svg").is_file())

    def test_the_window_is_grouped_under_the_entry_that_was_written(self):
        from colorbench.qt import main as qt_main
        self.install()
        self.assertEqual(self.entry.name, qt_main.DESKTOP_ID + ".desktop")

    def test_the_entry_is_valid_when_the_validator_is_available(self):
        if not shutil.which("desktop-file-validate"):
            self.skipTest("desktop-file-validate is not installed")
        self.install()
        r = subprocess.run(["desktop-file-validate", str(self.entry)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_installing_twice_is_fine_and_uninstall_removes_only_the_entry(self):
        self.install(); self.assertEqual(self.install().returncode, 0)
        (self.home / "lib").mkdir(exist_ok=True)
        (self.home / "lib" / "colorbench.db").write_bytes(b"mine")
        r = self.install("--uninstall")
        self.assertEqual(r.returncode, 0)
        self.assertFalse(self.entry.exists())
        self.assertEqual((self.home / "lib" / "colorbench.db").read_bytes(), b"mine")

    def test_no_desktop_writes_nothing(self):
        self.assertEqual(self.install("--no-desktop").returncode, 0)
        self.assertFalse(self.entry.exists())

    def test_an_unknown_option_is_refused(self):
        r = self.install("--bogus")
        self.assertEqual(r.returncode, 2)
        self.assertIn("Unknown option", r.stderr)


if __name__ == "__main__":
    unittest.main()
