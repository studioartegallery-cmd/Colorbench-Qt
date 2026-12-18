# rev 1.0
"""
winton_oil_data.py

Real data for Winsor & Newton Winton Oil Colour, pulled from two of
Winsor & Newton's own documents together:

  - Winton_color_chart.pdf (their real Colour Chart leaflet) supplies
    the color itself. Same approach as the Liquitex data: each swatch
    on the chart is a flat vector-filled rectangle in the PDF's own
    drawing data, read directly rather than sampled from a rendered
    image -- the literal printed production color, not a guess.
    Titanium White, Zinc White, Soft Mixing White and Flake White Hue
    are the one exception: their swatches genuinely carry no fill of
    their own in the source file (a white swatch on a white page
    needs none), so these four are recorded as pure white (#FFFFFF),
    honestly reflecting that the chart itself draws no distinction
    between them, not a guess standing in for one.
  - Winton_Oil_Colour...pdf (a plain data table, no swatches at all)
    supplies opacity, pigment code(s), and series, matched onto the
    color-chart's names. 8 of these 55 colors don't appear in that
    table under a matching name (a handful of naming differences
    between the two documents, e.g. "Cadmium Lemon Hue" here vs.
    "Cadmium Lemon" there) -- those 8 simply have no opacity/pigment/
    series recorded rather than a guessed match forced onto them.

Same dict shape as golden_fluid_data.py and the liquitex_*_data.py
files -- see golden_fluid_data.py's own docstring for what each key
means. lightfastness is spelled out ("Excellent" / "Very good") to
match that same vocabulary, translated from the chart's own "I" / "II"
coding. tint_strength, munsell, gloss, and viscosity_cps aren't
available from either source and are simply absent from these dicts,
same "don't have it, don't fake it" choice as every other data file
here.
"""

