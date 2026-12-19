# rev 1.23
"""colorbench/core/version.py -- the application release shown on cards, PDFs and the About page, and the
developer switch for the Admin page.

Raise APP_VERSION whenever the application changes (once per batch of changes).

  5.22 The batch weight of each project color can be changed
  5.21 Prepare Batch on a project; every project color card has the same lines
  5.20 The Search title no longer shows over the title of another page
  5.19 A deleted color's number that a saved recipe still mentions is not given to a new color
  5.18 "Only my Palette" searches the whole library while the Palette has nothing for that brand and medium
  5.17 A new library starts with every included paint catalog, not only Golden Heavy Body
  5.16 Prepare batch on the Mixer, Prediction and the Color Card: the grams of each paint for a chosen weight
  5.15 The Tutorial's About and Settings pictures show this program, not the old one
  5.14 MIT License (was: GNU GPL wording) on About and in the Tutorial
  5.13 Tutorial wording for the active project; manual, README and pictures brought up to date
  5.12 Only the active project can be changed; Open / Close are now Make Active / Deactivate
  5.11 Munsell's approximate squares show the RGB values they are painted with
  5.10 Try in Mixer pins the target as Mix 1; pinned mixes show L*a*b*, and the Mixer says how the mix is off
  5.9  A color in use cannot be deleted, nor a brand that has projects. Prediction's Try in Mixer
  5.8  Web Colors and Ridgway pages. Munsell shows every chip, marking the ones the screen cannot show. The Palette
       limit is 500 for each brand. Only the Library changes the working brand. Prediction can remove a recipe color
  5.7  The Munsell page: browse Munsell chips and have Prediction find the closest mix
  5.6  Brands are kept apart: no mixing across them, a screen for each, Search and saved shades within the working
       brand. Ignore Custom Colors is remembered
  5.5  Manufacturer paints get their family from name and pigments, not from the screen color alone
  5.4  The Welcome screen's Manual button opens the user manual as a PDF
  5.3  Ignore Custom Colors also covers Prediction's Add color and swap picker, and kept colors
  5.2  Prediction keeps your keep / don't use choices after Done editing; the calibration correction follows
       Ignore Custom Colors and never learns from the placeholder grey
  5.1  Library Go to Top / Go to Bottom, panel borders, softer dark background, Projects and Prediction fixes
  5.0  The move from the Flask web application to Qt
  4.5  The last web version (tag flask-final)
"""

import os

APP_VERSION = "5.22"

# Dev-only Admin page gate. Ordinary launches keep Admin unavailable; developers opt in with COLORBENCH_DEBUG=1.
# Values other than the documented "1" stay off.
DEBUG_MODE = os.environ.get("COLORBENCH_DEBUG") == "1"
