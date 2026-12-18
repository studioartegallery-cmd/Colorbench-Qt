# rev 2.0
"""
liquitex_basics_data.py

Real data for Liquitex Basics (both Basics Acrylic and Basics Acrylic Fluid), extracted directly from Liquitex's own
product leaflet (LQX_LEAFLET_BASICS_WEB.pdf) -- specifically that leaflet's own
"Color Chart" page(s), which draw each swatch as a precise color (a
flat vector fill for most of these charts; Basics Acrylic Fluid's own chart draws each swatch as an actual rendered paint-blob image instead, so those 48 entries' L/a/b come from sampling real pixels at the center of each blob in a high-resolution render of that page, not a flat vector color), not
something guessed from the color's name.

Same shape as golden_fluid_data.py (dict entries, not the older tuple
shape golden_data.py itself still uses) so this plugs straight into
_golden_entry_to_row() unchanged -- that function reads entry.get()
for everything except name/L/a/b, so a field this source doesn't have
is simply left out of the dict rather than set to a fake value.

Each entry carries:
  - name
  - item_number: Liquitex's own catalog number for the color (as
    printed on the chart); omitted for the small number of colors
    that don't carry one in the leaflet itself
  - series: Liquitex's own pricing/complexity tier, 1 through 5, where
    the leaflet prints one (as a plain int, matching the "series"
    column's own INTEGER type -- see EXTRA_COLUMNS in app.py); omitted
    where the leaflet doesn't print a series letter at all (Acrylic
    Ink and the Basics Acrylic chart itself don't carry one)
  - pigment_code: the Colour Index name(s) printed under the color,
    comma-separated when a color is a blend of more than one pigment;
    omitted for proprietary formulations that don't publish one
    (fluorescents, iridescents/metallics, the "Cadmium-Free" mixes)
  - lightfastness: Liquitex's own ASTM rating, spelled out ("Excellent"
    / "Very good" / "Not ASTM rated") to match the vocabulary
    golden_fluid_data.py's own lightfastness field already uses, not
    the bare letter the leaflet itself prints ("I" / "II" / "NR")
  - L, a, b: CIE L*a*b*, computed from the swatch's own color via the
    same hex_to_lab() color_guess.py already uses elsewhere, so these
    sit on exactly the same numeric footing as every other line's

Fields this source genuinely has nothing for -- opacity, tint_strength,
munsell, gloss, viscosity_cps -- are simply not keys in these dicts at
all, the same honest "don't have it, don't fake it" choice
golden_fluid_data.py itself makes for whatever IT doesn't have.

Honest limit on opacity specifically, worth calling out on its own:
Liquitex prints that rating as a small icon on the chart (a filled,
half-filled, or hollow square) with no accompanying text -- unlike
lightfastness, which the same charts print as a literal letter.
Decoding which icon variant appears next to each color would mean
classifying hundreds of small glyphs by shape across all five of these
files, which isn't something to guess at rather than extract for real.
Solvable later with a slower, deliberate visual pass if it turns out
to matter; not attempted here.
"""

