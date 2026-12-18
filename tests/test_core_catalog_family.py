# rev 1.0
"""The family of manufacturer paints: name first, then pigments, then the color on screen."""
import unittest

from color_guess import hex_to_family
from colorbench.core import catalog
from colorbench.core.catalog_family import catalog_family, family_from_pigments, recalculated_family
from golden_data import GOLDEN_HEAVY_BODY

DARK = "#3D453D"      # the screen color of Golden's Sap Green Hue: nearly neutral


class NameTests(unittest.TestCase):
    def test_the_name_decides(self):
        cases = {"Sap Green Hue": "greens", "Prussian Blue Hue": "blues", "Mars Black": "blacks", "N5 Neutral Gray": "greys",
                 "Payne\u2019s Gray": "greys", "Blue Gray": "greys", "Burnt Umber": "browns", "Burnt Sienna": "browns",
                 "Yellow Ochre": "yellows", "Goethite (Brown Ochre)": "browns", "Titanium White": "whites",
                 "Unbleached Titanium": "whites", "Alizarin Crimson Hue": "violets", "Quinacridone Magenta": "violets",
                 "Cobalt Teal": "blues", "Turquoise (Phthalo)": "blues", "Cobalt Green": "greens",
                 "Ultramarine Violet": "violets", "Phthalo Blue (Green Shade)": "blues",
                 "Phthalocyanine Green Blue Shade": "greens", "Quinacridone Red-Orange": "oranges", "Light Pink": "reds"}
        self.assertEqual({name: catalog_family(name, None, DARK) for name in cases}, cases)

    def test_pigments_decide_when_the_name_does_not(self):
        self.assertEqual(catalog_family("Oxide of Chromium", "PG17", DARK), "greens")
        self.assertEqual(catalog_family("Titan Mars Pale", "PW6:1, PBr6", "#F9DBBB"), "browns")
        self.assertIsNone(family_from_pigments("PO48, PY150"))
        self.assertIsNone(family_from_pigments(None))

    def test_the_screen_color_is_the_last_resort(self):
        self.assertEqual(catalog_family("Mystery", "", DARK), hex_to_family(DARK))

    def test_the_import_uses_the_rule(self):
        rows = {e["name"]: catalog.golden_entry_to_row(e)["family"] for e in GOLDEN_HEAVY_BODY}
        wanted = {"Carbon Black": "blacks", "Jenkins Green": "greens", "Burnt Umber": "browns", "Payne's Gray": "greys"}
        self.assertEqual({k: rows[k] for k in wanted}, wanted)


class RecalculationTests(unittest.TestCase):
    def row(self, **values):
        return {"name": "Sap Green Hue", "hex_value": DARK, "family": hex_to_family(DARK), **values}

    def test_an_imported_guess_is_corrected(self):
        self.assertEqual(recalculated_family(self.row()), "greens")

    def test_a_family_chosen_by_hand_is_kept(self):
        self.assertEqual(recalculated_family(self.row(family="blues")), "blues")

    def test_your_own_colors_keep_their_family(self):
        for flag in ("is_custom_mix", "is_extracted"):
            self.assertEqual(recalculated_family(self.row(**{flag: 1})), hex_to_family(DARK))

    def test_a_measured_color_is_not_mistaken_for_a_hand_choice(self):
        row = self.row(hex_value="#20A040", electronic_hex=DARK)
        self.assertEqual(recalculated_family(row), "greens")


if __name__ == "__main__":
    unittest.main()
