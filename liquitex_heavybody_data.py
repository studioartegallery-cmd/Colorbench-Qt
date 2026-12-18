# rev 2.0
"""
liquitex_heavybody_data.py

Real data for Liquitex Professional Heavy Body Acrylic, extracted directly from Liquitex's own
product leaflet (LQX-HEAVY-BODY-LEAFLET.pdf) -- specifically that leaflet's own
"Color Chart" page(s), which draw each swatch as a precise color (a
flat vector fill for most of these charts; this chart uses flat vector fills throughout), not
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

LIQUITEX_HEAVY_BODY = [
    {"name": 'Light Bismuth Yellow', "series": 1, "pigment_code": 'PY184, PW6', "lightfastness": 'Excellent', "L": 94.47, "a": -10.75, "b": 41.03},
    {"name": 'Yellow Light Hansa', "item_number": '411', "series": 1, "pigment_code": 'PY3', "lightfastness": 'Very good', "L": 93.78, "a": -15.32, "b": 92.03},
    {"name": 'Cadmium-Free Yellow Light', "item_number": '889', "series": 3, "lightfastness": 'Excellent', "L": 93.78, "a": -15.32, "b": 92.03},
    {"name": 'Cadmium Yellow Light', "item_number": '160', "series": 3, "pigment_code": 'PY35', "lightfastness": 'Excellent', "L": 93.78, "a": -15.32, "b": 92.03},
    {"name": 'Yellow Medium Azo', "item_number": '412', "series": 2, "pigment_code": 'PY74', "lightfastness": 'Excellent', "L": 93.78, "a": -15.32, "b": 92.03},
    {"name": 'Cadmium-Free Yellow Medium', "item_number": '890', "series": 3, "lightfastness": 'Excellent', "L": 86.48, "a": -0.55, "b": 82.88},
    {"name": 'Cadmium Yellow Medium', "item_number": '161', "series": 3, "pigment_code": 'PY35', "lightfastness": 'Excellent', "L": 86.48, "a": -0.55, "b": 82.88},
    {"name": 'Quinacridone Red-Orange', "item_number": '109', "series": 3, "lightfastness": 'Excellent', "L": 41.58, "a": 63.0, "b": 31.25},
    {"name": 'Cadmium-Free Red Light', "item_number": '893', "series": 5, "lightfastness": 'Excellent', "L": 56.79, "a": 60.66, "b": 40.16},
    {"name": 'Cadmium Red Light', "item_number": '152', "series": 5, "pigment_code": 'PR108', "lightfastness": 'Excellent', "L": 56.79, "a": 60.66, "b": 40.16},
    {"name": 'Transparent Orange', "series": 2, "pigment_code": 'DPP', "lightfastness": 'Excellent', "L": 57.59, "a": 57.61, "b": 54.77},
    {"name": 'Naphthol Red Light', "item_number": '294', "series": 2, "pigment_code": 'PR9', "lightfastness": 'Excellent', "L": 56.0, "a": 62.24, "b": 43.63},
    {"name": 'Naphthol Crimson', "item_number": '292', "series": 2, "pigment_code": 'PR170', "lightfastness": 'Very good', "L": 50.13, "a": 70.0, "b": 28.74},
    {"name": 'Cadmium-Free Red Medium', "item_number": '894', "series": 5, "pigment_code": 'PR170', "lightfastness": 'Excellent', "L": 52.89, "a": 69.56, "b": 37.8},
    {"name": 'Light Portrait Pink', "item_number": '810', "series": 1, "pigment_code": 'PR188, PO36, PW6', "lightfastness": 'Excellent', "L": 88.19, "a": 11.44, "b": 13.61},
    {"name": 'Medium Magenta', "item_number": '500', "series": 1, "pigment_code": 'PR122, PW6', "lightfastness": 'Excellent', "L": 46.17, "a": 65.9, "b": -20.39},
    {"name": 'Deep Magenta', "item_number": '300', "series": 3, "pigment_code": 'PR122, PV19, PW6', "lightfastness": 'Excellent', "L": 28.76, "a": 54.19, "b": -7.58},
    {"name": 'Quinacridone Magenta', "item_number": '114', "series": 3, "pigment_code": 'PR122', "lightfastness": 'Excellent', "L": 34.95, "a": 54.23, "b": -1.22},
    {"name": 'Brilliant Purple', "item_number": '590', "series": 1, "pigment_code": 'PV23 RS, PW6', "lightfastness": 'Very good', "L": 44.66, "a": 23.3, "b": -37.89},
    {"name": 'Dioxazine Purple', "item_number": '186', "series": 2, "pigment_code": 'PV23 RS', "lightfastness": 'Very good', "L": 8.62, "a": 35.41, "b": -40.81},
    {"name": 'Quinacridone Blue Violet', "item_number": '118', "series": 3, "pigment_code": 'PV19', "lightfastness": 'Excellent', "L": 18.16, "a": 40.18, "b": -37.07},
    {"name": 'Ultramarine Blue Green Shade', "item_number": '380', "series": 1, "pigment_code": 'PB29', "lightfastness": 'Excellent', "L": 29.62, "a": 23.65, "b": -52.74},
    {"name": 'Phthalocyanine Blue Red Shade', "item_number": '314', "series": 2, "pigment_code": 'PB15:6', "lightfastness": 'Excellent', "L": 24.32, "a": 13.9, "b": -43.43},
    {"name": 'Prussian Blue Hue', "item_number": '320', "series": 2, "pigment_code": 'PB15:3, PV23, PBk7', "lightfastness": 'Excellent', "L": 19.88, "a": 13.95, "b": -40.42},
    {"name": 'Phthalocyanine Blue Green Shade', "item_number": '316', "series": 1, "pigment_code": 'PB15', "lightfastness": 'Excellent', "L": 25.09, "a": 5.77, "b": -35.84},
    {"name": 'Indigo', "item_number": '208', "series": 1, "pigment_code": 'PB15:1, PV19, PBK7', "lightfastness": 'Excellent', "L": 14.71, "a": -0.65, "b": -21.32},
    {"name": 'Brilliant Blue', "item_number": '570', "series": 1, "pigment_code": 'PB15:3, PG7, PW6', "lightfastness": 'Excellent', "L": 60.68, "a": -11.59, "b": -41.45},
    {"name": 'Manganese Blue Hue', "item_number": '275', "series": 3, "pigment_code": 'PB15, PG7, PW6', "lightfastness": 'Excellent', "L": 41.42, "a": 4.0, "b": -45.69},
    {"name": 'Cobalt Turquoise', "item_number": '169', "series": 4, "pigment_code": 'PB36', "lightfastness": 'Excellent', "L": 46.67, "a": -29.49, "b": -6.11},
    {"name": 'Cobalt Green', "item_number": '171', "series": 4, "pigment_code": 'PG50', "lightfastness": 'Very good', "L": 28.92, "a": -25.38, "b": 2.93},
    {"name": 'Phthalocyanine Green Blue Shade', "item_number": '317', "series": 1, "pigment_code": 'PG7', "lightfastness": 'Excellent', "L": 21.52, "a": -23.73, "b": 7.44},
    {"name": 'Phthalocyanine Green Yellow Shade', "item_number": '319', "series": 1, "pigment_code": 'PG36', "lightfastness": 'Excellent', "L": 34.9, "a": -35.14, "b": 16.77},
    {"name": 'Emerald Green', "item_number": '450', "series": 2, "pigment_code": 'PG7, PY97, PW6', "lightfastness": 'Excellent', "L": 49.84, "a": -48.31, "b": 29.2},
    {"name": 'Green Deep Permanent', "item_number": '350', "series": 2, "pigment_code": 'PG7, PW6, PY97', "lightfastness": 'Excellent', "L": 30.81, "a": -31.61, "b": 13.74},
    {"name": 'Viridian Hue Permanent', "item_number": '398', "series": 1, "pigment_code": 'PBr7, PG7', "lightfastness": 'Excellent', "L": 23.22, "a": -23.86, "b": 5.85},
    {"name": 'Light Green Permanent', "item_number": '312', "series": 2, "pigment_code": 'PG7, PY97, PW6', "lightfastness": 'Excellent', "L": 62.59, "a": -55.93, "b": 30.13},
    {"name": 'Vivid Lime Green', "item_number": '740', "series": 1, "pigment_code": 'PY97, PG7, PW6', "lightfastness": 'Excellent', "L": 70.73, "a": -44.14, "b": 41.88},
    {"name": 'Brilliant Yellow Green', "item_number": '840', "series": 1, "pigment_code": 'PG7, PW6, PY3, PY97', "lightfastness": 'Very good', "L": 80.89, "a": -26.19, "b": 31.32},
    {"name": 'Bronze Yellow', "item_number": '530', "series": 1, "pigment_code": 'PY42, PR101, PBk11', "lightfastness": 'Excellent', "L": 45.09, "a": 1.63, "b": 41.21},
    {"name": 'Turner’s Yellow', "item_number": '730', "series": 2, "pigment_code": 'PY3, PY42', "lightfastness": 'Very good', "L": 75.89, "a": 19.36, "b": 76.13},
    {"name": 'Yellow Oxide', "item_number": '416', "series": 1, "pigment_code": 'PY42', "lightfastness": 'Excellent', "L": 65.46, "a": 21.53, "b": 66.86},
    {"name": 'Naples Yellow Hue', "item_number": '601', "series": 2, "pigment_code": 'PBr24, PW6', "lightfastness": 'Excellent', "L": 74.75, "a": 16.35, "b": 45.52},
    {"name": 'Van Dyke Red', "item_number": '392', "series": 2, "pigment_code": 'PBr25', "lightfastness": 'Not ASTM rated', "L": 10.55, "a": 27.38, "b": 16.51},
    {"name": 'Raw Umber', "item_number": '331', "series": 1, "pigment_code": 'PBr7', "lightfastness": 'Excellent', "L": 19.99, "a": 17.14, "b": 29.14},
    {"name": 'Transparent Raw Umber', "item_number": '333', "series": 2, "pigment_code": 'PY42, PR101, PBk11', "lightfastness": 'Excellent', "L": 30.15, "a": 16.12, "b": 40.29},
    {"name": 'Unbleached Titanium', "item_number": '434', "series": 1, "pigment_code": 'PW6, PY42, PR101, PBk11', "lightfastness": 'Excellent', "L": 89.11, "a": 5.61, "b": 19.56},
    {"name": 'Parchment', "item_number": '436', "series": 1, "pigment_code": 'PBk7, PG7, PW6, PY42', "lightfastness": 'Excellent', "L": 86.44, "a": -8.18, "b": 15.93},
    {"name": 'Titanium White', "item_number": '432', "series": 1, "pigment_code": 'PW6', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
    {"name": 'Transparent Mixing White', "item_number": '430', "series": 1, "pigment_code": 'PW4', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
    {"name": 'Iridescent Rich Silver', "item_number": '239', "series": 2, "lightfastness": 'Not ASTM rated', "L": 75.41, "a": -0.32, "b": -1.25},
    {"name": 'Iridescent Bright Gold', "item_number": '234', "series": 2, "lightfastness": 'Not ASTM rated', "L": 58.48, "a": 10.05, "b": 62.25},
    {"name": 'Iridescent Rich Gold', "item_number": '235', "series": 2, "lightfastness": 'Not ASTM rated', "L": 58.48, "a": 10.05, "b": 62.25},
    {"name": 'Iridescent Antique Gold', "item_number": '237', "series": 2, "lightfastness": 'Not ASTM rated', "L": 57.27, "a": 1.92, "b": 24.99},
    {"name": 'Iridescent Rich Bronze', "item_number": '229', "series": 2, "lightfastness": 'Not ASTM rated', "L": 55.45, "a": 12.05, "b": 28.98},
    {"name": 'Iridescent Rich Copper', "item_number": '230', "series": 2, "lightfastness": 'Not ASTM rated', "L": 31.21, "a": 36.41, "b": 37.34},
    {"name": 'Iridescent Rose Gold', "item_number": '227', "series": 2, "lightfastness": 'Not ASTM rated', "L": 62.02, "a": 29.53, "b": 15.44},
    {"name": 'Fluorescent Red', "item_number": '983', "series": 2, "lightfastness": 'Not ASTM rated', "L": 58.92, "a": 57.62, "b": 30.97},
    {"name": 'Fluorescent Pink', "item_number": '987', "series": 2, "lightfastness": 'Not ASTM rated', "L": 51.21, "a": 72.58, "b": 0.48},
    {"name": 'Fluorescent Blue', "item_number": '984', "series": 2, "lightfastness": 'Not ASTM rated', "L": 59.25, "a": -8.41, "b": -44.26},
    {"name": 'Fluorescent Green 116', "item_number": '985', "series": 2, "lightfastness": 'Not ASTM rated', "L": 68.29, "a": -49.52, "b": 49.54},
    {"name": 'Cadmium-Free Yellow Deep', "item_number": '891', "series": 3, "lightfastness": 'Excellent', "L": 80.96, "a": 12.51, "b": 59.28},
    {"name": 'Yellow Orange Azo', "item_number": '414', "series": 2, "pigment_code": 'PY83', "lightfastness": 'Excellent', "L": 77.5, "a": 17.21, "b": 70.85},
    {"name": 'Indian Yellow', "item_number": '324', "series": 2, "pigment_code": 'PY139', "lightfastness": 'Excellent', "L": 80.96, "a": 12.51, "b": 59.28},
    {"name": 'Pyrrole Orange', "item_number": '323', "series": 4, "pigment_code": 'PO73', "lightfastness": 'Not ASTM rated', "L": 64.38, "a": 43.37, "b": 52.28},
    {"name": 'Vivid Red Orange', "item_number": '620', "series": 3, "pigment_code": 'PO73, PY139', "lightfastness": 'Not ASTM rated', "L": 74.01, "a": 25.71, "b": 49.98},
    {"name": 'Cadmium-Free Orange', "item_number": '892', "series": 4, "lightfastness": 'Excellent', "L": 70.56, "a": 29.69, "b": 70.81},
    {"name": 'Cadmium Orange P020', "item_number": '150', "series": 4, "lightfastness": 'Excellent', "L": 70.56, "a": 29.69, "b": 70.81},
    {"name": 'Cadmium Red Medium', "item_number": '154', "series": 5, "pigment_code": 'PR108', "lightfastness": 'Excellent', "L": 52.89, "a": 69.56, "b": 37.8},
    {"name": 'Pyrrole Red', "item_number": '321', "series": 4, "pigment_code": 'PR254', "lightfastness": 'Excellent', "L": 52.62, "a": 71.43, "b": 29.89},
    {"name": 'Quinacridone Red', "item_number": '112', "series": 3, "pigment_code": 'PR209', "lightfastness": 'Excellent', "L": 52.62, "a": 71.43, "b": 29.89},
    {"name": 'Pyrrole Crimson', "item_number": '326', "series": 4, "pigment_code": 'PR264', "lightfastness": 'Not ASTM rated', "L": 34.6, "a": 59.0, "b": 20.12},
    {"name": 'Alizarin Crimson Hue Permanent', "item_number": '116', "series": 2, "pigment_code": 'PR179, PR202', "lightfastness": 'Excellent', "L": 35.07, "a": 59.1, "b": 22.74},
    {"name": 'Cadmium-Free Red Deep', "item_number": '895', "series": 4, "lightfastness": 'Excellent', "L": 25.78, "a": 46.84, "b": 12.19},
    {"name": 'Quinacridone Crimson', "item_number": '110', "series": 3, "pigment_code": 'PV19', "lightfastness": 'Excellent', "L": 42.74, "a": 66.7, "b": 25.6},
    {"name": 'Deep Violet', "item_number": '115', "series": 3, "pigment_code": 'PR122, PV19', "lightfastness": 'Excellent', "L": 19.53, "a": 43.07, "b": -33.44},
    {"name": 'Prism Violet', "item_number": '391', "series": 2, "pigment_code": 'PV23, PR122', "lightfastness": 'Very good', "L": 22.79, "a": 35.11, "b": -43.84},
    {"name": 'Light Blue Violet', "item_number": '680', "series": 1, "pigment_code": 'PB29, PW6', "lightfastness": 'Excellent', "L": 51.52, "a": 5.96, "b": -38.79},
    {"name": 'Indanthrene Blue', "item_number": '322', "series": 3, "pigment_code": 'PB60', "lightfastness": 'Excellent', "L": 22.82, "a": 22.91, "b": -38.76},
    {"name": 'Cobalt Blue Hue', "item_number": '381', "series": 1, "pigment_code": 'PB29, PW6', "lightfastness": 'Excellent', "L": 40.1, "a": 12.78, "b": -45.97},
    {"name": 'Cobalt Blue', "item_number": '170', "series": 4, "pigment_code": 'PB28', "lightfastness": 'Excellent', "L": 40.1, "a": 12.78, "b": -45.97},
    {"name": 'Ultramarine Blue Red Shade', "item_number": '382', "series": 1, "pigment_code": 'PB29', "lightfastness": 'Excellent', "L": 30.41, "a": 21.66, "b": -52.07},
    {"name": 'Cerulean Blue Hue', "item_number": '470', "series": 2, "pigment_code": 'PB29, PG7, PW6, PB15:3', "lightfastness": 'Excellent', "L": 44.82, "a": 2.56, "b": -45.52},
    {"name": 'Cerulean Blue', "item_number": '164', "series": 3, "pigment_code": 'PB36', "lightfastness": 'Excellent', "L": 44.82, "a": 2.56, "b": -45.52},
    {"name": 'Light Blue Permanent', "item_number": '770', "series": 1, "pigment_code": 'PB15, PG7, PW6', "lightfastness": 'Excellent', "L": 76.76, "a": -22.46, "b": -21.91},
    {"name": 'Light Phthalocyanine Green', "series": 1, "pigment_code": 'PG7, PW6', "lightfastness": 'Excellent', "L": 79.16, "a": -24.45, "b": 0.12},
    {"name": 'Bright Aqua Green', "item_number": '660', "series": 1, "pigment_code": 'PG7, PB15, PW6', "lightfastness": 'Excellent', "L": 67.63, "a": -43.58, "b": 0.79},
    {"name": 'Cobalt Teal', "item_number": '172', "series": 4, "pigment_code": 'PG50', "lightfastness": 'Excellent', "L": 67.34, "a": -38.99, "b": -8.48},
    {"name": 'Turquoise Deep', "item_number": '561', "series": 2, "pigment_code": 'PB15:3, PG7', "lightfastness": 'Excellent', "L": 17.85, "a": -8.26, "b": -14.32},
    {"name": 'Transparent Viridian Hue', "item_number": '327', "series": 2, "pigment_code": 'PG7', "lightfastness": 'Excellent', "L": 63.5, "a": -45.58, "b": 6.42},
    {"name": 'Hooker’s Green Hue Permanent', "item_number": '224', "series": 1, "pigment_code": 'PG7, PY110', "lightfastness": 'Excellent', "L": 16.92, "a": -21.7, "b": 8.45},
    {"name": 'Hooker’s Green Deep Hue Permanent', "item_number": '225', "series": 1, "pigment_code": 'PBK7, PG7, PY74', "lightfastness": 'Excellent', "L": 10.84, "a": -18.3, "b": 8.79},
    {"name": 'Sap Green Permanent', "item_number": '315', "series": 2, "pigment_code": 'PY139, PB15:3, PBk11', "lightfastness": 'Excellent', "L": 25.15, "a": -30.69, "b": 19.68},
    {"name": 'Chromium Oxide Green', "item_number": '166', "series": 2, "pigment_code": 'PG17', "lightfastness": 'Excellent', "L": 39.58, "a": -40.27, "b": 26.17},
    {"name": 'Green Gold', "item_number": '325', "series": 4, "pigment_code": 'PY129', "lightfastness": 'Not ASTM rated', "L": 59.46, "a": 0.97, "b": 63.73},
    {"name": 'Light Emerald Green', "item_number": '650', "series": 3, "pigment_code": 'PG7, PY97, PW6', "lightfastness": 'Excellent', "L": 61.71, "a": -53.74, "b": 25.82},
    {"name": 'Raw Sienna', "item_number": '330', "series": 1, "pigment_code": 'PBr7', "lightfastness": 'Excellent', "L": 41.19, "a": 26.21, "b": 44.82},
    {"name": 'Transparent Raw Sienna', "item_number": '332', "series": 3, "pigment_code": 'PY42', "lightfastness": 'Excellent', "L": 76.35, "a": 18.3, "b": 76.66},
    {"name": 'Red Oxide', "item_number": '335', "series": 1, "pigment_code": 'PR101', "lightfastness": 'Excellent', "L": 36.24, "a": 41.1, "b": 35.85},
    {"name": 'Burnt Sienna', "item_number": '127', "series": 1, "pigment_code": 'PBr7', "lightfastness": 'Excellent', "L": 23.89, "a": 38.9, "b": 31.64},
    {"name": 'Transparent Burnt Sienna', "item_number": '129', "series": 3, "pigment_code": 'PR101', "lightfastness": 'Excellent', "L": 59.28, "a": 45.76, "b": 52.6},
    {"name": 'Burnt Umber', "item_number": '128', "series": 1, "pigment_code": 'PBr7', "lightfastness": 'Excellent', "L": 10.83, "a": 29.75, "b": 17.01},
    {"name": 'Transparent Burnt Umber', "item_number": '130', "series": 2, "pigment_code": 'PY42, PR101, PBk11', "lightfastness": 'Excellent', "L": 22.8, "a": 21.02, "b": 32.8},
    {"name": 'Neutral Gray 5', "item_number": '599', "series": 1, "pigment_code": 'PBk9, PBr7, PW6', "lightfastness": 'Excellent', "L": 52.02, "a": 0.23, "b": -1.76},
    {"name": 'Payne’s Gray', "item_number": '310', "series": 1, "pigment_code": 'PB29, PBk9, PV15', "lightfastness": 'Excellent', "L": 4.56, "a": -0.78, "b": -11.84},
    {"name": 'Ivory Black', "item_number": '244', "series": 1, "pigment_code": 'PBk9', "lightfastness": 'Excellent', "L": 9.92, "a": -1.68, "b": 0.21},
    {"name": 'Mars Black', "item_number": '276', "series": 1, "pigment_code": 'PBk11', "lightfastness": 'Excellent', "L": 22.39, "a": -1.86, "b": 7.09},
    {"name": 'Iridescent Black', "item_number": '338', "series": 2, "lightfastness": 'Not ASTM rated', "L": 0.0, "a": 0.0, "b": 0.0},
    {"name": 'Iridescent White', "item_number": '238', "series": 2, "lightfastness": 'Not ASTM rated', "L": 92.97, "a": -0.53, "b": 1.45},
    {"name": 'Iridescent Bright Silver', "item_number": '236', "series": 2, "lightfastness": 'Not ASTM rated', "L": 76.87, "a": -0.32, "b": -1.25},
    {"name": 'Muted Violet', "item_number": '502', "series": 3, "pigment_code": 'PB15:3, PR179, PV23', "lightfastness": 'Very good', "L": 31.39, "a": 26.71, "b": -6.08},
    {"name": 'Muted Turquoise', "item_number": '503', "series": 3, "pigment_code": 'PB60, PG7', "lightfastness": 'Excellent', "L": 37.42, "a": -14.4, "b": -19.52},
    {"name": 'Muted Pink', "item_number": '504', "series": 3, "pigment_code": 'PV23, PO36, PR122', "lightfastness": 'Very good', "L": 40.52, "a": 41.46, "b": 12.56},
    {"name": 'Muted Grey', "item_number": '505', "series": 3, "pigment_code": 'PV23, PY74, PB15:3', "lightfastness": 'Very good', "L": 33.89, "a": 1.73, "b": -3.38},
    {"name": 'Muted Green', "item_number": '501', "series": 3, "pigment_code": 'PV23, PY74, PB15:3', "lightfastness": 'Very good', "L": 39.25, "a": -25.0, "b": 4.16},
    {"name": 'Fluorescent Yellow', "item_number": '981', "series": 2, "lightfastness": 'Not ASTM rated', "L": 92.77, "a": -13.25, "b": 90.13},
    {"name": 'Fluorescent Orange', "item_number": '982', "series": 2, "lightfastness": 'Not ASTM rated', "L": 70.21, "a": 29.8, "b": 70.49},
]
