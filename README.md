# ColorBench

**A personal color library, paint-mixing simulator and recipe finder for painters.**
ColorBench keeps a measured library of manufacturer paint colors, predicts what a mix of them will look like, works
out which paints to mix to reach a color you have in mind, and keeps a record of every mix you make. It is a native
Linux desktop application (Qt), and everything it stores stays on your own computer: there is no account, no cloud and
no network access.

![The Library page](docs/images/library.png)

| | |
|---|---|
| **Version** | 5.16 |
| **Platform** | Linux. Developed and tested on Fedora with Python 3.14; other distributions should work but have not been tried |
| **Toolkit** | Python 3, Qt 6 through PySide6 |
| **Data** | One SQLite file plus folders of pictures, in `~/.local/share/colorbench` |
| **Author** | Enrico Malatesta, StudioArte |

---

## What it does

| Area | What you get |
|---|---|
| **Library** | Every color of every paint line you use, filterable by medium, brand and family, with hex, RGB, Lab, Munsell, pigment codes, opacity, lightfastness, tint strength, gloss and viscosity. Add your own colors, edit any of them, and keep a measured value next to the catalog value. Each brand is its own workspace. |
| **Palette** | The working set of paints you actually own, per medium and brand: up to 500 each, or the limit you choose. |
| **Mixer** | Mix up to five paints at chosen percentages using pigment-based (Mixbox) mixing, not RGB averaging. A *mud check* warns when a mix has lost its chroma and names the complementary pair that is probably responsible. Pin two results side by side with their L\*a\*b\* values. **Prepare batch** (also on Prediction and the Color Card) lists the grams of each paint for the weight you want. Save the result as a new color together with its recipe. |
| **Prediction** | Give it a target color; it searches your paints for the recipe that lands closest and tells you how close (ΔE 2000). Lock paints in, rule paints out, add, swap or remove one, and search again, or take the recipe to the Mixer and tune it against the target. |
| **Munsell** | Browse Munsell chips by hue, value and chroma, and have Prediction find the closest mix of your paints. Chips your screen cannot show are marked and drawn in the nearest color. |
| **Web Colors** | Browse the named colors of web pages (CSS, with the four X11 differences) and find their mix. |
| **Ridgway** | Browse the 1,115 named colors of Ridgway's 1912 plates and find their mix. The book is public domain; the data is from the `color-standards-and-color-nomenclature` package (MIT). |
| **Shades** | A 20-step gradient card between any two colors, interpolated in CIE L\*a\*b\*. Save it as a PNG, as a vector PDF, or into a project. |
| **Compare** | Any two colors side by side with ΔE 2000 and the L, a, b differences. |
| **Harmony** | Complementary, split-complementary, analogous, triadic, tetradic, rectangle and monochromatic schemes, matched to real paints in your library. |
| **Inspect** | Measure a color from a photograph, then take it to Prediction to find a recipe and keep it with the photo. |
| **Projects** | Group colors, shades and notes for one piece of work, and extract a palette from an image straight into the library. Only the active project can be changed; the others are view only. |
| **Color Cards** | A one-page PDF for a mix: its recipe, the predicted color, the measured color and your decision to keep the prediction or replace it with a photo. |
| **Calibration** | Record a reading (a calibration photo or a Color Muse CSV) for a color. ColorBench then corrects the colors *near* it, so unmeasured paints mix better. |
| **Wide gamut** | Mark your monitor as sRGB, Display P3 or Adobe RGB and swatches render against its gamut. |
| **Safety** | Verified automatic backup at every start, one-click manual backup and restore, an activity log you can export. A color in use cannot be deleted. |