LIQUITEX_BASICS_ACRYLIC = [
    {"name": 'Cadmium Yellow Light Hue', "item_number": '159', "pigment_code": 'PY3', "lightfastness": 'Excellent', "L": 93.78, "a": -15.32, "b": 92.03},
    {"name": 'Transparent Yellow', "item_number": '045', "pigment_code": 'PY128', "lightfastness": 'Excellent', "L": 93.29, "a": -11.77, "b": 73.9},
    {"name": 'Primary Yellow', "item_number": '410', "pigment_code": 'PY74', "lightfastness": 'Excellent', "L": 90.03, "a": -12.79, "b": 88.86},
    {"name": 'Cadmium Yellow Medium Hue', "item_number": '830', "pigment_code": 'PY74, PY83', "lightfastness": 'Excellent', "L": 86.48, "a": -0.55, "b": 82.88},
    {"name": 'Cadmium Yellow Deep Hue', "item_number": '163', "pigment_code": 'PY83, PW6', "lightfastness": 'Excellent', "L": 80.96, "a": 12.51, "b": 59.28},
    {"name": 'Vivid Red Orange', "item_number": '620', "pigment_code": 'PO73, PY139', "lightfastness": 'Excellent', "L": 74.01, "a": 25.71, "b": 49.98},
    {"name": 'Cadmium Orange Hue', "item_number": '720', "pigment_code": 'PO73', "lightfastness": 'Excellent', "L": 70.56, "a": 29.69, "b": 70.81},
    {"name": 'Cadmium Red Light Hue', "item_number": '510', "pigment_code": 'PY74, PR9', "lightfastness": 'Excellent', "L": 56.79, "a": 60.66, "b": 40.16},
    {"name": 'Cadmium Red Medium Hue', "item_number": '151', "pigment_code": 'PR170, PR9', "lightfastness": 'Excellent', "L": 52.89, "a": 69.56, "b": 37.8},
    {"name": 'Pyrrole Red', "item_number": '321', "pigment_code": 'PR254', "lightfastness": 'Excellent', "L": 52.62, "a": 71.43, "b": 29.89},
    {"name": 'Naphthol Crimson', "item_number": '292', "pigment_code": 'PR170', "lightfastness": 'Excellent', "L": 50.13, "a": 70.0, "b": 28.74},
    {"name": 'Transparent Red', "item_number": '047', "pigment_code": 'PR209', "lightfastness": 'Excellent', "L": 58.55, "a": 59.26, "b": 27.06},
    {"name": 'Cadmium Red Deep Hue', "item_number": '311', "pigment_code": 'PR170, PV19', "lightfastness": 'Excellent', "L": 25.78, "a": 46.84, "b": 12.19},
    {"name": 'Alizarin Crimson Hue Permanent', "item_number": '116', "pigment_code": 'PR206, PR202', "lightfastness": 'Excellent', "L": 35.07, "a": 59.1, "b": 22.74},
    {"name": 'Primary Red', "item_number": '415', "pigment_code": 'PV19', "lightfastness": 'Excellent', "L": 47.08, "a": 68.8, "b": 29.9},
    {"name": 'Light Portrait Pink', "item_number": '810', "pigment_code": 'PW6, PO36, PR188', "lightfastness": 'Excellent', "L": 88.19, "a": 11.44, "b": 13.61},
    {"name": 'Rose Pink', "item_number": '048', "pigment_code": 'PR188, PW6, PR122', "lightfastness": 'Excellent', "L": 70.1, "a": 42.84, "b": 1.63},
    {"name": 'Medium Magenta', "item_number": '500', "pigment_code": 'PW6, PR122', "lightfastness": 'Excellent', "L": 46.17, "a": 65.9, "b": -20.39},
    {"name": 'Quinacridone Magenta', "item_number": '114', "pigment_code": 'PR122', "lightfastness": 'Excellent', "L": 34.95, "a": 54.23, "b": -1.22},
    {"name": 'Brilliant Purple', "item_number": '590', "pigment_code": 'PW6, PV23 RS', "lightfastness": 'Excellent', "L": 44.66, "a": 23.3, "b": -37.89},
    {"name": 'Deep Violet', "item_number": '115', "pigment_code": 'PR122, PV23 RS', "lightfastness": 'Excellent', "L": 19.53, "a": 43.07, "b": -33.44},
    {"name": 'Prism Violet', "item_number": '391', "pigment_code": 'PR122, PV23 RS', "lightfastness": 'Excellent', "L": 22.79, "a": 35.11, "b": -43.84},
    {"name": 'Purple Gray', "item_number": '263', "pigment_code": 'PV23, PR188, PW6', "lightfastness": 'Excellent', "L": 43.68, "a": 34.96, "b": -35.14},
    {"name": 'Dioxazine Purple', "item_number": '186', "pigment_code": 'PV23 RS', "lightfastness": 'Excellent', "L": 8.62, "a": 35.41, "b": -40.81},
    {"name": 'Light Blue Violet', "item_number": '680', "pigment_code": 'PW6, PV23 RS, PB29', "lightfastness": 'Excellent', "L": 51.52, "a": 5.96, "b": -38.79},
    {"name": 'Prussian Blue Hue', "item_number": '320', "pigment_code": 'PB15:3, PV23 RS, PBk7', "lightfastness": 'Excellent', "L": 19.88, "a": 13.95, "b": -40.42},
    {"name": 'Ultramarine Blue', "item_number": '380', "pigment_code": 'PB29', "lightfastness": 'Excellent', "L": 29.62, "a": 23.65, "b": -52.74},
    {"name": 'Cobalt Blue Hue', "item_number": '381', "pigment_code": 'PB29, PB15:3, PW6', "lightfastness": 'Excellent', "L": 40.1, "a": 12.78, "b": -45.97},
    {"name": 'Phthalocyanine Blue', "item_number": '316', "pigment_code": 'PB15:3', "lightfastness": 'Excellent', "L": 25.09, "a": 5.77, "b": -35.84},
    {"name": 'Primary Blue', "item_number": '420', "pigment_code": 'PB15:3', "lightfastness": 'Excellent', "L": 35.54, "a": 4.82, "b": -41.39},
    {"name": 'Cerulean Blue Hue', "item_number": '470', "pigment_code": 'PB29, PB15:3, PG7, PW6', "lightfastness": 'Excellent', "L": 44.82, "a": 2.56, "b": -45.52},
    {"name": 'Brilliant Blue', "item_number": '570', "pigment_code": 'PG7, PB15:3, PW6', "lightfastness": 'Excellent', "L": 60.68, "a": -11.59, "b": -41.45},
    {"name": 'Light Blue Permanent', "item_number": '770', "pigment_code": 'PW6, PG7, PB15:3', "lightfastness": 'Excellent', "L": 76.76, "a": -22.46, "b": -21.91},
    {"name": 'Turquoise Blue', "item_number": '046', "pigment_code": 'PG7, PB15:3, PW6', "lightfastness": 'Excellent', "L": 52.87, "a": -24.28, "b": -18.99},
    {"name": 'Bright Aqua Green', "item_number": '660', "pigment_code": 'PG7, PW6', "lightfastness": 'Excellent', "L": 67.63, "a": -43.58, "b": 0.79},
    {"name": 'Blue Gray', "item_number": '142', "pigment_code": 'PB15:3, PW6, PBk7, PB29', "lightfastness": 'Excellent', "L": 68.15, "a": -18.37, "b": -17.54},
    {"name": 'Phthalocyanine Green', "item_number": '317', "pigment_code": 'PG7', "lightfastness": 'Excellent', "L": 21.52, "a": -23.73, "b": 7.44},
    {"name": 'Hooker’s Green Hue Permanent', "item_number": '224', "pigment_code": 'PG7, PBk9, PY74', "lightfastness": 'Excellent', "L": 16.92, "a": -21.7, "b": 8.45},
    {"name": 'Permanent Green Deep', "item_number": '350', "pigment_code": 'PG36, PBk7', "lightfastness": 'Excellent', "L": 30.81, "a": -31.61, "b": 13.74},
    {"name": 'Light Green Permanent', "item_number": '312', "pigment_code": 'PG7, PY74, PW6', "lightfastness": 'Excellent', "L": 62.59, "a": -55.93, "b": 30.13},
    {"name": 'Light Olive Green', "item_number": '218', "pigment_code": 'PG7, PY74, PY42, PW6', "lightfastness": 'Excellent', "L": 73.96, "a": -25.04, "b": 67.08},
    {"name": 'Lime Green', "item_number": '222', "pigment_code": 'PG7, PY74, PW6', "lightfastness": 'Excellent', "L": 70.73, "a": -44.14, "b": 41.88},
    {"name": 'Brilliant Yellow Green', "item_number": '840', "pigment_code": 'PW6, PY3, PY74, PG7', "lightfastness": 'Excellent', "L": 80.89, "a": -26.19, "b": 31.32},
    {"name": 'Green Gray', "item_number": '205', "pigment_code": 'PY42, PB29, PW6', "lightfastness": 'Excellent', "L": 63.52, "a": -16.09, "b": 2.43},
    {"name": 'Bronze Yellow', "item_number": '530', "pigment_code": 'PY42, PBk11, PR101', "lightfastness": 'Excellent', "L": 45.09, "a": 1.63, "b": 41.21},
    {"name": 'Yellow Oxide', "item_number": '416', "pigment_code": 'PY42', "lightfastness": 'Excellent', "L": 65.46, "a": 21.53, "b": 66.86},
    {"name": 'Naples Yellow Hue', "item_number": '601', "pigment_code": 'PW6, PY42, PY83', "lightfastness": 'Excellent', "L": 74.75, "a": 16.35, "b": 45.52},
    {"name": 'Raw Sienna', "item_number": '330', "pigment_code": 'PY42, PR101, PBk9', "lightfastness": 'Excellent', "L": 41.19, "a": 26.21, "b": 44.82},
    {"name": 'Red Oxide', "item_number": '335', "pigment_code": 'PR101, PY42', "lightfastness": 'Excellent', "L": 36.24, "a": 41.1, "b": 35.85},
    {"name": 'Burnt Sienna', "item_number": '127', "pigment_code": 'PBk9, PR101', "lightfastness": 'Excellent', "L": 23.89, "a": 38.9, "b": 31.64},
    {"name": 'Raw Umber', "item_number": '331', "pigment_code": 'PBr7', "lightfastness": 'Excellent', "L": 19.99, "a": 17.14, "b": 29.14},
    {"name": 'Burnt Umber', "item_number": '128', "pigment_code": 'PBr7', "lightfastness": 'Excellent', "L": 10.83, "a": 29.75, "b": 17.01},
    {"name": 'Unbleached Titanium', "item_number": '434', "pigment_code": 'PW6, PY42, PBk11, PR101', "lightfastness": 'Excellent', "L": 89.11, "a": 5.61, "b": 19.56},
    {"name": 'Parchment', "item_number": '436', "pigment_code": 'PY42, PBk7, PW6, PG7', "lightfastness": 'Excellent', "L": 86.44, "a": -8.18, "b": 15.93},
    {"name": 'Transparent Mixing White', "item_number": '430', "pigment_code": 'PW6', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
    {"name": 'Titanium White', "item_number": '432', "pigment_code": 'PW6', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
    {"name": 'Neutral Gray 5', "item_number": '599', "pigment_code": 'PY42, PBk9, PW6', "lightfastness": 'Excellent', "L": 52.02, "a": 0.23, "b": -1.76},
    {"name": 'Payne’s Gray', "item_number": '310', "pigment_code": 'PBk9, PBk29, PR122', "lightfastness": 'Excellent', "L": 4.56, "a": -0.78, "b": -11.84},
    {"name": 'Ivory Black', "item_number": '244', "pigment_code": 'PBk9', "lightfastness": 'Excellent', "L": 9.92, "a": -1.68, "b": 0.21},
    {"name": 'Mars Black', "item_number": '276', "pigment_code": 'PBk11', "lightfastness": 'Excellent', "L": 22.39, "a": -1.86, "b": 7.09},
    {"name": 'Iridescent White', "item_number": '238', "lightfastness": 'Not ASTM rated', "L": 92.97, "a": -0.53, "b": 1.45},
    {"name": 'Iridescent Graphite', "item_number": '049', "lightfastness": 'Not ASTM rated', "L": 41.71, "a": 0.38, "b": 2.69},
    {"name": 'Silver', "item_number": '052', "lightfastness": 'Not ASTM rated', "L": 76.87, "a": -0.32, "b": -1.25},
    {"name": 'Gold', "item_number": '051', "lightfastness": 'Not ASTM rated', "L": 58.48, "a": 10.05, "b": 62.25},
    {"name": 'Bronze', "item_number": '054', "lightfastness": 'Not ASTM rated', "L": 55.45, "a": 12.05, "b": 28.98},
    {"name": 'Copper', "item_number": '053', "lightfastness": 'Not ASTM rated', "L": 31.21, "a": 36.41, "b": 37.34},
    {"name": 'Fluorescent Yellow', "item_number": '981', "lightfastness": 'Not ASTM rated', "L": 92.77, "a": -13.25, "b": 90.13},
    {"name": 'Fluorescent Orange', "item_number": '982', "lightfastness": 'Not ASTM rated', "L": 70.21, "a": 29.8, "b": 70.49},
    {"name": 'Fluorescent Red', "item_number": '983', "lightfastness": 'Not ASTM rated', "L": 58.92, "a": 57.62, "b": 30.97},
    {"name": 'Fluorescent Pink', "item_number": '987', "lightfastness": 'Not ASTM rated', "L": 51.21, "a": 72.58, "b": 0.48},
    {"name": 'Fluorescent Blue', "item_number": '984', "lightfastness": 'Not ASTM rated', "L": 59.25, "a": -8.41, "b": -44.26},
    {"name": 'Fluorescent Green', "item_number": '985', "lightfastness": 'Not ASTM rated', "L": 68.44, "a": -48.34, "b": 49.76},
]


LIQUITEX_BASICS_ACRYLIC_FLUID = [
    {"name": 'Cadmium Yellow Light Hue', "item_number": '159', "series": 1, "pigment_code": 'PY3', "lightfastness": 'Very good', "L": 87.06, "a": -9.03, "b": 67.89},
    {"name": 'Primary Yellow', "item_number": '410', "series": 1, "pigment_code": 'PY74', "lightfastness": 'Excellent', "L": 79.64, "a": 3.0, "b": 81.31},
    {"name": 'Cadmium Yellow Medium Hue', "item_number": '830', "series": 1, "pigment_code": 'PY74, PY83', "lightfastness": 'Excellent', "L": 80.47, "a": 3.48, "b": 79.5},
    {"name": 'Cadmium Yellow Deep Hue', "item_number": '163', "series": 1, "pigment_code": 'PY83, PW6', "lightfastness": 'Excellent', "L": 74.28, "a": 23.31, "b": 66.46},
    {"name": 'Vivid Red Orange', "item_number": '620', "series": 1, "pigment_code": 'PO73, PY139', "lightfastness": 'Excellent', "L": 58.13, "a": 46.51, "b": 57.44},
    {"name": 'Cadmium Orange Hue', "item_number": '720', "series": 1, "pigment_code": 'PO73', "lightfastness": 'Excellent', "L": 59.7, "a": 50.18, "b": 59.39},
    {"name": 'Cadmium Red Medium Hue', "item_number": '151', "series": 1, "pigment_code": 'PR170, PR9', "lightfastness": 'Very good', "L": 48.06, "a": 69.33, "b": 45.14},
    {"name": 'Naphthol Crimson', "item_number": '292', "series": 1, "pigment_code": 'PR170', "lightfastness": 'Very good', "L": 45.67, "a": 65.81, "b": 44.14},
    {"name": 'Cadmium Red Deep Hue', "item_number": '311', "series": 1, "pigment_code": 'PR170, PV19', "lightfastness": 'Very good', "L": 38.87, "a": 56.81, "b": 35.69},
    {"name": 'Alizarin Crimson Hue Permanent', "item_number": '116', "series": 1, "pigment_code": 'PR179, PR202, DPP', "lightfastness": 'Excellent', "L": 30.17, "a": 47.41, "b": 21.17},
    {"name": 'Primary Red', "item_number": '415', "series": 1, "pigment_code": 'PV19', "lightfastness": 'Excellent', "L": 48.36, "a": 69.94, "b": 47.67},
    {"name": 'Light Pink', "item_number": '810', "series": 1, "pigment_code": 'PW6, PO36, PR188', "lightfastness": 'Excellent', "L": 79.53, "a": 12.97, "b": 12.75},
    {"name": 'Medium Magenta', "item_number": '500', "series": 1, "pigment_code": 'PW6, PR122', "lightfastness": 'Excellent', "L": 58.9, "a": 50.47, "b": -14.87},
    {"name": 'Quinacridone Magenta', "item_number": '114', "series": 1, "pigment_code": 'PR122', "lightfastness": 'Excellent', "L": 34.58, "a": 53.02, "b": 14.57},
    {"name": 'Brilliant Purple', "item_number": '590', "series": 1, "pigment_code": 'PW6, PV23 RS', "lightfastness": 'Very good', "L": 57.39, "a": 19.89, "b": -28.15},
    {"name": 'Dioxazine Purple', "item_number": '186', "series": 1, "pigment_code": 'PV23 RS', "lightfastness": 'Very good', "L": 16.34, "a": 22.17, "b": -28.81},
    {"name": 'Light Blue Violet', "item_number": '680', "series": 1, "pigment_code": 'PW6, PV23 RS, PB29', "lightfastness": 'Very good', "L": 69.25, "a": -1.15, "b": -27.83},
    {"name": 'Ultramarine Blue', "item_number": '380', "series": 1, "pigment_code": 'PB29', "lightfastness": 'Excellent', "L": 25.05, "a": 19.3, "b": -42.18},
    {"name": 'Phthalocyanine Blue', "item_number": '316', "series": 1, "pigment_code": 'PB15:3', "lightfastness": 'Excellent', "L": 25.28, "a": 16.4, "b": -39.93},
    {"name": 'Primary Blue', "item_number": '420', "series": 1, "pigment_code": 'PB15:3', "lightfastness": 'Excellent', "L": 30.47, "a": 17.79, "b": -48.32},
    {"name": 'Cerulean Blue Hue', "item_number": '470', "series": 1, "pigment_code": 'PB29, PB15:3, PG7, PW6', "lightfastness": 'Excellent', "L": 42.75, "a": 4.93, "b": -47.66},
    {"name": 'Light Blue Permanent', "item_number": '770', "series": 1, "pigment_code": 'PW6, PG7, PB15:3', "lightfastness": 'Excellent', "L": 77.84, "a": -16.18, "b": -22.87},
    {"name": 'Turquoise Blue', "item_number": '046', "series": 1, "pigment_code": 'PG7, PB15:3, PW6', "lightfastness": 'Excellent', "L": 52.16, "a": -23.94, "b": -18.92},
    {"name": 'Bright Aqua Green', "item_number": '660', "series": 1, "pigment_code": 'PG7, PW6', "lightfastness": 'Excellent', "L": 69.28, "a": -38.95, "b": -2.79},
    {"name": 'Phthalocyanine Green', "item_number": '317', "series": 1, "pigment_code": 'PG7', "lightfastness": 'Excellent', "L": 29.99, "a": -18.76, "b": -8.97},
    {"name": 'Hooker’s Green Hue Permanent', "item_number": '224', "series": 1, "pigment_code": 'PG7, PBk9, PY74', "lightfastness": 'Excellent', "L": 26.38, "a": -27.09, "b": 15.93},
    {"name": 'Light Green Permanent', "item_number": '312', "series": 1, "pigment_code": 'PG7, PY74, PW6', "lightfastness": 'Excellent', "L": 60.69, "a": -57.44, "b": 37.42},
    {"name": 'Raw Sienna', "item_number": '330', "series": 1, "pigment_code": 'PY42, PR101, PBk9', "lightfastness": 'Excellent', "L": 53.25, "a": 21.89, "b": 46.03},
    {"name": 'Burnt Sienna', "item_number": '127', "series": 1, "pigment_code": 'PBk9, PR101', "lightfastness": 'Excellent', "L": 32.1, "a": 31.36, "b": 30.79},
    {"name": 'Raw Umber', "item_number": '331', "series": 1, "pigment_code": 'PO73, PY139, PB29', "lightfastness": 'Excellent', "L": 15.97, "a": 4.52, "b": 11.2},
    {"name": 'Burnt Umber', "item_number": '128', "series": 1, "pigment_code": 'PBr7', "lightfastness": 'Excellent', "L": 20.39, "a": 13.38, "b": 14.83},
    {"name": 'Unbleached Titanium', "item_number": '434', "series": 1, "pigment_code": 'PW6, PY42, PBk11, PR101', "lightfastness": 'Excellent', "L": 87.69, "a": 0.22, "b": 9.45},
    {"name": 'Transparent Mixing White', "item_number": '430', "series": 1, "pigment_code": 'PW4', "lightfastness": 'Excellent', "L": 94.6, "a": -1.21, "b": 2.29},
    {"name": 'Titanium White', "item_number": '432', "series": 1, "pigment_code": 'PW6', "lightfastness": 'Excellent', "L": 93.75, "a": -0.0, "b": 0.0},
    {"name": 'Neutral Gray 5', "item_number": '599', "series": 1, "pigment_code": 'PY42, PBk9, PW6', "lightfastness": 'Excellent', "L": 53.1, "a": -2.22, "b": -0.77},
    {"name": 'Payne’s Gray', "item_number": '310', "series": 1, "pigment_code": 'PBk9, PBk29, PR122', "lightfastness": 'Excellent', "L": 17.86, "a": -6.35, "b": -10.11},
    {"name": 'Ivory Black', "item_number": '244', "series": 1, "pigment_code": 'PBk9', "lightfastness": 'Excellent', "L": 9.2, "a": 2.69, "b": -5.35},
    {"name": 'Mars Black', "item_number": '276', "series": 1, "pigment_code": 'PBk11', "lightfastness": 'Excellent', "L": 13.07, "a": 2.02, "b": -3.85},
    {"name": 'Iridescent White', "item_number": '238', "series": 2, "lightfastness": 'Not ASTM rated', "L": 85.45, "a": 0.67, "b": 1.35},
    {"name": 'Iridescent Graphite', "item_number": '049', "series": 2, "pigment_code": 'Mica, PBk7', "lightfastness": 'Not ASTM rated', "L": 22.49, "a": 0.07, "b": -4.95},
    {"name": 'Silver', "item_number": '052', "series": 2, "lightfastness": 'Not ASTM rated', "L": 68.26, "a": 0.96, "b": -2.58},
    {"name": 'Gold', "item_number": '051', "series": 2, "lightfastness": 'Not ASTM rated', "L": 66.44, "a": 9.94, "b": 50.59},
    {"name": 'Fluorescent Yellow', "item_number": '981', "series": 2, "lightfastness": 'Not ASTM rated', "L": 81.08, "a": -19.85, "b": 73.79},
    {"name": 'Fluorescent Orange', "item_number": '982', "series": 2, "lightfastness": 'Not ASTM rated', "L": 60.0, "a": 51.72, "b": 59.84},
    {"name": 'Fluorescent Red', "item_number": '983', "series": 2, "lightfastness": 'Not ASTM rated', "L": 50.39, "a": 71.81, "b": 48.65},
    {"name": 'Fluorescent Pink', "item_number": '987', "series": 2, "lightfastness": 'Not ASTM rated', "L": 51.59, "a": 75.05, "b": 20.1},
    {"name": 'Fluorescent Blue', "item_number": '984', "series": 2, "lightfastness": 'Not ASTM rated', "L": 42.63, "a": 4.12, "b": -46.69},
    {"name": 'Fluorescent Green', "item_number": '985', "series": 2, "lightfastness": 'Not ASTM rated', "L": 63.03, "a": -59.27, "b": 39.76},
]
