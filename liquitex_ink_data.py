# rev 2.0
"""
liquitex_ink_data.py

Real data for Liquitex Professional Acrylic Ink, extracted directly from Liquitex's own
product leaflet (LQX-LEAFLET-INK-ENG-WEB.pdf) -- specifically that leaflet's own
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

LIQUITEX_ACRYLIC_INK = [
    {"name": 'Bismuth Yellow', "item_number": '155', "pigment_code": 'PY184', "lightfastness": 'Excellent', "L": 94.61, "a": -13.44, "b": 64.72},
    {"name": 'Cadmium Yellow Light Hue', "item_number": '159', "pigment_code": 'PY138', "lightfastness": 'Excellent', "L": 93.78, "a": -15.32, "b": 92.03},
    {"name": 'Yellow Medium Azo', "item_number": '412', "pigment_code": 'PY74', "lightfastness": 'Excellent', "L": 93.78, "a": -15.32, "b": 92.03},
    {"name": 'Yellow Orange Azo', "item_number": '414', "pigment_code": 'PY83', "lightfastness": 'Excellent', "L": 77.5, "a": 17.21, "b": 70.85},
    {"name": 'Yellow Deep', "item_number": '295', "pigment_code": 'PY74, PO67', "lightfastness": 'Excellent', "L": 76.35, "a": 18.3, "b": 76.66},
    {"name": 'Yellow Orange', "item_number": '298', "pigment_code": 'PY74, PO67', "lightfastness": 'Excellent', "L": 68.7, "a": 33.44, "b": 69.05},
    {"name": 'Bright Orange', "item_number": '720', "pigment_code": 'PO73', "lightfastness": 'Excellent', "L": 62.9, "a": 45.12, "b": 61.2},
    {"name": 'Vivid Red Orange', "item_number": '620', "pigment_code": 'PR188', "lightfastness": 'Excellent', "L": 59.32, "a": 52.67, "b": 59.97},
    {"name": 'Naphthol Red Light', "item_number": '294', "pigment_code": 'PR112', "lightfastness": 'Excellent', "L": 55.08, "a": 63.45, "b": 46.84},
    {"name": 'Pyrrole Red', "item_number": '321', "pigment_code": 'PR254', "lightfastness": 'Excellent', "L": 52.62, "a": 71.43, "b": 29.89},
    {"name": 'Naphthol Crimson', "item_number": '292', "pigment_code": 'PR170', "lightfastness": 'Excellent', "L": 50.13, "a": 70.0, "b": 28.74},
    {"name": 'Perylene Maroon', "item_number": '507', "pigment_code": 'PR179', "lightfastness": 'Excellent', "L": 36.97, "a": 61.1, "b": 22.28},
    {"name": 'Rubine Red', "item_number": '388', "pigment_code": 'PR184', "lightfastness": 'Excellent', "L": 49.0, "a": 76.87, "b": 5.2},
    {"name": 'Quinacridone Magenta', "item_number": '114', "pigment_code": 'PR122', "lightfastness": 'Excellent', "L": 34.95, "a": 54.23, "b": -1.22},
    {"name": 'Deep Violet', "item_number": '115', "pigment_code": 'PR112, PV23 RS', "lightfastness": 'Excellent', "L": 19.53, "a": 43.07, "b": -33.44},
    {"name": 'Purple', "item_number": '015', "pigment_code": 'PR122, PV23', "lightfastness": 'Excellent', "L": 42.96, "a": 41.2, "b": -33.22},
    {"name": 'Prism Violet', "item_number": '391', "pigment_code": 'PR122, PV23', "lightfastness": 'Excellent', "L": 30.16, "a": 42.2, "b": -46.74},
    {"name": 'Dioxazine Purple', "item_number": '186', "pigment_code": 'PV23 RS', "lightfastness": 'Excellent', "L": 8.62, "a": 35.41, "b": -40.81},
    {"name": 'Phthalocyanine Blue Red Shade', "item_number": '314', "pigment_code": 'PB15:3, PV23', "lightfastness": 'Excellent', "L": 6.57, "a": 32.55, "b": -42.89},
    {"name": 'Prussian Blue Hue', "item_number": '320', "pigment_code": 'PB15:3, PV23 RS, PBk7', "lightfastness": 'Excellent', "L": 19.88, "a": 13.95, "b": -40.42},
    {"name": 'Phthalocyanine Blue Green Shade', "item_number": '316', "pigment_code": 'PB15:3', "lightfastness": 'Excellent', "L": 25.09, "a": 5.77, "b": -35.84},
    {"name": 'Cerulean Blue Hue', "item_number": '470', "pigment_code": 'PW6, PB15:3, PG7', "lightfastness": 'Excellent', "L": 41.68, "a": 0.29, "b": -41.75},
    {"name": 'Turquoise', "item_number": '287', "pigment_code": 'PB15:3, PG7', "lightfastness": 'Excellent', "L": 43.31, "a": -17.75, "b": -20.75},
    {"name": 'Turquoise Deep', "item_number": '561', "pigment_code": 'PB15:3, PG7', "lightfastness": 'Excellent', "L": 17.32, "a": -12.9, "b": -7.53},
    {"name": 'Phthalocyanine Green Blue Shade', "item_number": '317', "pigment_code": 'PG7', "lightfastness": 'Excellent', "L": 21.52, "a": -23.73, "b": 7.44},
    {"name": 'Phthalocyanine Green Yellow Shade', "item_number": '319', "pigment_code": 'PG36', "lightfastness": 'Excellent', "L": 34.9, "a": -35.14, "b": 16.77},
    {"name": 'Hooker’s Green Hue Permanent', "item_number": '224', "pigment_code": 'PY83, PG7, PBk7', "lightfastness": 'Excellent', "L": 24.18, "a": -23.51, "b": 9.19},
    {"name": 'Sap Green Permanent', "item_number": '315', "pigment_code": 'PG7, PY83, PBk7', "lightfastness": 'Excellent', "L": 25.15, "a": -30.69, "b": 19.68},
    {"name": 'Vivid Lime Green', "item_number": '740', "pigment_code": 'PY138, PG7', "lightfastness": 'Excellent', "L": 70.73, "a": -44.14, "b": 41.88},
    {"name": 'Yellow Oxide', "item_number": '416', "pigment_code": 'PY42', "lightfastness": 'Excellent', "L": 67.51, "a": 0.85, "b": 66.39},
    {"name": 'Transparent Raw Sienna', "item_number": '332', "pigment_code": 'PY42', "lightfastness": 'Excellent', "L": 52.79, "a": 14.14, "b": 27.15},
    {"name": 'Red Oxide', "item_number": '335', "pigment_code": 'PR101', "lightfastness": 'Excellent', "L": 36.24, "a": 41.1, "b": 35.85},
    {"name": 'Transparent Burnt Sienna', "item_number": '129', "pigment_code": 'PR101', "lightfastness": 'Excellent', "L": 33.0, "a": 26.26, "b": 27.57},
    {"name": 'Transparent Burnt Umber', "item_number": '130', "pigment_code": 'PR101, PBk7', "lightfastness": 'Excellent', "L": 14.42, "a": 5.83, "b": 14.34},
    {"name": 'Transparent Raw Umber', "item_number": '333', "pigment_code": 'PY42, PR101, PBk7', "lightfastness": 'Excellent', "L": 30.15, "a": 16.12, "b": 40.29},
    {"name": 'Sepia', "item_number": '609', "pigment_code": 'PR101, PR179, PBk7', "lightfastness": 'Excellent', "L": 27.06, "a": 29.63, "b": 25.0},
    {"name": 'Titanium White', "item_number": '432', "pigment_code": 'PW6', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
    {"name": 'Neutral Gray 5', "item_number": '599', "pigment_code": 'PW6, PBk7', "lightfastness": 'Excellent', "L": 52.02, "a": 0.23, "b": -1.76},
    {"name": 'Carbon Black', "item_number": '337', "pigment_code": 'PBk7', "lightfastness": 'Excellent', "L": 12.23, "a": 2.14, "b": 0.01},
    {"name": 'Iridescent Bright Silver', "item_number": '236', "lightfastness": 'Not ASTM rated', "L": 76.87, "a": -0.32, "b": -1.25},
    {"name": 'Iridescent Bright Gold', "item_number": '234', "lightfastness": 'Not ASTM rated', "L": 58.48, "a": 10.05, "b": 62.25},
    {"name": 'Iridescent Rose Gold', "item_number": '227', "lightfastness": 'Not ASTM rated', "L": 62.02, "a": 29.53, "b": 15.44},
    {"name": 'Iridescent Rich Bronze', "item_number": '229', "lightfastness": 'Not ASTM rated', "L": 55.45, "a": 12.05, "b": 28.98},
    {"name": 'Iridescent Rich Copper', "item_number": '230', "lightfastness": 'Not ASTM rated', "L": 31.21, "a": 36.41, "b": 37.34},
    {"name": 'Fluorescent Pink', "item_number": '987', "lightfastness": 'Not ASTM rated', "L": 51.21, "a": 72.58, "b": 0.48},
    {"name": 'Fluorescent Red', "item_number": '983', "lightfastness": 'Not ASTM rated', "L": 58.92, "a": 57.62, "b": 30.97},
    {"name": 'Fluorescent Orange', "item_number": '982', "lightfastness": 'Not ASTM rated', "L": 70.21, "a": 29.8, "b": 70.49},
    {"name": 'Fluorescent Yellow', "item_number": '981', "lightfastness": 'Not ASTM rated', "L": 92.77, "a": -13.25, "b": 90.13},
    {"name": 'Fluorescent Green', "item_number": '985', "lightfastness": 'Not ASTM rated', "L": 68.29, "a": -49.52, "b": 49.54},
    {"name": 'Fluorescent Blue', "item_number": '984', "lightfastness": 'Not ASTM rated', "L": 59.25, "a": -8.41, "b": -44.26},
    {"name": 'Muted Pink', "item_number": '504', "pigment_code": 'PY42, PR122, PV23', "lightfastness": 'Excellent', "L": 40.52, "a": 41.46, "b": 12.56},
    {"name": 'Muted Violet', "item_number": '502', "pigment_code": 'PR122, PBk7', "lightfastness": 'Excellent', "L": 31.39, "a": 26.71, "b": -6.08},
    {"name": 'Muted Grey', "item_number": '505', "pigment_code": 'PY42, PB15:3, PV23', "lightfastness": 'Excellent', "L": 33.89, "a": 1.73, "b": -3.38},
    {"name": 'Muted Turquoise', "item_number": '503', "pigment_code": 'PV23, PB15:3, PG7, PBk7', "lightfastness": 'Excellent', "L": 37.42, "a": -14.4, "b": -19.52},
    {"name": 'Muted Green', "item_number": '501', "pigment_code": 'PV23, PG36', "lightfastness": 'Excellent', "L": 39.25, "a": -25.0, "b": 4.16},
]
