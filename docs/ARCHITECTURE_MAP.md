# ColorBench architecture

ColorBench is a Qt (PySide6) desktop application over a SQLite database. The code is split so that the rules of the
program can be tested without a window.

```
colorbench/
  core/     the program's logic and data rules. No Qt in here. Plain functions that take an open database connection
            (or a path) and return plain data, and raise a small error type whose message is meant to be shown as-is.
  qt/       the windows. Pages read and write only through colorbench.core.
root *.py   older shared modules and the brand-import tools (see below)
tests/      unittest suite (about 1,200 tests); runs headless with QT_QPA_PLATFORM=offscreen
packaging/linux/   installer and menu-entry template
static/     fonts, the logo, the three tutorial pictures
docs/       these notes and the manual's pictures
```

## Rules the code keeps

* `core` never imports Qt. Qt pages never contain SQL or business rules; they call `core` and show the result.
* A page asks for a modal question through one small method (`_run_dialog`, `_confirm`, ...), so tests can answer it
  without opening a real dialog.
* Pages talk to each other only through `AppContext` (`navigator`, the shared `AppState`), never by importing each other.
* Every source file starts with `# rev X.Y`; the About page lists them.
* Anything that changes the library takes a verified backup first (startup, Admin operations, restore).

## `colorbench/core`

| Module | Responsibility |
|---|---|
| `paths`, `logs`, `version` | where data lives (XDG or `COLORBENCH_DATA`), rotating log, version and debug flag |
| `schema`, `catalog` | create and migrate the database, seed Golden Heavy Body, register brands/mediums/presets |
| `new_library` | a first start: a new library with every included catalog |
| `database`, `backups`, `housekeeping` | connections (always closed, commit/rollback), verified backups with retention, temp-file and activity-log cleanup |
| `data_migration` | copy an existing library into the data folder without touching the source |
| `colors`, `color_edit`, `library`, `palette`, `search`, `references`, `renumber` | the color table: create, edit, delete, filter, Palette, search, number remapping |
| `mixing`, `calibration`, `measurement`, `gamut` | Mixbox mixing, mud check, saving a mix; calibration model; recording readings; wide-gamut display colors |
| `prediction` (+ root `solver.py`) | recipe search for a target color |
| `shades`, `compare`, `harmony`, `color_wheel` | the four color tools |
| `projects`, `extraction`, `inspect_photo` | projects, palette extraction from images, measuring a photo |
| `cards`, `card_pdf`, `pdf_style`, `images`, `filenames` | Color Cards and their PDFs, image handling, safe file names |
| `settings`, `welcome`, `about`, `admin`, `color_actions`, `validation` | Settings rules, Welcome data, About data, Admin operations, shared color actions, input checks |

## `colorbench/qt`

| Module | Responsibility |
|---|---|
| `main`, `__main__`, `startup` | entry point: one instance, first-run question, open the library, show the window; `--stop` |
| `single_instance`, `first_run` | the per-library lock and raise/quit messages; the first-start dialog |
| `mainwindow`, `pages`, `state`, `theme` | window, menus, sidebar, the page registry, shared state, themes |
| `*_page` | one module per page (Library, Palette, Mixer, Prediction, Shades, Compare, Harmony, Inspect, Color Wheel, Projects, Search, Settings, Admin, Card) |
| `about_pages` | About, Tutorial and Welcome |
| `color_table`, `color_inspector`, `color_picker`, `color_dialog`, `color_actions`, `extraction_ui`, `gamut` | widgets shared by several pages |

## Root modules

| File | Responsibility |
|---|---|
| `color_guess.py` | color-space conversions (hex, Lab, LCh, Munsell) and family guessing |
| `mix_naming.py` | the standard color-naming scheme |
| `solver.py` | the recipe optimiser |
| `admin_maintenance.py` | the checks behind the Admin page |
| `tutorial_data.py` | the Tutorial's slide text |
| `*_data.py` | manufacturer catalog data |
| `import_*.py` | one command-line tool per catalog family; safe to re-run |

## The database

One SQLite file, `colorbench.db`. The tables that matter: `colors` (one row per color; its `number` is the text
`brand-sequence`), `recipes`, `card_exports`, `projects` and `project_colors`, `extraction_swatches`, `shades_exports`,
`presets`, `screens`, `brands`, `mediums`, `families`, `activity_log`, and a single-row `settings`. `schema.init_db`
creates it, migrates older layouts after taking a backup, and is safe to call at every start.

## Tests

`tests/fixture_db.py` builds one library (every catalog, 864 colors) once per run and tests copy it. A test that
touches the window uses the offscreen Qt platform. Mutation checks (change a rule, expect a test to fail) were used to
find gaps while the suite was written.
