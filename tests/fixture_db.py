# rev 1.1
"""
tests/fixture_db.py

Builds a complete, deterministic ColorBench database from the repository's
own catalog data, so the test suite never depends on (or touches) a
developer's personal colorbench.db.

The fixture is built by the same code a real installation uses: schema.init_db()
(which seeds Golden Heavy Body) followed by the brand import scripts. It is
built once per test run into a private temp folder and copied for each test.
"""
import atexit
import contextlib
import io
import shutil
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from colorbench.core import schema  # noqa: E402

_IMPORT_MODULES = (
    "import_golden_lines",
    "import_liquitex_lines",
    "import_winton_oil",
    "import_daniel_smith_lines",
)

_cache_dir = None


def _build(dest_dir: Path) -> Path:
    import importlib

    db_path = dest_dir / "colorbench.db"
    backups = dest_dir / "backups"
    with contextlib.redirect_stdout(io.StringIO()):
        schema.init_db(db_path, backups)
        for name in _IMPORT_MODULES:
            importlib.import_module(name).main(db_path)
    return db_path


def fixture_db_path() -> Path:
    """Path of the shared, read-only fixture database (built on first use)."""
    global _cache_dir
    if _cache_dir is None:
        _cache_dir = Path(tempfile.mkdtemp(prefix="colorbench-fixture-"))
        atexit.register(shutil.rmtree, _cache_dir, ignore_errors=True)
        _build(_cache_dir)
    return _cache_dir / "colorbench.db"


def copy_fixture_db(dest: Path) -> Path:
    """Copy the fixture database to dest and return dest."""
    shutil.copy2(fixture_db_path(), dest)
    return dest
