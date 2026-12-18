# rev 1.1
"""
tests/test_characterization.py

Characterization ("golden master") tests for the Qt migration.

They record what ColorBench's logic does TODAY -- mixing, delta E, color
conversion, Munsell, naming, the recipe solver, calibration and the database
layout -- in tests/golden/characterization.json, and fail if any of it changes.

A failure is not necessarily a bug: it means behaviour changed. If the change
is intended (for example a deliberate fix listed in the migration plan),
re-record with:

    CB_RECORD_GOLDEN=1 .venv-fedora/bin/python -m unittest discover -s tests -p test_characterization.py

and review the diff of tests/golden/characterization.json in the commit.

Entries under "known_issues" document behaviour that is wrong today and is
scheduled for a fix; their recorded values are expected to change then.
"""
import contextlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import solver
from colorbench.core import database, mixing
from color_guess import (
    guess_color, hex_to_family, hex_to_lab, hex_to_lch, lab_to_hex,
    lab_to_munsell,
)
from fixture_db import fixture_db_path
from mix_naming import generate_color_name, generate_mix_name

GOLDEN_PATH = Path(__file__).resolve().parent / "golden" / "characterization.json"
RECORD = os.environ.get("CB_RECORD_GOLDEN") == "1"

SAMPLE_HEXES = [
    "#FFFFFF", "#000000", "#808080", "#FAFAFA", "#0A0A0A", "#FF0000",
    "#00FF00", "#0000FF", "#FFFF00", "#FFF200", "#FFD300", "#00FFFF",
    "#FF00FF", "#79B5D4", "#C0392B", "#2E8B57", "#8B4513", "#E6C229",
    "#4B0082", "#F5DEB3", "#1C1C1C", "#D2B48C", "#A52A2A", "#7B68EE",
]


