# ColorBench maintenance scripts

These tools are not part of normal ColorBench startup. Run them only from the project directory, against a library
that the application has already created (start ColorBench once first). Create a manual backup (Admin page) first and
stop ColorBench so the script is the only writer.

They work on the library in `~/.local/share/colorbench`, or in the folder named by `COLORBENCH_DATA`. Use the project's
own environment:

```bash
.venv/bin/python SCRIPT_NAME.py
```

## Supported root scripts

### `import_golden_lines.py`

Imports Golden Fluid Acrylics, OPEN, SoFlat Matte, and High Flow. It registers brands and Acrylic medium, uses the
application's normal row-building logic, and skips existing `(name, brand)` pairs. It is designed to be safely rerun.

### `import_liquitex_lines.py`

Imports Liquitex Basics Acrylic, Basics Acrylic Fluid, Heavy Body, Acrylic Ink, and Soft Body. It registers brands and
Acrylic medium and skips existing `(name, brand)` pairs. It is designed to be safely rerun.

### `import_winton_oil.py`

Imports Winsor & Newton Winton Oil Colour, registering both the brand and Oil medium. It skips existing `(name, brand)`
pairs and is designed to be safely rerun.

### `import_daniel_smith_lines.py`

Imports Daniel Smith Extra Fine Watercolors (the 24-color dot card, 520650113), registering the brand. Watercolor
medium already exists, so this does not register a medium the way `import_winton_oil.py` does for Oil. It skips
existing `(name, brand)` pairs and is designed to be safely rerun.

## Canonical location

The scripts in the project root are the supported versions.

## Operational checklist

1. Stop ColorBench.
2. Create or confirm a recent backup under the library's `backups/` folder.
3. Run the chosen root script through `.venv/bin/python`.
4. Read its added/skipped/fixed summary.
5. Start ColorBench and verify the affected brands, media, and colors.
6. Check the library's `logs/colorbench.log` if startup or migration fails.
