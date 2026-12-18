# rev 1.3: Dropped the "your username (recorded as the brand on every mix
# the Mixer saves)" clause from the Settings-mixer-defaults slide caption --
# settings.username was never actually read for that purpose (mix_save()/
# inspect_accept() have stamped page_brand/active_brand onto saved colors
# since rev 3.61), and templates/settings.html rev 1.21 removed the field
# itself. Rest of the slide's wording otherwise unchanged.
#
# rev 1.0
# tutorial_data.py
#
# Slide data for the new Tutorial page (/tutorial, templates/tutorial.html).
# Plain list of dicts -- image is just a filename that will later live under
# static/tutorial/; the template/JS render a placeholder box if it's not
# there yet (none of these exist yet). Captions are real, sensible copy
# written from the current codebase (sidebar nav order in templates/base.html
# rev 1.3, Settings' six panels in templates/settings.html), not "TODO"
# placeholders -- Enrico can refine wording later, but the content already
# reflects what the app actually does. See goal_tutorial_carousel.md.

SLIDES = [
    {
        "image": "welcome.png",
        "caption": "Welcome to ColorBench — your personal color library and "
                    "mixing companion. This short tour walks through every "
                    "part of the app, section by section, so you know "
                    "exactly what's here and how to use it.",
    },
    {
        "image": "about.png",
        "caption": "ColorBench is a personal tool, built by Enrico "
                    "Malatesta for his own painting practice under the "
                    "StudioArte name — not a commercial product, and not "
                    "built to be one. There's no login, no account, no "
                    "cloud: everything you save — your library, your "
                    "mixes — lives right here on your computer. It's "
                    "meant to be installed like any desktop application, "
                    "and its own code is released under the MIT License: "
                    "free for anyone to use, study, or adapt, as long as "
                    "the copyright and license notice stay with it.",
    },
    {
        "image": "settings-overview.png",
        "caption": "Settings is where the app's standing defaults and "
                    "reference lists live — the numbers, names, and "
                    "profiles the rest of the app reads from. Six panels, "
                    "covered one at a time next.",
    },
    {
        "image": "settings-mixer-defaults.png",
        "caption": "Mixer, Basic set, Prediction & Shades defaults — the "
                    "five slot percentages the Mixer starts from, the most "
                    "colors Basic set allows per medium, and which color "
                    "pool (your basic set, or the whole library) Mixer, "
                    "Shades and Prediction search by default.",
    },
    {
        "image": "settings-family.png",
        "caption": "Family management — add new color families freely "
                    "beyond the original ten, and delete one once no color "
                    "in the library still carries it.",
    },
    {
        "image": "settings-brand.png",
        "caption": "Brand management — the brands offered in the Add-color "
                    "form's dropdown. A brand can only be deleted once "
                    "nothing in the library carries it anymore.",
    },
    {
        "image": "settings-medium.png",
        "caption": "Medium management — the mediums offered when adding a "
                    "color, and in the Mixer and Prediction selectors. "
                    "Acrylic can't be deleted while any color has no "
                    "medium set, since an untouched color is treated as "
                    "acrylic everywhere in the app.",
    },
    {
        "image": "settings-presets.png",
        "caption": "Container presets — save a physical container's "
                    "premixed recipe (up to five slot numbers and "
                    "percentages) so the Mixer can load it back with one "
                    "click, any time you come back to that container.",
    },
    {
        "image": "settings-screens.png",
        "caption": "Screens — monitor profiles for wide-gamut swatch "
                    "rendering. Mark one screen active and its color "
                    "profile (sRGB, Display P3, or Adobe RGB) is what "
                    "every swatch in the app renders against.",
    },
    {
        "image": "library-overview.png",
        "caption": "Library — every color you've saved, in one searchable, "
                    "filterable list. Add a new one with New Color, or "
                    "filter and sort by family, brand, or medium to find "
                    "what you need.",
    },
    {
        "image": "library-swatch.png",
        "caption": "Click any swatch in the Library to open it full-size "
                    "with all its details. Right-click a swatch for quick "
                    "actions — compare it, save it to a project, and more "
                    "— without leaving the page.",
    },
    {
        "image": "new-color.png",
        "caption": "New Color opens a blank entry form to add a color "
                    "straight to your library — name, family, brand, "
                    "medium, and hex value.",
    },
    {
        "image": "palette.png",
        "caption": "Palette is a smaller working set of colors picked from "
                    "your library — your go-to colors for a session, "
                    "capped at the maximum you set in Settings.",
    },
    {
        "image": "project.png",
        "caption": "Project holds your own named collections, per brand — "
                    "a place to gather the mixes and colors that belong to "
                    "one piece of work.",
    },
    {
        "image": "mixer.png",
        "caption": "Mixer lets you combine up to five library colors at "
                    "chosen percentages to predict a mixed result, then "
                    "save that mix back to your library or the active "
                    "project.",
    },
    {
        "image": "prediction.png",
        "caption": "Prediction runs the Mixer backwards: give it a target "
                    "color and it suggests a recipe of library colors and "
                    "percentages to get there.",
    },
    {
        "image": "shades.png",
        "caption": "Shades builds a gradient card of steps between any two "
                    "colors — handy for planning tints and shades between "
                    "two paints.",
    },
    {
        "image": "compare.png",
        "caption": "Compare places two chosen colors side by side and "
                    "shows how close they are, including their color "
                    "difference (ΔE).",
    },
    {
        "image": "harmony.png",
        "caption": "Harmony finds related colors by hue relationship — "
                    "complementary, analogous, and other classic "
                    "color-wheel pairings — starting from any color.",
    },
    {
        "image": "inspect.png",
        "caption": "Inspect lets you photograph a real-world color with "
                    "your camera and turn it into a color entry of your "
                    "own.",
    },
    {
        "image": "color-wheel.png",
        "caption": "Color Wheel shows every hue at a glance on a "
                    "hue/saturation disc, and lets you look up where any "
                    "hex value sits among them.",
    },
]
