# rev 1.0
"""
daniel_smith_data.py

Real pigment data for Daniel Smith Extra Fine Watercolors, sourced from
Daniel Smith's own published CIE L*a*b* coordinate table:
https://danielsmith.com/daniel-smith-watercolors-cie-lab-coordinates/

Matched by color name against the 24-color dot card (card 520650113)
that Enrico owns. Pigment codes, lightfastness, staining, and
granulation are read directly off that physical card at 600dpi, cross
-checked against Daniel Smith's own published legend
(https://danielsmith.com/docs/how-do-we-read-the-symbols-on-the-watercolor-chart/):

    Lightfastness : Roman numeral (I = Excellent, II = Very Good),
                    "(NR)" meaning Daniel Smith's own excellent rating
                    but not independently ASTM-tested -- mapped here to
                    "Not ASTM rated" to reuse the same vocabulary
                    already used for Golden/Liquitex entries.
    Staining      : 1 = Non-Staining, 2 = Low, 3 = Medium, 4 = High
    Granulation   : Y = Granulating, N = Non-Granulating
    Transparency  : the card's icon only shows three fill states
                    (open / half / solid), not Daniel Smith's full
                    four-way Opaque / Semi-Opaque / Semi-Transparent /
                    Transparent scale. The half-fill icon is mapped to
                    "Semi-Transparent" here as a stated default -- if
                    the Opaque/Semi-Opaque distinction ever matters,
                    it needs a per-color lookup on danielsmith.com.

No tinting-strength number is published by Daniel Smith for
watercolors (unlike Golden's own acrylic chart), so tint_strength is
left as None throughout rather than estimated.

Same shape as golden_fluid_data.py / liquitex_basics_data.py (dict
entries, not the older tuple shape golden_data.py itself still uses)
so this plugs straight into _golden_entry_to_row() unchanged -- that
function reads entry.get() for everything except name/L/a/b, so a
field this source doesn't have is simply left out of the dict rather
than set to a fake value. staining and granulation are two keys
_golden_entry_to_row() didn't previously know about; both are mapped
into the new colors.staining/colors.granulation columns (EXTRA_COLUMNS,
app.py) alongside every other field.

None of these 24 colors are discontinued, so unlike golden_data.py /
golden_fluid_data.py there's no "(discontinued)" name suffix to carry
here -- there's no separate discontinued column anywhere in the schema
to hold one instead; if a Daniel Smith color is ever discontinued, name
it the same "Color Name (discontinued)" way those two files already do.

find_daniel_smith_match() is deliberately not provided here: none of
the five brand lines added since golden_data.py itself (Golden Fluid/
OPEN/SoFlat/High Flow, all five Liquitex lines, Winton Oil) added a
find_*_match() of their own either -- guess_color() (color_guess.py)
has only ever matched hand-typed names against golden_data.py's own
GOLDEN_HEAVY_BODY. Add one the same way find_golden_match() works, and
wire it into guess_color(), only if hand-typed Daniel Smith matching is
actually needed later.
"""