Paint catalogs included: Golden (Heavy Body, Fluid, High Flow, OPEN, SoFlat Matte), Liquitex (Basics, Basics Fluid,
Heavy Body, Soft Body, Ink), Winsor & Newton Winton Oil and Daniel Smith Extra Fine Watercolors. See
[the manual](MANUAL.md#14-adding-more-paint-catalogs) for how to load the ones that are not in a new library by default.

## Quick start

```bash
git clone https://github.com/studioartegallery-cmd/Colorbench-Qt.git
cd Colorbench-Qt
packaging/linux/install.sh         # creates .venv, installs the libraries, adds a menu entry
```

Then open **ColorBench** from your applications menu, or run:

```bash
./run-colorbench.sh
```

The first time it runs it asks whether to copy an existing library or start a new one. Full instructions, including
uninstalling and running from a different folder, are in **[INSTALL.md](INSTALL.md)**.

## Documentation

| Document | For |
|---|---|
| **[INSTALL.md](INSTALL.md)** | Installing, updating, moving your data, uninstalling, troubleshooting an installation. |
| **[MANUAL.md](MANUAL.md)** | How to use every page, with worked examples, a glossary and a reference section. |
| [docs/ARCHITECTURE_MAP.md](docs/ARCHITECTURE_MAP.md) | How the code is organised (for contributors). |
| [docs/MAINTENANCE_SCRIPTS.md](docs/MAINTENANCE_SCRIPTS.md) | The command-line tools for loading brand catalogs. |

The application also has its own **Help → Tutorial** (a 21-slide tour) and a **Welcome screen** that shows your recent
activity; its **Manual** button opens [MANUAL.md](MANUAL.md) as a PDF.

## Requirements

* Linux with a graphical session (X11 or Wayland)
* Python 3.11 or newer. It is developed and tested on 3.14; older versions are accepted by the installer but untested
* About 1.2 GB of disk for the Python environment (PySide6 is most of it), and a few MB for the library itself
* No network connection is needed to run it. Installing the libraries needs one once.

The libraries are pinned in [`requirements.txt`](requirements.txt): PySide6, NumPy, SciPy, Pillow, ReportLab,
colour-science and pymixbox.

## Where your data lives

Everything is in **`~/.local/share/colorbench`** (or `$XDG_DATA_HOME/colorbench`; set `COLORBENCH_DATA` to use any other
folder):

```
colorbench.db     the library (SQLite)
photos/           photographs kept with colors
cards/            exported Color Card PDFs
swatches/         saved swatch images
shades/           saved shade cards (PNG and PDF)
calibration/      calibration photos
exports/          the activity-log CSV
backups/          automatic and manual database backups (the 10 newest are kept)
logs/             colorbench.log
```

Back up that one folder and you have backed up everything.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::ResourceWarning -m unittest discover -s tests
```

The suite (about 1,200 tests, around four minutes) runs without a display. Application logic lives in
`colorbench/core/` and has no Qt in it; the pages in `colorbench/qt/` only present it. Every source file carries a
`# rev X.Y` line, which the About page lists.

## Credits

* **Concept and creator:** Enrico Malatesta
* **Code assistance:**  Claude by Anthropic

## Licence

ColorBench is released under the **[MIT License](LICENSE)**, copyright © 2026 Enrico Malatesta.

The MIT License covers ColorBench's own code. It does not cover what comes from others, which keeps its own terms:

* The color mixing engine, **pymixbox**, is licensed **CC BY-NC 4.0** (non-commercial). ColorBench as it runs therefore
  can't be used commercially unless that dependency is licensed or replaced.
* The **paint catalogs** are manufacturers' published color data. No permission to redistribute them is recorded.
* The **reference colors**: the Ridgway values are from the `color-standards-and-color-nomenclature` package, which
  declares MIT in its `package.json`; the book itself is public domain in the USA. The web colors are those of the CSS
  and X11 lists. The Munsell data comes with the colour-science library, and *Munsell* is a trade name. Sources are
  recorded in [colorbench/core/data/NOTICE.txt](colorbench/core/data/NOTICE.txt).
* The **Tenor Sans** font (Denis Masharov) is under the SIL Open Font License 1.1.
* The other Python libraries in [`requirements.txt`](requirements.txt) keep their own licences.

Golden, Liquitex, Winsor & Newton and Daniel Smith are trademarks of their owners. ColorBench is independent software
and is not affiliated with or endorsed by any of them.