def _norm(value):
    """JSON-stable form: floats rounded, tuples as lists, dict keys sorted."""
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {str(k): _norm(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


def _quiet(fn, *args, **kwargs):
    """Call fn with its console chatter suppressed (lab_to_munsell prints)."""
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def _pool(conn, brand, per_family):
    """A small, color-diverse pool: the first `per_family` colors of each color-based family.

    The family is worked out from the color here, not read from the library, so that refiling a paint does not
    change which paints the solver is given."""
    rows = conn.execute(
        "SELECT * FROM colors WHERE brand = ? ORDER BY CAST(substr(number, instr(number, '-') + 1) AS INTEGER)",
        (brand,),
    ).fetchall()
    taken, pool = {}, []
    for r in sorted(rows, key=lambda r: hex_to_family(r["hex_value"])):      # stable: number order within each
        family = hex_to_family(r["hex_value"])
        if taken.get(family, 0) < per_family:
            taken[family] = taken.get(family, 0) + 1
            pool.append({**dict(r), "family": family})
    return pool


# ---------------------------------------------------------------------
# Snapshot sections. Each returns plain JSON-able data.
# ---------------------------------------------------------------------

def snap_delta_e():
    pairs = list(zip(SAMPLE_HEXES, SAMPLE_HEXES[1:] + SAMPLE_HEXES[:1]))
    return [[a, b, solver.delta_e(a, b)] for a, b in pairs]


def snap_color_conversion():
    out = {}
    for h in SAMPLE_HEXES:
        lab = hex_to_lab(h)
        out[h] = {
            "lab": lab,
            "lch": hex_to_lch(h),
            "family": hex_to_family(h),
            "lab_roundtrip_hex": lab_to_hex(*lab),
        }
    return out


def snap_munsell():
    """Munsell for each sample color; None means the conversion failed."""
    out = {}
    for h in SAMPLE_HEXES:
        out[h] = _quiet(lab_to_munsell, *hex_to_lab(h))
    return out


def snap_naming():
    out = {}
    for h in SAMPLE_HEXES:
        family = hex_to_family(h)
        out[h] = {"family": family, "mix_name": generate_mix_name(h, family)}
    out["color_name_cases"] = [
        [L, C, hue, fam, generate_color_name(L, C, hue, fam)]
        for L, C, hue, fam in [
            (50, 5, 30, "reds"), (80, 60, 90, "yellows"), (20, 40, 260, "blues"),
            (60, 3, 0, "greys"), (95, 2, 100, "whites"), (10, 1, 0, "blacks"),
        ]
    ]
    return out


def snap_guess_color():
    return {
        name: guess_color(name)
        for name in ("Cadmium Red", "Ultramarine Blue", "Burnt Sienna", "Zzzz Unknown")
    }


def snap_compute_mix():
    cases = [
        [("#FFFFFF", 50), ("#0000FF", 50)],
        [("#FFFF00", 50), ("#0000FF", 50)],
        [("#FF0000", 30), ("#FFFF00", 30), ("#0000FF", 40)],
        [("#FF0000", 7), ("#00FF00", 3)],          # does not total 100
        [("#123456", 100)],
        [("#FFFFFF", 90), ("#000000", 10)],
    ]
    out = []
    for case in cases:
        ings = [{"hex": h, "percentage": p} for h, p in case]
        out.append([case, mixing.compute_mix(ings)])
    # mix_hex takes precedence over hex
    out.append([
        "mix_hex_precedence",
        mixing.compute_mix([{"hex": "#FFFFFF", "mix_hex": "#FF0000", "percentage": 1}]),
    ])
    return out


def snap_solver():
    with closing(sqlite3.connect(fixture_db_path())) as conn:
        conn.row_factory = sqlite3.Row
        pool = _pool(conn, "Liquitex Basics Acrylic", 2)
    out = {"pool_numbers": [c["number"] for c in pool], "recipes": {}}
    for target in ("#79B5D4", "#C0392B", "#FFFFFF", "#000000", "#00FF00"):
        out["recipes"][target] = solver.find_best_recipe(target, pool)
    out["locked"] = solver.find_best_recipe_locked("#79B5D4", pool, [pool[0]])
    out["empty_pool"] = solver.find_best_recipe("#79B5D4", [])
    out["single_color_pool"] = solver.find_best_recipe("#79B5D4", pool[:1])
    return out


def snap_calibration():
    """Global calibration offset built from 6 verified colors (a scenario)."""
    shift = (-2.0, 1.5, 3.0)   # a fixed "camera and paper" Lab shift
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "colorbench.db"
        shutil.copy2(fixture_db_path(), db)
        if True:
            conn = database.connect(db)
            numbers = [r["number"] for r in conn.execute(
                "SELECT number FROM colors WHERE brand='Golden Heavy Body' "
                "ORDER BY CAST(substr(number, instr(number,'-')+1) AS INTEGER) LIMIT 6")]
            before = _norm(mixing.calibration_model(conn))
            for number in numbers:
                original = conn.execute(
                    "SELECT hex_value FROM colors WHERE number=?", (number,)).fetchone()[0]
                lab = hex_to_lab(original)
                hexv = lab_to_hex(lab[0] + shift[0], lab[1] + shift[1], lab[2] + shift[2])
                conn.execute(
                    "UPDATE colors SET electronic_hex=?, electronic_lab_l=?, electronic_lab_a=?, "
                    "electronic_lab_b=?, hex_value=?, verified_at='2026-01-01' WHERE number=?",
                    (original, lab[0], lab[1], lab[2], hexv, number))
            conn.commit()
            info = mixing.calibration_model(conn)
            conn.close()
            applied = {h: mixing.apply_calibration(h, info)
                       for h in ("#FFFFFF", "#808080", "#000000", "#0000FF", "#FF0000", "#FFD300")}
    return {
        "offset_inactive_before": before,
        "offset_with_six": _norm(info),
        "apply_calibration": applied,
    }


def snap_database_layout():
    with closing(sqlite3.connect(fixture_db_path())) as conn:
        conn.row_factory = sqlite3.Row
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        layout = {}
        for t in tables:
            layout[t] = {
                "columns": [[r["name"], r["type"], r["pk"]] for r in conn.execute(f"PRAGMA table_info({t})")],
                "rows": conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0],
            }
        brands = [list(r) for r in conn.execute(
            "SELECT brand, COALESCE(medium,'(none)'), COUNT(*) FROM colors GROUP BY 1,2 ORDER BY 1,2")]
        return {"tables": layout, "colors_by_brand_medium": brands}


SECTIONS = {
    "delta_e": snap_delta_e,
    "color_conversion": snap_color_conversion,
    "munsell": snap_munsell,
    "naming": snap_naming,
    "guess_color": snap_guess_color,
    "compute_mix": snap_compute_mix,
    "solver": snap_solver,
    "calibration": snap_calibration,
    "database_layout": snap_database_layout,
}

# Behaviour that is wrong today and is scheduled for a fix (see the plan).
# Empty: the Munsell and calibration problems recorded here earlier are fixed.
KNOWN_ISSUES = {}


def _load_golden():
    if GOLDEN_PATH.exists():
        return json.loads(GOLDEN_PATH.read_text())
    return {}


class CharacterizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.golden = _load_golden()
        cls.recorded = {}

    @classmethod
    def tearDownClass(cls):
        if RECORD:
            data = dict(cls.golden)
            data.update(cls.recorded)
            data["known_issues"] = KNOWN_ISSUES
            GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
            GOLDEN_PATH.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")

    def _check(self, name):
        actual = _norm(SECTIONS[name]())
        if RECORD:
            self.recorded[name] = actual
            return
        self.assertIn(name, self.golden,
                      f"no golden data for {name}; record with CB_RECORD_GOLDEN=1")
        self.assertEqual(actual, self.golden[name])


def _make_test(name):
    def test(self):
        self._check(name)
    test.__name__ = f"test_{name}_matches_golden"
    return test


for _name in SECTIONS:
    setattr(CharacterizationTests, f"test_{_name}_matches_golden", _make_test(_name))


if __name__ == "__main__":
    unittest.main()