WINTON_OIL = [
    {"name": 'Lemon Yellow Hue', "item_number": '346', "series": 1, "pigment_code": 'PW6, PY73', "opacity": 'opaque', "lightfastness": 'Very good', "L": 92.31, "a": -15.51, "b": 87.27},
    {"name": 'Cadmium Lemon Hue', "item_number": '087', "lightfastness": 'Very good', "L": 92.31, "a": -15.51, "b": 87.27},
    {"name": 'Cadmium Yellow Pale Hue', "item_number": '119', "series": 1, "pigment_code": 'PY74', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 93.43, "a": -14.51, "b": 72.01},
    {"name": 'Chrome Yellow Hue', "item_number": '149', "lightfastness": 'Excellent', "L": 88.08, "a": -6.62, "b": 87.53},
    {"name": 'Cadmium Yellow Hue', "item_number": '109', "series": 1, "pigment_code": 'PO73, PY65', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 89.19, "a": -8.16, "b": 88.05},
    {"name": 'Cadmium Yellow Deep Hue', "item_number": '115', "series": 1, "pigment_code": 'PO73, PW6, PY65', "opacity": 'opaque', "lightfastness": 'Very good', "L": 67.1, "a": 36.69, "b": 66.87},
    {"name": 'Cadmium Orange Hue', "item_number": '090', "series": 1, "pigment_code": 'PO73, PY65', "opacity": 'opaque', "lightfastness": 'Very good', "L": 57.6, "a": 56.22, "b": 52.81},
    {"name": 'Permanent Rose', "item_number": '502', "series": 1, "pigment_code": 'PV19', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 51.0, "a": 76.98, "b": 18.1},
    {"name": 'Permanent Crimson Lake', "item_number": '478', "lightfastness": 'Excellent', "L": 42.15, "a": 57.22, "b": 31.06},
    {"name": 'Permanent Alizarin Crimson', "item_number": '468', "series": 1, "pigment_code": 'PR177', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 34.88, "a": 48.86, "b": 23.86},
    {"name": 'Magenta', "item_number": '380', "series": 1, "pigment_code": 'PB15:3, PR122, PW6', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 31.92, "a": 43.75, "b": -3.57},
    {"name": 'Quinacridone Deep Pink', "item_number": '250', "series": 1, "pigment_code": 'PB29, PV19', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 31.67, "a": 37.86, "b": -1.47},
    {"name": 'Cobalt Violet Hue', "item_number": '194', "series": 1, "pigment_code": 'PV19, PV23', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 30.07, "a": 33.57, "b": -19.1},
    {"name": 'Dioxazine Purple', "item_number": '229', "series": 1, "pigment_code": 'PV23', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 26.37, "a": 37.41, "b": -44.92},
    {"name": 'Permanent Green Light', "item_number": '483', "series": 1, "pigment_code": 'PB15:3, PW6, PY74', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 64.29, "a": -57.95, "b": 42.76},
    {"name": 'Chrome Green Hue', "item_number": '145', "lightfastness": 'Excellent', "L": 64.11, "a": -54.84, "b": 26.34},
    {"name": 'Phthalo Yellow Green', "item_number": '403', "series": 1, "pigment_code": 'PG7, PY74', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 67.87, "a": -49.88, "b": 48.6},
    {"name": 'Azo Yellow Green', "item_number": '280', "series": 1, "pigment_code": 'PG7, PR101, PY42, PY74', "opacity": 'semi-opaque', "lightfastness": 'Excellent', "L": 53.34, "a": -3.14, "b": 47.06},
    {"name": 'Viridian Hue', "item_number": '696', "series": 1, "pigment_code": 'PG7', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 50.61, "a": -39.47, "b": 7.83},
    {"name": 'Phthalo Deep Green', "item_number": '048', "series": 1, "pigment_code": 'PG7, PR177', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 11.85, "a": -8.49, "b": -9.53},
    {"name": 'Oxide of Chromium', "item_number": '459', "series": 1, "pigment_code": 'PG17', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 50.61, "a": -39.47, "b": 7.83},
    {"name": 'Light Red', "item_number": '362', "series": 1, "pigment_code": 'PR101', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 41.63, "a": 45.35, "b": 29.11},
    {"name": 'Indian Red', "item_number": '317', "series": 1, "pigment_code": 'PR101', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 33.97, "a": 33.53, "b": 16.81},
    {"name": 'Burnt Sienna', "item_number": '074', "series": 1, "pigment_code": 'PR101', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 42.72, "a": 44.67, "b": 45.87},
    {"name": 'Burnt Umber', "item_number": '076', "series": 1, "pigment_code": 'PBr7', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 22.52, "a": 19.02, "b": 32.35},
    {"name": 'Vandyke Brown', "item_number": '676', "series": 1, "pigment_code": 'PBk9, PBr7, PR101', "opacity": 'transparent', "lightfastness": 'Very good', "L": 22.52, "a": 19.02, "b": 32.35},
    {"name": 'Raw Umber', "item_number": '554', "series": 1, "pigment_code": 'PBk9, PBr7', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 13.55, "a": 17.92, "b": 17.68},
    {"name": "Payne's Gray", "item_number": '465', "series": 1, "pigment_code": 'PB29, PBk19, PBk6', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 41.91, "a": -1.81, "b": -3.19},
    {"name": 'Cadmium Scarlet Hue', "item_number": '107', "series": 1, "pigment_code": 'PO73, PR188, PV19, PY74', "opacity": 'semi-opaque', "lightfastness": 'Excellent', "L": 50.89, "a": 72.67, "b": 51.82},
    {"name": 'Scarlet Lake', "item_number": '603', "lightfastness": 'Excellent', "L": 52.01, "a": 70.57, "b": 49.93},
    {"name": 'Cadmium Red Hue', "item_number": '095', "series": 1, "pigment_code": 'PR170, PR188', "opacity": 'opaque', "lightfastness": 'Very good', "L": 44.96, "a": 64.56, "b": 42.09},
    {"name": 'Vermilion Hue', "item_number": '682', "series": 1, "pigment_code": 'PO36, PR170, PW6', "opacity": 'opaque', "lightfastness": 'Very good', "L": 48.51, "a": 70.37, "b": 39.63},
    {"name": 'Cadmium Red Deep Hue', "item_number": '098', "series": 1, "pigment_code": 'PO36, PR170', "opacity": 'opaque', "lightfastness": 'Very good', "L": 44.17, "a": 63.98, "b": 35.92},
    {"name": 'Permanent Geranium Lake', "item_number": '480', "lightfastness": 'Very good', "L": 51.2, "a": 73.94, "b": 39.32},
    {"name": 'Pale Rose Blush', "item_number": '257', "series": 1, "pigment_code": 'PV19, PW5, PW6, PY42', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 70.8, "a": 33.75, "b": 27.57},
    {"name": 'Cerulean Blue Hue', "item_number": '138', "series": 1, "pigment_code": 'PB15:1, PG7, PW4', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 60.09, "a": -10.47, "b": -42.38},
    {"name": 'Cobalt Blue Hue', "item_number": '179', "series": 1, "pigment_code": 'PB15:1, PB29, PW5', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 47.84, "a": -0.45, "b": -45.34},
    {"name": 'Dioxazine Blue', "item_number": '406', "series": 1, "pigment_code": 'PB29, PV23', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 18.56, "a": 18.89, "b": -33.98},
    {"name": 'French Ultramarine', "item_number": '263', "series": 1, "pigment_code": 'PB29', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 30.41, "a": 21.66, "b": -52.07},
    {"name": 'Phthalo Blue', "item_number": '516', "series": 1, "pigment_code": 'PB15', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 28.03, "a": 5.28, "b": -37.44},
    {"name": 'Prussian Blue', "item_number": '538', "series": 1, "pigment_code": 'PB27', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 28.03, "a": 5.28, "b": -37.44},
    {"name": 'Emerald Green', "item_number": '241', "lightfastness": 'Excellent', "L": 65.64, "a": -49.78, "b": 14.97},
    {"name": 'Terre Verte', "item_number": '637', "series": 1, "pigment_code": 'PG23, PG7', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 44.18, "a": -27.13, "b": 35.22},
    {"name": 'Dark Verdigris', "item_number": '405', "series": 1, "pigment_code": 'PB29, PY74', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 24.58, "a": -23.03, "b": 3.85},
    {"name": 'Sap Green', "item_number": '599', "series": 1, "pigment_code": 'PB15, PY110', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 35.95, "a": -22.74, "b": 34.52},
    {"name": 'Azo Brown', "item_number": '389', "series": 1, "pigment_code": 'PV23, PY74', "opacity": 'semi-transparent', "lightfastness": 'Excellent', "L": 35.59, "a": 0.67, "b": 30.69},
    {"name": 'Naples Yellow Hue', "item_number": '422', "series": 1, "pigment_code": 'PR101, PW6, PY42', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 87.04, "a": 3.34, "b": 53.33},
    {"name": 'Yellow Ochre', "item_number": '744', "series": 1, "pigment_code": 'PY42', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 49.06, "a": 18.35, "b": 52.08},
    {"name": 'Raw Sienna', "item_number": '552', "series": 1, "pigment_code": 'PR101, PY42', "opacity": 'transparent', "lightfastness": 'Excellent', "L": 53.81, "a": 33.21, "b": 54.57},
    {"name": 'Ivory Black', "item_number": '331', "series": 1, "pigment_code": 'PBk9', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 12.23, "a": 2.14, "b": 0.01},
    {"name": 'Lamp Black', "item_number": '337', "series": 1, "pigment_code": 'PBk6', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 12.23, "a": 2.14, "b": 0.01},
    {"name": 'Flake White Hue', "item_number": '242', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
    {"name": 'Soft Mixing White', "item_number": '415', "series": 1, "pigment_code": 'PW4, PW6', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
    {"name": 'Titanium White', "item_number": '644', "series": 1, "pigment_code": 'PW4, PW6', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
    {"name": 'Zinc White', "item_number": '748', "series": 1, "pigment_code": 'PW4', "opacity": 'opaque', "lightfastness": 'Excellent', "L": 100.0, "a": -0.0, "b": 0.0},
]
