# rev 1.0
"""
colorbench/core/new_library.py

Builds a brand-new library with every included paint catalog in it. An existing library is never passed here: a
brand a person does not have is not added to their library behind their back (the import scripts do that on request).
"""

import contextlib
import importlib
import io
import logging
import os
import tempfile
from pathlib import Path

from colorbench.core import schema

logger = logging.getLogger(__name__)

# the order decides the brands' numbers; it is the order the manual has always given
CATALOG_IMPORTS = ("import_golden_lines", "import_liquitex_lines", "import_winton_oil", "import_daniel_smith_lines")


def create(db_path):
    """Make the library at `db_path`, which must not exist yet. It is built beside that name and renamed when
    complete, so a first start that is interrupted leaves no half-filled library behind."""
    db_path = Path(db_path)
    building = db_path.with_name(db_path.name + ".new")
    for leftover in (building, building.with_name(building.name + "-journal")):
        leftover.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as scratch:          # a library being built needs no safety backups
        schema.init_db(building, scratch)                   # the tables and Golden Heavy Body
        for name in CATALOG_IMPORTS:
            with contextlib.redirect_stdout(io.StringIO()):
                importlib.import_module(name).main(building)
        schema.init_db(building, scratch)                   # completes what an import leaves to the next start
    os.replace(building, db_path)
    schema.use_database(db_path)
    logger.info("New library created with every included catalog: %s", db_path)
