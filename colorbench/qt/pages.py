# rev 2.7
"""
colorbench/qt/pages.py

The list of pages, in sidebar order, and the widget each one shows. In step 3
every page is a placeholder; step 4 replaces them one at a time with the real
native page. Nothing else (sidebar, window, tests) needs to change when a page
becomes real: set its `factory`.
"""

from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from colorbench.qt.state import AppContext


@dataclass(frozen=True)
class PageSpec:
    key: str
    title: str
    blurb: str
    admin_only: bool = False
    factory: Optional[Callable[["AppContext"], QWidget]] = None


def _library(context):
    from colorbench.qt.library_page import LibraryPage
    return LibraryPage(context)


def _palette(context):
    from colorbench.qt.palette_page import PalettePage
    return PalettePage(context)


def _search(context):
    from colorbench.qt.search_page import SearchPage
    return SearchPage(context)


def _settings(context):
    from colorbench.qt.settings_page import SettingsPage
    return SettingsPage(context)


def _mixer(context):
    from colorbench.qt.mixer_page import MixerPage
    return MixerPage(context)


def _prediction(context):
    from colorbench.qt.prediction_page import PredictionPage
    return PredictionPage(context)


def _munsell(context):
    from colorbench.qt.munsell_page import MunsellPage
    return MunsellPage(context)


def _web_colors(context):
    from colorbench.qt.reference_page import WebColorsPage
    return WebColorsPage(context)


def _ridgway(context):
    from colorbench.qt.reference_page import RidgwayPage
    return RidgwayPage(context)


def _shades(context):
    from colorbench.qt.shades_page import ShadesPage
    return ShadesPage(context)


def _compare(context):
    from colorbench.qt.compare_page import ComparePage
    return ComparePage(context)


def _projects(context):
    from colorbench.qt.projects_page import ProjectsPage
    return ProjectsPage(context)


def _color_wheel(context):
    from colorbench.qt.color_wheel_page import ColorWheelPage
    return ColorWheelPage(context)


def _harmony(context):
    from colorbench.qt.harmony_page import HarmonyPage
    return HarmonyPage(context)


def _inspect(context):
    from colorbench.qt.inspect_page import InspectPage
    return InspectPage(context)


def _about(context):
    from colorbench.qt.about_pages import AboutPage
    return AboutPage(context)


def _tutorial(context):
    from colorbench.qt.about_pages import TutorialPage
    return TutorialPage(context)


def _admin(context):
    from colorbench.qt.admin_page import AdminPage
    return AdminPage(context)


def _card(context):
    from colorbench.qt.card_page import CardPage
    return CardPage(context)


# Pages reached from a color, not from the sidebar.
HIDDEN_PAGES = {
    "card": PageSpec("card", "Color Card", "One mix, its decision, its PDF.", factory=_card),
    "tutorial": PageSpec("tutorial", "Tutorial", "A quick tour, section by section.", factory=_tutorial),
}

PAGES = [
    PageSpec("search", "Search", "Find a color by name, number, pigment or hex.", factory=_search),
    PageSpec("new_color", "New Color", "Add a color to the library."),
    PageSpec("library", "Library", "Browse, filter and edit every color.", factory=_library),
    PageSpec("palette", "Palette", "Your basic set of colors.", factory=_palette),
    PageSpec("project", "Project", "Group colors, extract a palette from an image.", factory=_projects),
    PageSpec("mixer", "Mixer", "Mix up to five colors at chosen percentages.", factory=_mixer),
    PageSpec("prediction", "Prediction", "Find a recipe that matches a target color.", factory=_prediction),
    PageSpec("munsell", "Munsell", "Pick a Munsell chip and find its mix.", factory=_munsell),
    PageSpec("web_colors", "Web Colors", "Pick a named web color and find its mix.", factory=_web_colors),
    PageSpec("ridgway", "Ridgway", "Pick a color from Ridgway's 1912 plates and find its mix.", factory=_ridgway),
    PageSpec("shades", "Shades", "Step between two colors.", factory=_shades),
    PageSpec("compare", "Compare", "Two colors side by side, with delta E.", factory=_compare),
    PageSpec("harmony", "Harmony", "Complementary, analogous and triadic schemes.", factory=_harmony),
    PageSpec("inspect", "Inspect", "Measure a color from a photograph.", factory=_inspect),
    PageSpec("color_wheel", "Color Wheel", "The library arranged by hue.", factory=_color_wheel),
    PageSpec("settings", "Settings", "Preferences, brands, mediums and families.", factory=_settings),
    PageSpec("about", "About", "Version, licences and credits.", factory=_about),
    PageSpec("admin", "Admin", "Maintenance: renumber, backups, integrity.", admin_only=True, factory=_admin),
]


class PlaceholderPage(QWidget):
    def __init__(self, spec):
        super().__init__()
        self.spec = spec
        layout = QVBoxLayout(self)
        layout.addStretch(1)
        title = QLabel(spec.title)
        title.setObjectName("pageTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = title.font()
        font.setPointSize(font.pointSize() + 10)
        font.setBold(True)
        title.setFont(font)
        blurb = QLabel(spec.blurb)
        blurb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        note = QLabel("This page is not converted to Qt yet.")
        note.setObjectName("placeholderNote")
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        note.setEnabled(False)
        for w in (title, blurb, note):
            layout.addWidget(w)
        layout.addStretch(2)

    def refresh(self):
        pass


def build_page(spec, context):
    return spec.factory(context) if spec.factory else PlaceholderPage(spec)


def visible_pages(admin_enabled):
    return [p for p in PAGES if admin_enabled or not p.admin_only]