DANIEL_SMITH_WATERCOLORS = [
    {
        "name": "Buff Titanium", "pigment_code": "PW6:1", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Non-Staining", "granulation": "Granulating",
        "L": 88, "a": 0.67, "b": 25.54,
    },
    {
        "name": "Hansa Yellow Light", "pigment_code": "PY3", "opacity": "semi-transparent",
        "lightfastness": "Very Good", "tint_strength": None,
        "staining": "Low", "granulation": "Non-Granulating",
        "L": 92, "a": -11.78, "b": 88.13,
    },
    {
        "name": "Quinacridone Gold", "pigment_code": "PO48, PY150", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Low", "granulation": "Granulating",
        "L": 73, "a": 21.9, "b": 67.76,
    },
    {
        "name": "Hansa Yellow Deep", "pigment_code": "PY65", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Low", "granulation": "Non-Granulating",
        "L": 81, "a": 23.71, "b": 79.48,
    },
    {
        "name": "Pyrrol Scarlet", "pigment_code": "PR255", "opacity": "semi-transparent",
        "lightfastness": "Not ASTM rated", "tint_strength": None,
        "staining": "Medium", "granulation": "Non-Granulating",
        "L": 52, "a": 61.49, "b": 45.06,
    },
    {
        "name": "Permanent Alizarin Crimson", "pigment_code": "PR177, PV19, PR149", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Medium", "granulation": "Non-Granulating",
        "L": 44, "a": 53.92, "b": 25.55,
    },
    {
        "name": "Quinacridone Rose", "pigment_code": "PV19", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Medium", "granulation": "Non-Granulating",
        "L": 61, "a": 51.22, "b": -2.88,
    },
    {
        "name": "Ultramarine Blue", "pigment_code": "PB29", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Medium", "granulation": "Granulating",
        "L": 51, "a": 6.71, "b": -56.28,
    },
    {
        "name": "Cerulean Blue, Chromium", "pigment_code": "PB36", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Low", "granulation": "Granulating",
        "L": 58, "a": -24.17, "b": -29.0,
    },
    {
        "name": "Phthalo Blue (Green Shade)", "pigment_code": "PB15:3", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "High", "granulation": "Non-Granulating",
        "L": 50, "a": -22.47, "b": -38.36,
    },
    {
        "name": "Cobalt Turquoise", "pigment_code": "PB36", "opacity": "semi-transparent",
        "lightfastness": "Not ASTM rated", "tint_strength": None,
        "staining": "Non-Staining", "granulation": "Granulating",
        "L": 71, "a": -22.22, "b": -2.99,
    },
    {
        "name": "Phthalo Green (Blue Shade)", "pigment_code": "PG7", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "High", "granulation": "Non-Granulating",
        "L": 46, "a": -55.18, "b": 9.37,
    },
    {
        "name": "Sap Green", "pigment_code": "PO48, PG7, PY150", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Medium", "granulation": "Granulating",
        "L": 57, "a": -14.3, "b": 43.67,
    },
    {
        "name": "Perylene Green", "pigment_code": "PBk31", "opacity": "semi-transparent",
        "lightfastness": "Not ASTM rated", "tint_strength": None,
        "staining": "Medium", "granulation": "Non-Granulating",
        "L": 35, "a": -5.61, "b": 3.4,
    },
    {
        "name": "Undersea Green", "pigment_code": "PB29, PO48, PY150", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Medium", "granulation": "Granulating",
        "L": 49, "a": -8.24, "b": 19.48,
    },
    {
        "name": "Raw Sienna Light", "pigment_code": "PY42", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Non-Staining", "granulation": "Non-Granulating",
        "L": 81, "a": 15.18, "b": 56.63,
    },
    {
        "name": "Yellow Ochre", "pigment_code": "PY43", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Non-Staining", "granulation": "Granulating",
        "L": 76, "a": 19.07, "b": 55.3,
    },
    {
        "name": "Goethite (Brown Ochre)", "pigment_code": "PY43", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Low", "granulation": "Granulating",
        "L": 63, "a": 18.55, "b": 40.12,
    },
    {
        "name": "Indian Red", "pigment_code": "PR101", "opacity": "opaque",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Medium", "granulation": "Granulating",
        "L": 45, "a": 25.1, "b": 15.94,
    },
    {
        "name": "Quinacridone Burnt Orange", "pigment_code": "PO48", "opacity": "transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Low", "granulation": "Granulating",
        "L": 58, "a": 35.59, "b": 44.31,
    },
    {
        "name": "Burnt Sienna", "pigment_code": "PBr7", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Non-Staining", "granulation": "Granulating",
        "L": 56, "a": 29.41, "b": 33.41,
    },
    {
        "name": "Burnt Umber", "pigment_code": "PBr7", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Low", "granulation": "Granulating",
        "L": 49, "a": 14.73, "b": 24.06,
    },
    {
        "name": "Raw Umber", "pigment_code": "PBr7", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Low", "granulation": "Granulating",
        "L": 51, "a": 7.2, "b": 20.97,
    },
    {
        "name": "Jane's Grey", "pigment_code": "PB29, PBr7", "opacity": "semi-transparent",
        "lightfastness": "Excellent", "tint_strength": None,
        "staining": "Low", "granulation": "Granulating",
        "L": 50, "a": -1.94, "b": -3.0,
    },
]
