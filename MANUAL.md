# ColorBench User Manual

Version 5.22 · for the Qt desktop application on Linux

This manual explains what ColorBench is for, how its ideas fit together, how to use every page, and how to look after
your data. If you only want to get started, read chapters 1 to 3, then jump to the worked examples in chapter 16.
To install the program, see [INSTALL.md](INSTALL.md).

## Contents

1. [Introduction](#1-introduction)
2. [Getting started](#2-getting-started)
3. [Key ideas](#3-key-ideas)
4. [Search](#4-search)
5. [Library](#5-library)
6. [Palette](#6-palette)
7. [Mixer](#7-mixer)
8. [Prediction](#8-prediction)
9. [Projects](#9-projects)
10. [Shades, Compare and Harmony](#10-shades-compare-and-harmony)
11. [Inspect and the Color Wheel](#11-inspect-and-the-color-wheel)
12. [Color Cards](#12-color-cards)
13. [Settings, backups and your data](#13-settings-backups-and-your-data)
14. [Adding more paint catalogs](#14-adding-more-paint-catalogs)
15. [The Admin page](#15-the-admin-page)
16. [Worked examples](#16-worked-examples)
17. [Troubleshooting and questions](#17-troubleshooting-and-questions)
18. [Reference](#18-reference)
19. [Glossary](#19-glossary)

---

## 1. Introduction

### 1.1 What ColorBench is

ColorBench is a workbench for painters who mix their own colors. It does four jobs:

1. **It remembers your paints.** The Library holds every color of the paint lines you use, with the technical data that
   manufacturers publish (pigment codes, opacity, lightfastness, and so on) and a color value you can correct with your
   own measurements.
2. **It predicts mixes.** Choose up to five paints and percentages and the Mixer shows the color they will make, using
   a model of how pigments actually combine, so blue and yellow make green rather than the grey that averaging RGB
   numbers would give.
3. **It finds recipes.** Give Prediction a color you want, and it searches your paints for the combination that gets
   closest.
4. **It keeps records.** Every mix you save keeps its recipe. A Color Card turns it into a printable page, and Projects
   keep the colors and gradients of one piece of work together.

Everything is stored on your computer in one folder. There is no account, no cloud and no network access.

### 1.2 Who can use it

* **Painters and artists in general**: keep track of the paints you own, try a mix before using paint, and find the
  recipe for a color you have in mind.
* **Art students and teachers**: learn color by doing. The mud check, the harmony schemes, the Munsell pages and the
  grayscale comparison show why a mix behaves as it does.
* **Illustrators**: carry a color from a screen sketch to real paint, starting from its hex code.
* **Photographers**: measure the average color of a photo and find a paint mix for it, for example for a hand-painted
  backdrop.
* **Muralists, sign painters and decorative painters**: keep the recipe of every color, so another batch can be mixed
  later in the same proportions.
* **Set, scenery and prop painters**: collect the colors of one production in a project, with its notes.
* **Miniature and model painters**: add your own paints to the Library and mix from them.
* **Designers** (graphic, interior, textile print): pull a palette out of an image and see which paints come close, for
  hand-painted samples and mood boards.
* **Restorers and retouchers**: get a starting recipe for matching an existing color, to be confirmed by eye.
* **Naturalists and nature journalers**: browse Robert Ridgway's 1912 color names, which he made for describing birds
  and other living things.
* **Anyone curious about color**: its names, its history and how paints combine.

Screens and photos only approximate paint, so confirm any important match with a real mix (1.3). The mixing engine is
licensed for non-commercial use only; see the [licence notes](README.md#licence) before using ColorBench for paid work.

### 1.3 What it is not

* It is a **simulation**. It predicts well, but real paint depends on the exact tube, the brand's pigment loading, how
  wet or dry it is, the surface and the light. Treat a predicted color as a very good starting point and confirm it with
  a real mix. The Inspect and Calibration tools exist so you can feed real measurements back in.
* It does not mix **different media** together (acrylic with oil, for example). That is refused with a message,
  because the result would not be physically meaningful.
* It is a single-user program. Two people should not share one library folder over a network.

### 1.4 How this manual is written

Names of buttons, pages and menu items are written exactly as they appear on screen, in **bold**. Colors are written as
hex codes such as `#A3512F`. A color's identity in the Library is its **number** in the form `brand-sequence`, for
example `1-9` (see section 3.3).

---

## 2. Getting started

### 2.1 Starting and the first-run question

Start ColorBench from your applications menu (or with `./run-colorbench.sh`). The first time, when no library exists,
it asks whether to **copy an existing library** (found in its own folder or in a neighbouring folder called `Code`) or
**start a new one**, which holds every included paint catalog. Copying never changes the original. Details are in [INSTALL.md](INSTALL.md#31-first-start).

Then the **Welcome screen** may appear (see 2.5). Close it and you are on the **Library** page.

### 2.2 The window

![The main window: sidebar on the left, the page on the right](docs/images/library.png)

* **Menu bar** (top): *File*, *View* and *Help*.
* **Sidebar** (left): one entry for each page. Click an entry to open that page.
* **The page** (centre and right): what you work in. Most pages have a main area and an *inspector* panel that shows the
  details of what you selected.
* **Status bar** (bottom): how many colors the library holds and which database file is open.

The pages, in sidebar order:

| Page | What it is for |
|---|---|
| **Search** | Find anything in the program by name, number, pigment or hex. |
| **New Color** | Add a color to the library (opens the New Color form). |
| **Library** | Browse, filter, edit and delete colors. Sets the *working context*. |
| **Palette** | The paints you actually own, per medium and brand. |
| **Project** | Group colors, shades and notes; extract palettes from images. |
| **Mixer** | Mix up to five paints at chosen percentages. |
| **Prediction** | Find the recipe that matches a target color. |
| **Munsell** | Pick a Munsell chip and find the mix that comes closest (8.3). |
| **Web Colors** | Pick a named web color and find its mix (8.4). |
| **Ridgway** | Pick a color from Ridgway's plates and find its mix (8.5). |
| **Shades** | A 20-step gradient card between two colors. |
| **Compare** | Two colors side by side with ΔE. |
| **Harmony** | Color schemes matched to real paints. |
| **Inspect** | Measure a color from a photograph. |
| **Color Wheel** | A hue/saturation disc, and where a hex sits on it. |
| **Settings** | Defaults, brand/family/medium lists, presets, screens. |
| **About** | Version, license, libraries used, source revisions. |
| **Admin** | Maintenance tools (only when debug mode is on; see chapter 15). |

A **Color Card** page and the **Tutorial** page also exist; you reach them from a color or from the *Help* menu rather
than from the sidebar.

### 2.3 Menus, themes and shortcuts

| Menu | Items |
|---|---|
| **File** | **Quit** (`Ctrl+Q`) |
| **View** | **Show sidebar** (`Ctrl+B`) to hide or show the sidebar; **Default**, **Light**, **Dark** theme |
| **Help** | **Tutorial**, **Welcome screen**, **About ColorBench** |

The theme is remembered, and so is the size and position of the window. Hiding the sidebar gives a page more room;
press `Ctrl+B` again to bring it back. ColorBench always starts on the Library, with the sidebar
showing.

### 2.4 Stopping

Close the window or use **File → Quit**. If the program is stuck, use **Stop ColorBench** from the menu entry's
right-click menu, or run `./run-colorbench.sh --stop`.

### 2.5 The Welcome screen and the tutorial

The **Welcome screen** shows over the Library when you start (unless you switch it off). It lists your recent activity
(newest first) with one filter button per kind of event, and has **Manual**, **Close**, and a **Don't show this
at launch** box. You can reopen it any time from **Help → Welcome screen** or from Settings.

**Manual** closes the Welcome screen and opens this manual as a PDF in your PDF viewer. The PDF is made from the
current text each time, and saved as `ColorBench Manual.pdf` in the library's `exports/` folder, so you can print it or
copy it elsewhere.

The **Tutorial** (Help → Tutorial) is a 21-slide tour of the program, one page at a time, with arrow buttons and a dot
for each slide. Only some slides have pictures yet; the captions are complete.

### 2.6 The About page

![About](docs/images/about.png)

**About** shows the application version, the copyright line, a summary of the build (how many source files carry a
revision, how many libraries it uses), the license statement, the versions of Python, PySide6 (Qt), Pillow, ReportLab,
Mixbox, NumPy, Colour Science, SciPy and SQLite in use, and a filterable list of every source file with its revision.
Quote the version and, if you report a problem, the revision of the file concerned.

---

## 3. Key ideas

Read this chapter once. The rest of the manual relies on it.

### 3.1 Medium and brand: the working context

Paint lines differ in physics, so ColorBench always works in **one medium** (Acrylic, Oil or Watercolor) and one
**brand** (a product line such as *Golden Heavy Body* or *Liquitex Soft Body*) at a time. You choose both at the top of
the **Library** page. That choice is remembered and shared: the Palette, Mixer, Prediction, Shades, Harmony and Projects
all say *"Working in: Acrylic · Golden Heavy Body"* and use it.

To change what the other pages work with, go to the Library and change **Medium** or **Brand**. The other filters on the
Library (Family and the search box) are only for browsing and are cleared by **Reset**; Medium and Brand are not.

**Each brand is its own workspace, and brands are never mixed.**

* The Library, Palette, Projects, saved shade sets and Search show only the working brand. To see another brand, choose
  it on the Library; choose yours again and your work is there.
* The Mixer, Prediction, Munsell, Web Colors, Ridgway, Shades, Harmony and Color Wheel keep a separate screen for each brand while ColorBench is
  running. Switching brand shows that brand's screen, and coming back shows yours as you left it. Nothing on these
  screens that you have not saved is kept after you quit.
* Only the **Brand** and **Medium** lists on the Library change what you are working with. No other page or action
  does it for you.
* The Mixer refuses a paint number that belongs to another brand.
* **Compare** is the one place that can put two brands side by side. It only compares; it does not mix.

### 3.2 Regular, Custom and Extracted colors

Every color in the Library is one of three kinds:

| Kind | Meaning | Badge in the table |
|---|---|---|
| **Regular** | A manufacturer's color from the catalog. | none |
| **Custom** | A color *you* made: a saved mix, an accepted prediction, a photo measurement, a color you typed in. | **M** |
| **Extracted** | A color created by extracting a palette from an image. | **E** |

A **✓** badge means the color is **calibration verified** (you recorded a reading for it; see 5.5). The badges are in the
**VFY** column of the Library table.

### 3.3 Color numbers

Each color has a permanent identifier of the form **`brand-sequence`**, for example `1-9` or `10-52`. The first part is
the brand's position in your brand list and the second is the color's sequence within it. It appears in the Library,
the pickers, recipes and cards. **Renumber Library** (Admin) can change them; nothing else does.

### 3.4 The color pool: Palette or whole library

The Mixer's color picker, Shades' picker and Prediction's search can look only in your **Palette** or in the **whole
library** for the working medium and brand. You choose in **Settings → Color pool**. The pages say which is active, for
example *"Searching: Palette only"*.

The Palette is the preferred source, not a requirement. While it holds nothing for the working brand and medium,
*Only my Palette* searches the **whole library** instead, and the header says *"Whole library (your Palette is empty)"*.
So you can try every page before you own a single paint. As soon as the Palette has a paint, the search keeps to it.
With only one or two paints there, expect poor matches. If a search finds nothing, check the header first.

### 3.5 Ignore Custom Colors

Many pages have an **Ignore Custom Colors** checkbox. When it is on, Custom and Extracted colors are left out of
pickers and searches, so you only see (and mix with) manufacturer paints. It is **one shared switch** for all those pages
and ColorBench remembers it: it starts as you last left it (**on** until you first turn it off).

The same switch decides what your **calibration correction** learns from. ColorBench compares what you measured with the
value each color was expected to have, and uses the difference to correct similar paints you have not measured (7.6).

| Ignore Custom Colors | The correction learns from |
|---|---|
| **On** | measured manufacturer paints only |
| **Off** | measured manufacturer paints and your Custom and Extracted colors |

Two things follow:

* The correction needs **at least five usable readings**. With the switch on, readings of your own colors do not count, so
  you may have none until you have measured enough manufacturer paints.
* A new color whose name suggests no color starts as a **neutral grey (`#808080`) placeholder**. A reading against that
  placeholder is never used for the correction. A name ColorBench half-recognizes gets a guessed color instead, which does
  count when the switch is off, so set the color's hex before you measure it.

### 3.6 Recipes

When you save a mix, ColorBench stores its **recipe**: the list of paints and percentages. The recipe is a frozen
record of what you mixed, and a paint that a recipe uses cannot be deleted (5.6). A color with a recipe has a Color
Card.

### 3.7 Measured, catalog and "electronic" values

Each color has the value the manufacturer's data gives (the **catalog** or **electronic** value) and may also have a
**measured** value from your own reading. Once you record and save a measurement, the measured value becomes the
color's value, and the original catalog value is kept as a snapshot so you can undo it. Colors you measure are marked
**✓**. See 5.5.

### 3.8 ΔE (delta E)

**ΔE 2000** is the standard measure of how different two colors look. ColorBench uses it on Compare and for every
"how close is this match" statement. Smaller is closer. In ColorBench's own wording (Prediction and Color Cards):

| ΔE 2000 | Label |
|---|---|
| up to 2 | **Close match** |
| above 2, up to 5 | **Fair match** |
| above 5 | **Rough match** |

It is computed under D65 daylight with the 10° observer.

### 3.9 Color spaces you will see

* **Hex / RGB**: the screen color (sRGB).
* **Lab (D65)**: a perceptual space: *L\** is lightness (0 black to 100 white), *a\** runs green to red, *b\** blue to
  yellow. Gradients and differences are computed here.
* **Munsell**: a hue/value/chroma notation, for example `9.1 GY 9.5/0.1`.
* **Chroma**: how colorful a color is. Low chroma is grey or "muddy".

---

## 4. Search

![Search results](docs/images/search.png)

The **Search** page searches everything in the working brand at once.

1. Type in the box. Search matches **part of** a color's name, brand, family, pigment code or medium, ignoring capitals. (The Library's own
   search box also matches the number, hex and Munsell.)
2. Press `Enter` or **Search**. The result count appears below the box.
3. Narrow it with the list on the right: **All**, **Library**, **Custom**, **Extracted**, **Recipes**, **Shades** or
   **Projects**.
4. Open a result with a double-click or `Enter`. A color opens in the Library; a project opens in Projects; a saved shade
   set opens in Shades.

**Hex search.** Start the term with **`#`** to search hex values only, for example `#A3` finds the hex values that
*begin* with `A3`. Without the `#`, a term never matches inside a hex. Recipes, Shades and Projects return nothing for a hex term.

Search covers the **working brand** only, shown above the box. To search another brand, choose it on the Library.
`%` and `_` typed in the box are treated as plain characters. An empty box shows nothing.

---

## 5. Library

![The Library](docs/images/library.png)

The Library is the heart of the program: every color, and the place where the working context is set.

### 5.1 The top bar

| Control | What it does |
|---|---|
| **Medium** | Acrylic, Oil or Watercolor (the list shows the media that are actually in the library). **Working context.** |
| **Brand** | The paint line. **Working context.** |
| **Family** | Filter to blacks, blues, browns, greens, greys, oranges, reds, violets, whites or yellows (or any family you add). |
| Search box | Filters the table as you type: name, number, pigment or hex. |
| **Reset** | Clears the search box and Family. Medium and Brand stay. |
| **New Color…** | Opens the New Color form (5.3). |
| **Ignore Custom Colors** | The shared switch of 3.5. |

Under the table, *"Showing 128 of 864 colors"* tells you how many match the current filters out of the whole library.

### 5.2 The table and the inspector

Columns: a **Color** swatch, the **#** number, **Name / Pigment**, **Family**, **Hex**, **Munsell** and **VFY**
(the **✓ / M / E** badges). Click the heading of **#**, **Name / Pigment**, **Family**, **Hex** or **Munsell** to sort by it; click again to reverse.
Hover a badge for its meaning.

**Go to Top** and **Go to Bottom**, under the table, select the first or last color shown and scroll to it.

Select a row to fill the **Color Inspector** on the right:

* **Color values**: Hex, RGB, Lab (D65) and Munsell.
* **Paint properties**: pigment, family, opacity, lightfastness, tint strength, gloss, viscosity, series and item number.
* **Record**: brand, medium, when it was created, when it was last verified, and its **Source**: *Manufacturer*, *Custom mix* or *Image extraction*.

Buttons under the inspector:

| Button | Action |
|---|---|
| **Copy hex** | Puts the hex on the clipboard. |
| **Edit Color…** | Opens the edit form (5.4). |
| **Delete…** | Deletes the color after confirmation (5.6). |
| **View Color Card** | Opens its Color Card. Greyed out until the color has a recipe. |
| **Open swatch view** | A large swatch (5.7). |
| **Save to Project** | Adds the color to the active project (9.3). |
| **Image Position** | Shows where the color sits among the others of its family (5.7). |
| **Compare · 1** / **Compare · 2** | Sends the color to the Compare page as Color 1 or 2. |
| **Reset Compare** | Empties both Compare slots. |

Right-click a row for a menu with most of the same actions (*Edit Color…*, *Open swatch view*, *Show Image Position*,
*Save to Project*, *Compare as Color 1 / 2*, *Reset compare*, *Copy hex*, *Delete…*). **View Color Card** is only a button.

Changing **Brand** deactivates the active project if it belongs to a different brand.

### 5.3 New Color

**New Color…** (or **New Color** in the sidebar) opens a form. Type the **name first**: an outline pulses around the
Name box until you do, and **Upload photo…** and **Load colorimeter values…** stay greyed out. The form's button is
**Add color** (it too waits for a name); when editing it reads **Save changes** and is enabled once something has
changed. Nothing is written until you press it, with one exception (the first calibration action, see 5.5). **Cancel**
otherwise leaves no trace. A new color is added to the **current Brand and Medium**, which are fixed while the form is
open.

The form has four sections:

* **Identity**: Name (required), Pigment code, Family, and so on. As you type a name, ColorBench *suggests* a hex, a
  family and, for known Golden names, the paint data. Suggestions never overwrite anything you have typed yourself.
* **Color values**: **Hex**, an **L\*a\*b\* (colorimeter)** reading (type a reading and the hex is computed), **Munsell**
  and **Undertone**. A preview swatch at the top follows what you enter.
* **Calibration**: record a measurement (5.5).
* **Paint information**: Opacity, Lightfastness, Tint strength, Gloss, Viscosity, Series, Item number.

A new color is a Custom color. If the brand's Palette has room, it is added to the Palette too. The action is entered
in the activity log.

### 5.4 Editing a color

**Edit Color…** opens the same form on an existing color. Notes:

* If you move a color to another brand or medium, a message says so. The Library stays on your brand.
* Changing the hex **clears the stored catalog Lab values** so they can never disagree with the hex.
* Series must be a whole number; tint strength and gloss must be numbers. A field that is not valid is reported next to
  it and nothing is saved.
* Colors from a manufacturer catalog can be edited too; ColorBench does not stop you correcting a value.

#### How a color gets its family

A family is where a painter would look for a color. It is a label for filtering and grouping: it never changes the
color's values, its swatch or how it mixes.

**Manufacturer paints** (the catalogs) get their family when they are loaded, in this order:

1. **The name.** The word that names a family decides, and the last such word wins: *Sap Green* is in greens, *Mars
   Black* in blacks, *Blue Gray* and *Payne's Gray* in greys, *Burnt Umber* and *Burnt Sienna* in browns, *Yellow Ochre* in
   yellows. *Teal* and *turquoise* are in blues, *crimson* and *magenta* in violets. A shade such as *(Green Shade)* does
   not count.
2. **The pigments**, when the name has no such word (*Oxide of Chromium*, PG17, is in greens).
3. **The color on screen**, when neither settles it.

**Your own colors** (mixes, extracted colors, colors you add) start with a family guessed from the color, which you can
change before saving. A very dark or muted one may be guessed as grey.

If a family is wrong, choose the right one in **Family** and press **Save changes**. **Recalculate Color Metadata** (Admin)
applies the rule above to manufacturer paints, keeps families you chose by hand, and never changes the family of your own
colors.

### 5.5 Calibration: recording a measurement

The **Calibration** section of the form lets you record what a color *actually* looks like to you, rather than trusting
the catalog. Three ways:

| Button | What it does |
|---|---|
| **Upload photo…** | Take the average color of a calibration photo of the paint (kept in `calibration/`). |
| **Load colorimeter values…** | Read a **Color Muse** CSV export. If the file holds two readings (a standard and a sample), choose **Standard** or **Sample**. |
| **Delete calibration** | Clear a reading (see below). |

Typing an L\*a\*b\* reading by hand in **Color values** also works, and the **From hex** button next to **Munsell** fills in
the Munsell notation for whatever hex is showing.

A photo or colorimeter reading is **recorded at once**: it is written to the library immediately, marks the color **✓**,
and freezes the old catalog value as the **Electronic** snapshot (taken the first time only). It also fills Hex, Lab and
Munsell in the form; **Save changes** then keeps those fields as the color's own values. Pressing **Cancel** does not
undo a reading that was already recorded. In **New Color**, the first calibration action creates the color
provisionally, and **Cancel** removes it again.

**Delete calibration** (after a confirmation) also acts at once: it clears the reading, the photo and the snapshot and
restores the color's Hex and Munsell from the Electronic snapshot.

Why it matters: measured colors also improve the **unmeasured** ones. Once you have at least **five** accepted
measurements, ColorBench estimates how your camera, paper and
screen differ from the catalog and corrects colors *close* to the ones you measured (those far from any measurement are
left alone). A single bad reading is recognised as an outlier and ignored rather than allowed to shift every color.

When you add a *new* color through a reading, ColorBench also asks *"What did you mix to make this sample?"* so a real
physical mix can be recorded with it as a card that shows the **measured** color.

### 5.6 Deleting

**A color that is in use cannot be deleted.** It is in use when it is:

* an ingredient in the recipe of another color,
* in a project (also as an ingredient of an extracted color not yet added to the library),
* the start or end of a saved shade set,
* in a Mixer preset.

**Delete…** then lists where it is. Take it out of those first. For any other color, **Delete…** asks for confirmation and
removes the color with its own recipe and card record; a Compare slot that holds it is cleared. Admin's delete
operations follow the same rule, and delete nothing if any selected color is in use. Brands, families and media cannot be
deleted while a color uses them, nor a brand while it has projects. A brand whose last color is deleted stays your
working brand until you choose another. Deleting is entered in the activity log. **There is no undo**, so create a backup
first if the color matters (13.3).

### 5.7 Swatch view and Image Position

**Open swatch view** shows a large swatch with its details. Buttons: **Copy Hex**, a toggle between the **Measured** and
**Electronic** value (for colors with a reading), and **Save Image**, which writes a PNG into the library's `swatches`
folder.

**Image Position** lists every color of the same family, brand and medium from **lightest to darkest** with its L\*
value, and highlights the one you chose. Use it to see how a color ranks in tone among its neighbours.

### 5.8 Wide-gamut swatches

If you have a wide-gamut monitor, add it in **Settings → Screens** and mark it **active**. Swatches in the Library,
Palette, Munsell, Harmony, Projects and Compare are then rendered with that screen's profile (Display P3 or Adobe RGB) instead of
plain sRGB. The Mixer, Prediction, Shades, Inspect and Color Card pages still draw in sRGB. If no screen is active, or
the active one is sRGB, everything renders as plain hex.

---

## 6. Palette

The Palette is the short list of paints you actually own, for the current medium and brand. Mixing, Prediction and Shades
can be limited to it (3.4), which keeps recipes to paints you can really reach for.

The page shows three columns:

| Column | Contents |
|---|---|
| **Regular** | Manufacturer colors you chose. |
| **Custom** | ColorBench mixes, added automatically when saved and there is room. |
| **Extracted** | Colors added automatically from image extraction. |

At the top: **Palette**, *"n / 500 colors"*, and the **Ignore Custom Colors** switch. The **Palette inspector** shows how many colors
are visible and the maximum, and the **Palette capacity** box shows how many places are left. The maximum is set in
**Settings → Maximum Palette colors** and is read-only here. It is one number (500 unless you change it) that applies to
each brand and medium on its own: filling one brand's Palette leaves the others as they are. **+ Add New** is disabled when the Palette is full.

* **+ Add New** opens a searchable picker, grouped by family, to add a manufacturer color.
* Select a color to use the same inspector and actions as the Library (except **Delete…**), plus **Remove from Palette**
  and **Show in Library**.
* **Remove from Palette** only un-marks the color; it stays in the Library.

---

## 7. Mixer

![The Mixer](docs/images/mixer.png)

The Mixer predicts the color of a mix of up to five paints. The header shows the working context and the pool
(*"Searching: Whole library"* or *"Palette only"*), and the **Active project** at the right.

### 7.1 Building a recipe

Each of the five rows (01 to 05) has:

* a **percentage** box,
* a **family** filter and a **Color #** box where you type a number such as `1-9`,
* **▲ / ▼** to step through the colors of that family,
* **Pick…** to choose from a searchable list,
* a swatch with the number, name and hex (or *empty*).

**Load preset** fills all five rows from a saved container (see 13.5).

Percentages are **relative**. ColorBench scales them so that the filled rows make 100%: 30/20/10 mixes the same as
50/33/17, and the *Current Recipe* panel shows each paint's share of the whole mix. Empty rows are ignored. Setting a row's
percentage to zero **empties the row** (its color number is cleared).

A mix uses **one medium**. Choosing a paint of another medium than the working one is refused: *"#1-9 Name is Oil, not
Acrylic -- can't mix different media together"*.

### 7.2 The mud check

As soon as the recipe changes, the **Mud Check** looks at the *chroma* of the predicted result:

| Chroma of the result | Message |
|---|---|
| below 12 | strong: *"This mix is deep into mud -- chroma has nearly collapsed."* |
| below 25 | caution: *"Low chroma here -- is this the neutral you're after?"* |
| 25 or more | nothing |

If two of the paints sit nearly opposite on the color wheel, the message names them as the likely cause, for example
*"Ultramarine Blue and Yellow Oxide sit nearly opposite on the wheel -- that's likely what's pulling it toward grey."*
The check is advice only. Sometimes a neutral is exactly what you want.

### 7.3 Mix and save

1. Press **Mix**. The **Result** box shows the predicted swatch, an automatic **name**, the **hex**, the **family**
   (guessed from the color; change it if you like), and the brand and medium. The **Mix Inspector** on the right shows
   RGB, Lab and L\*.
2. The name follows a standard scheme (lightness word, hue family and, where useful, a neighbour such as *"– Violet
   Shade"*). Edit it freely. A name that already exists in the brand gets a number added when saved (*"Grey 2"*).
3. **Add to library** saves it as a **Custom** color **with its recipe**, in the current brand and medium. If the
   medium's Palette has room it is added there as well. When a project is active, tick the box (labelled *"Also save to …"*)
   to put it in the project too (*"Also save to <project name>"*; ignored if the project belongs to a different brand).
4. After saving you can **Show in Library** or **View Color Card**.
5. **Discard** throws the preview away.

### 7.4 Pin and compare

**Pin to Mix 1** and **Pin to Mix 2**, beside **Mix**, pin what is in the slots now (there is no need to press **Mix**
first) and keep up to two results side by side under *Pinned mixes*. Each shows its **L\*a\*b\*** values and a
**grayscale (L\* only)** version, so you can judge tone without being fooled by hue. **Keep** on a pinned mix saves it
exactly as **Add to library** would (it asks whether to add it to the active project, too). After **Try in Mixer** (8.1),
**Mix 1** holds the target.

### 7.5 What the Mixer remembers

The five percentages you use are saved as the Mixer's starting values (shown in **Settings**). Change them there any time
you want to reset where the Mixer starts.

### 7.6 How the prediction works

Colors are converted into a pigment-like representation (Mixbox) and mixed as *pigments*, not as RGB light. A verified
color is mixed using its **measured** value; an unmeasured color uses its catalog value corrected by your calibration
(5.5; what the correction learns from depends on **Ignore Custom Colors**, 3.5). The color displayed and stored for a paint is never changed by this.

---

### 7.7 Prepare batch

**Prepare batch** turns a recipe into weights for your balance. It is on the **Mixer** (beside the Pin buttons), on a
**Prediction** result and on a **Color Card**. The window lists each paint with its grams for a batch of **10 g**. Type
another weight in **Batch weight** and the grams follow.

![The Prepare batch window](docs/images/batch.png)

The percentages are read as shares **by weight**, so no density is needed. They are scaled to make the whole batch, even
when they do not add up to 100. A balance that reads to 0.01 g is recommended.

## 8. Prediction

![Prediction](docs/images/prediction.png)

Prediction is the Mixer in reverse: *"Find the recipe that lands closest to a color you type."*

1. Type the target in **Target color** (six hex digits such as `#A3512F`; the `#` is optional) and press **Suggest**.
2. The search runs in the background with a progress bar and a **Cancel** button.
3. The **Closest match** box shows the *Target* beside the *Closest match*, the verdict (**Close**, **Fair** or **Rough
   match**) with its ΔE, and the **Recipe** (up to five paints with percentages).

The search uses the working medium and brand, the pool chosen in Settings (Palette or whole library), and respects
**Ignore Custom Colors**. Some targets cannot be reached exactly with a few paints; the result is the closest the search
finds in that pool.

### 8.1 Edit recipe

**Edit recipe** lets you steer the search:

* tick **keep** on a paint to hold it in the recipe (its share may still change),
* tick **don't use** to rule it out,
* click a swatch to swap it for another paint (**keep** is ticked for it automatically),
* **Add color** to bring in a paint of your own choosing (see below),
* **Remove** to take a paint out of the recipe, which makes room for another,
* **Try in Mixer** (beside **Accept**) to adjust the percentages by hand (see below),
* **Reset keep / don't use** to clear your choices.

With **Ignore Custom Colors** ticked, **Add color** and the swatch picker list only manufacturer paints. If you had kept a
Custom or Extracted color and then tick the box, its **keep** tick is cleared, and the next **Suggest** leaves it out.

Your **keep** and **don't use** choices stay in force after **Done editing**. Every later **Suggest** obeys them until
you press **Reset keep / don't use** (in edit mode) or type a new target color. While you are not editing, a line under the
recipe lists what is still being kept or left out.

#### Adding a color of your own

1. Press **Edit recipe**, then **Add color**, and choose a paint.
2. It appears in the recipe list with **0%**. This is normal: its share has not been worked out yet. Its **keep** box is
   already ticked.
3. Press **Done editing** if you like, then **Suggest** beside **Target color**. The search works out every share again.
4. The new **Closest match** holds up to five paints. Every paint you **keep** is in it, even if it adds little. Any paint
   in the list that was *not* kept may be replaced or disappear. This is normal too.

If you would rather have your added color only when it helps, untick its **keep** box before you press **Suggest**.

**When the recipe already has five paints, Add color is greyed out.** Press **Remove** on the paint you do not want,
then **Add color**. Ticking **don't use** alone does not free the place. To rule the old paint out as well, tick
**don't use** *before* you press **Remove**; otherwise a later **Suggest** may choose it again.

After **Remove**, **Compare…** and **Accept** are greyed out until you press **Suggest**, because the match on screen
belonged to the old recipe. The last paint of a recipe cannot be removed.

You can keep at most five paints, and a paint cannot be both kept and excluded. If you exclude everything, or the pool
is empty, it tells you. **Edit recipe** is available once there is a result, and the button then reads **Done editing**.
A search with kept paints has no progress bar and cannot be cancelled part-way.

Some catalog paints carry identical color values (in Liquitex Soft Body, *Pyrrole Red* and *Quinacridone Red*). The search
cannot tell them apart. To rule both out, tick **don't use** on each.

#### Trying a recipe in the Mixer

While editing, **Try in Mixer** opens the **Mixer** with the recipe's paints and percentages in its slots, replacing what
was there. The target is pinned as **Mix 1**, with its L\*a\*b\* values; pin your own attempt to **Mix 2** to put them side
by side. Above the slots you see the target, **Your mix**, and the ΔE between them, which follows every change, with
the ΔE you started from. A line below says how your mix is off: lighter or darker (L\*), redder or greener (a\*),
yellower or bluer (b\*). Raise or lower a share and watch the number; **Mix** and **Add to library** save the result as
usual. **Clear target** hides the comparison and empties Mix 1. A photo handed over by **Inspect** stays with Prediction, not the Mixer.

### 8.2 After a result

| Button | Action |
|---|---|
| **Compare…** | Opens a window with the target and the closest match side by side, with their ΔE. |
| **Prepare batch** | Lists the grams of each paint in the recipe (7.7). |
| **Accept** | Opens an **Add to library** window asking for a **Name** and **Family** (and, if a project is active, *Also save to <project>*), then saves the closest match as a **Custom** color with its recipe. **Show in Library** and **View Color Card** then appear. |

When you arrive from **Inspect** (chapter 11), the target and the photo are already filled in, and **Accept** saves the
color *as measured from the photo*, kept with the photo.

---

### 8.3 Munsell chips

![Munsell](docs/images/munsell.png)

The **Munsell** page is a browsable set of Munsell reference colors. A Munsell color is written **hue value/chroma**, for
example `5R 4/12`: the hue (5R, a red), how light it is (4, on a scale from 1 dark to 9 light) and how intense it is (12).

* **Choose a hue** by clicking the strip of 40 hues, from the **Hue** list, or with **◀** and **▶**.
* The grid is that hue's page: value from light at the top to dark at the bottom, chroma from grey (**N**) on the left to
  intense on the right.
* **Go to** takes a written notation. Numbers between chips go to the nearest chip.
* **Click a chip** to see it large. **Find mix** (or a double click, or `Enter`) opens **Prediction**, which searches at
  once with your working Medium and Brand and your **Color pool** setting. The arrow keys move between chips.

The page draws for the **active screen** in Settings (5.8). Every chip of the hue is shown. A square marked **≈** with
a dashed edge is a color that screen setting cannot show: you see the nearest color it can, with its RGB values under
the ≈ (sRGB on a standard screen), so neighbouring squares may
look alike. A wide-gamut screen has fewer of them. Some are only theoretically possible colors, beyond any paint.

**Chips beyond the standard screen range.** You can choose them and use **Find mix**: it aims at the real chip, and ΔE
is measured to it. ColorBench computes a mix only within the standard range, so for these chips ΔE usually stays above
0, and real paint may do better than predicted. Prediction's own swatches show the nearest standard color.

**Read the result with care.** The chip on screen only approximates a painted chip, and ΔE is what ColorBench *predicts*.
Very dark and very intense chips are often beyond the paints. The Munsell data is the published renotation that comes
with the colour-science library, adapted to the screen's daylight.

### 8.4 Web Colors

The **Web Colors** page shows the named colors of web pages (CSS), in eleven groups from pink to black. The four names
marked **X11** (Gray, Green, Maroon, Purple) are the ones the older X11 list gives a different color.

* Choose a **Group**, or type part of a name in **Find by name** to search all of them.
* **Click a swatch** to see it large. **Find mix** (or a double click, or `Enter`) opens **Prediction**, as on the
  Munsell page. The arrow keys move between swatches.

### 8.5 Ridgway

The **Ridgway** page shows Robert Ridgway's *Color Standards and Color Nomenclature* (1912): 1,115 names on 53 plates.
As in the book, a plate has three hues side by side, with tints above the full tone and shades below it. The last plate
holds the greys.

It works like Web Colors: choose a **Plate**, or **Find by name**, then click and **Find mix**. The screen values come
from scans of the book, so they are **approximate**.

## 9. Projects

A **project** is a named collection of colors for one piece of work, tied to one **brand** (project names are unique
per brand, ignoring capitals; the same name may exist under another brand). A project only holds colors of its own brand,
each at most once.

### 9.1 The project list

* Type a name (up to 80 characters) and press **Create**. The list shows the projects of the **working Brand**, and a new
  project belongs to it.
* For each project: **View Colors** shows the project's own page; **Make Active** makes it the *active* project (the
  button then reads **Deactivate**, and an *Active* tag shows); **Rename** and **Delete** do what they say.
* **Extract Palette from Image…** works from here too (9.4).

Only **one** project is active at a time, and **only the active project can be changed**. "Save to Project" actions
elsewhere put things into it, and the Mixer, Prediction and others show *"Active project: …"*. Any other project can be
looked at but not changed: **View Colors** shows its colors, notes and saved shades, with a *View only* line, and no
adding, removing, extracting or editing of notes. To work in it, press **Make Active** first. With no active project,
nothing can be saved to a project.

Deleting a project removes its memberships, its pending extraction swatches and its extraction source image. **It never
deletes colors** from the Library.

### 9.2 Inside a project

Press **View Colors** to see it. At the top: **Project Colors**, **Colors Extracted**, **Pending
Extractions** and **Shades Added** counts, and a summary showing status, brand and medium, creation date, library
membership and the extraction queue.

| Button | Action |
|---|---|
| **← All Projects** | Back to the list. |
| **+ Add Color** | Add a library color of the project's brand. |
| **Extract Palette from Image…** | See 9.4. |
| **Browse Project Shades** / **Load Project Shades** | The shade sets saved into this project. |
| **Prepare Batch** | Under each color, the percentage and grams of each paint from its latest recipe. Each batch starts at 10 g; type another weight over it. |
| **View Notes** / **Open Notes** | Free-form notes, up to **3,000 words**. |
| **Remove** (on a color) | Takes the color out of the project only; the color stays in the Library. |

### 9.3 Saving into a project

From the Library or Palette use **Save to Project**; from the Mixer tick *Also save to …*; from Shades use **Save to
Project…**; from Harmony use **Add to Project**, which first saves the theoretical color as a Custom library color
(without a recipe). All of them save into the **active** project and need one, and every save is entered in the
activity log.

### 9.4 Extracting a palette from an image

1. Press **Extract Palette from Image…** and choose a photo. It extracts into the active project, from inside it or
   from the list (press **Make Active** first if none is). A slider,
   **Colors to find** (5 to 20, default 10), sets how many colors to look for.
2. ColorBench clusters the image's pixels in Lab space into a handful of dominant colors, drops noise, and merges
   near-duplicates. For each cluster it predicts a recipe and finds the nearest library color. These are **staged**:
   *nothing real is created yet*.
3. The **Extracted Palette** panel shows the swatches. Tick the ones you want, or **Select All**. **Ignore custom colors** (and the
   Palette-only setting) only affect the *recipe prediction* for each swatch.
4. **Add selected to library** adds them. A small window offers an optional name **prefix** and **suffix** (30 characters
   each). For each swatch:
   * if an existing library color of the project's brand is within **ΔE 1.5**, that color is simply **linked** to the
     project;
   * otherwise a new **Extracted** color is created (named *prefix – suggested name – suffix*, with duplicates avoided),
     given a freshly predicted recipe, put in the Palette if there is room, and linked to the project.
5. **Delete Selected** discards unreviewed swatches.

A project keeps **one** unreviewed batch. Running a new extraction asks you to confirm replacing it, and never touches
colors you already added.

---

## 10. Shades, Compare and Harmony

### 10.1 Shades

![Shades](docs/images/shades.png)

Shades builds a **20-step gradient card** between two colors, interpolated in **CIE L\*a\*b\***, so equal steps *look*
equal (equal steps in RGB do not).

1. Under **Start** and **End**, choose a library color (**Choose a color…**) or type a hex and press **Use**.
2. Press **Run**. The card shows all 20 steps with their hex and the percentage mix of the two ends.
3. **Save Image** writes a PNG, **Save as PDF** writes a vector PDF, **Save to Project…** links the pair to the active project.

Saving needs **two library colors** (a custom hex can be generated but not saved; add it to the library first), and the
two must differ. A set held by a project that is not active cannot be moved or deleted. The working brand's saved sets are listed under *Recent saved shades* and in **Browse Saved Shades**, where you can open,
link or delete them. Saving the same pair again replaces its earlier image.

### 10.2 Compare

![Compare](docs/images/compare.png)

Compare places any two colors side by side. Each side can be a library color of **any** brand or medium (including
Custom and Extracted colors), or a typed hex.

* **Choose Color** opens a picker with **Brand** and **Family** filters (it follows the Settings pool for Palette only). Type a hex under **or Hex** and press **Use**.
* **Quick compare** from the Library or Palette: **Compare · 1** (or *Compare as Color 1*) remembers a color; when you
  then press **Compare · 2** on another, a small *Compare colors* window opens in place and both slots are cleared.
  Remembered colors are also picked up when you open the Compare page. **Reset Compare** empties the slots.
* The result shows the two swatches, their Munsell notations, **ΔE 2000 (D65, 10°)** with a bar from 0 to 20+, and a
  table of L, a, b for each color and the difference **Δ**.

### 10.3 Harmony

![Harmony](docs/images/harmony.png)

Harmony finds real paints at the hue angles a color scheme asks for, next to the *theoretical* color at that angle.

1. **Choose color** for the **Origin color**.
2. Choose a **Scheme**:

   | Scheme | Targets |
   |---|---|
   | Complementary | one color 180° away; the 3 nearest paints on each side |
   | Split-complementary | two targets, 150° and 210° away |
   | Analogous | two targets, 30° either side of the origin |
   | Triadic | two targets, 120° and 240° away |
   | Tetradic / Square | three targets, 90°, 180° and 270° away |
   | Rectangle | three targets, 60°, 180° and 240° away |
   | Monochromatic | the 3 nearest tints and 3 nearest shades of the same hue; the **Tint / shade %** box sets how far toward white or black the theoretical pair is calculated |

   For every target (except Monochromatic) the 3 nearest paints are listed.

3. Choose a **Hue mode**: **Pure hue** (the Lab hue angle) or **Munsell** (the real Munsell hue circle; colors outside
   Munsell's coverage are left out).
4. Press **Calculate**.

Each result card shows the theoretical target with **Add to Library…** and **Add to Project**, followed by the nearest real
paints, each with **Show in Library**. Near-neutral colors (chroma below 3) are left out because they have no meaningful
hue.

---

## 11. Inspect and the Color Wheel

### 11.1 Inspect

Inspect measures a color from a **photograph**.

1. Press **Choose Photo…** and pick an image. ColorBench converts it to sRGB properly (honouring its embedded profile) and
   **averages every pixel** into one hex. Large camera files take a moment.
2. The page shows the **Source file**, the **Measurement** and the **Hex**. **Copy hex** copies it.
3. **Done** hands the color and the photo to **Prediction**, which finds a recipe. **Accept** there saves the color as a
   Custom color *kept with the photo*, together with the recipe and how close it came (ΔE against the photo). **Exit**
   leaves without saving.

For a good measurement, photograph a flat, evenly lit area of paint filling the frame, in daylight, with no glare.
If a color of the same name already has a recipe, the save is refused as a duplicate rather than silently renamed.

### 11.2 Color Wheel

![The Color Wheel](docs/images/color-wheel.png)

A large HSV disc: **hue** around the circle, **saturation** from the centre outward.

* Type a hex in **Hex color** to place a marker; click anywhere on the wheel to read its hex, hue and saturation.
* **Brightness · HSV Value** (100%, 75%, 50%, 25% or *Custom…*) chooses which slice of the color solid the disc shows.
  This is HSV's *value*, not perceptual lightness. **↩ Reset to original hex** returns to the color you typed.
* Zoom with the mouse wheel (toward the cursor) and drag, or Ctrl+drag, to move. **Reset size & position** restores the
  view.
* **Add to Library** saves the **best achievable mix** of the working brand for the color you clicked, with its recipe.
  Its hex may therefore differ slightly from the clicked one. It is refused if that hex is already in the library or no
  recipe can be found, and it honours the Palette-only and *Ignore Custom Colors* settings. **Show in Library** and **View
  Color Card** then appear.

---

## 12. Color Cards

A **Color Card** is a one-page record of a color that has a recipe. Reach it with **View Color Card** (Library, Palette,
Mixer, Prediction, Color Wheel). A color with no recipe has no card, and the button is greyed.

There are three kinds:

| Kind | When | Shows |
|---|---|---|
| **Mix card** | a color from the Mixer, Prediction or Color Wheel | the **Predicted** color, a space for the **photo-measured** color, and the decision to make |
| **Photo-only card** | a color measured in Inspect | the **measured** color as the official one |
| **Physical-mix card** | a measured sample paired with the paint mix that made it | the measured sample and its recipe |

On a mix card you make **one decision**: **Keep** the prediction, or **Replace** it with a photo of the real mix. For
**Replace**, choose a photo, drag the square onto the paint (drag its corner to resize), and press **Use this crop**; the
average color of the square becomes the measured color. Then **Save this card**.

The card's **title is the color's live name**; the ingredients are the recipe's frozen snapshot.

* **Prepare batch**, under the ingredients, lists the grams of each paint (7.7).
* **Export PDF** writes the card. A new **revision** is created only if the name, hex, recipe or decision really changed,
  so printing twice does not clutter your folder.
* **Force reprint** always writes a new revision.
* **Open PDF** opens the latest.

PDFs go to the library's `cards` folder.

---

## 13. Settings, backups and your data

### 13.1 Settings

![Settings](docs/images/settings.png)

| Section | What you can set |
|---|---|
| **Welcome screen and activity log** | **Show welcome screen at launch**; **Open welcome screen now**; **Export activity log** (a CSV in `exports/` of the **whole** log, deletions and removals included); **Delete past logs** (permanently removes every entry before today; irreversible). |
| **Mixer, Palette, Prediction and Shades defaults** | The five **slot percentages**; **Maximum Palette colors** for each brand and medium; **Color pool**: *Only my Palette* or *The whole library*. Press **Save settings**. |
| **Family management** | Add families beyond the original ten; delete one only when no color carries it. |
| **Brand management** | Add or delete brand names (a brand can be deleted only when no color uses it and it has no projects). |
| **Medium management** | Add or delete media. *Acrylic* also counts every color that has no medium recorded, so it cannot be deleted while any exist. |
| **Container presets** | Save a premixed container's recipe (up to five number and percentage pairs) so the Mixer can load it from **Load preset**. |
| **Screens** | Monitor profiles for wide-gamut swatches. Add a screen with a name, model and gamut (**sRGB**, **Display P3**, **Adobe RGB (1998)**) and **Make active**. Only one is active. |

New families are always chosen by hand: the automatic family guess only knows the original ten.

### 13.2 What is stored where

See [INSTALL.md](INSTALL.md#4-where-everything-is). In short, all your data is in `~/.local/share/colorbench`.

### 13.3 Backups

ColorBench protects your library in three ways:

* **At every start**, before it changes anything, it makes a **verified** SQLite backup in `backups/` named like
  `colorbench-2026-12-16_00-26-28_…-startup.db`.
* **Manually**: on the Admin page, **Create backup now** (do this before anything important).
* **Restoring**: choose a backup in the list and press **Restore selected backup**. The current database is first
  preserved as a separate *pre-restore* backup, so a restore can itself be undone.

The **10 most recent** routine backups (start-up and manual) are kept; older ones are removed automatically. Safety copies
taken before Admin operations (`admin-…`) and before a restore (`pre-restore`) are kept separately, the newest **30**.
Backup and restore buttons exist only on the Admin page, so with `COLORBENCH_DEBUG=0` there is no backup tool inside the
program (the startup backup still happens). If the program won't open, you can restore
by hand: close ColorBench, copy the chosen file from `backups/` over `colorbench.db`.

For safety beyond the program, copy the whole library folder to another disk now and then. It is a plain folder.

### 13.4 The activity log

Every important action (colors added, mixes saved, cards created, shades exported, projects created, colors added to or
removed from projects, colors deleted, projects deleted, shade sets deleted) is logged and listed, newest first, on the
Welcome screen, where you can filter by kind. Entries older than 30 days are tidied away automatically. **Export activity
log** saves a CSV first if you want a permanent record.

### 13.5 Container presets

Mixing the same premix often (for example a mid-grey in a labelled jar)? In **Settings → Container presets** press **New
preset**, give it a name and fill up to five *number / percentage* pairs (a color number such as `1-9`, and a
percentage), then **Add preset**. In the Mixer, **Load preset** fills the five rows from it. A color used by a preset
cannot be deleted (5.6).

### 13.6 Housekeeping

ColorBench removes temporary files it left behind, but only dot-files with its own temporary names, and only when
they are old enough: abandoned Inspect sessions after a day, interrupted uploads and restores after an hour. It never
touches a real photo, card or backup.

---

## 14. Adding more paint catalogs

A **new library** contains every included catalog, 864 colors in all. You have nothing to download or run.

A library made by **version 5.16 or earlier** started with **Golden Heavy Body** (128 colors) only, and updating
ColorBench does not add to it. The other catalogs are loaded with small command-line tools in the project folder. Each is
safe to run again: it skips colors already present (matched by name *and* brand), registers the brand and medium so they
appear in Settings, and leaves everything else alone.

Quit ColorBench first (or at least make a backup), open a terminal in the project folder, and run these with the
project's own Python (`.venv/bin/python`, made by the installer):

```bash
.venv/bin/python import_golden_lines.py         # Golden Fluid, OPEN, SoFlat Matte, High Flow
.venv/bin/python import_liquitex_lines.py       # Liquitex Basics, Basics Fluid, Heavy Body, Soft Body, Ink
.venv/bin/python import_winton_oil.py           # Winsor & Newton Winton Oil Colour (medium: Oil)
.venv/bin/python import_daniel_smith_lines.py   # Daniel Smith Extra Fine Watercolors, 24-color dot card (medium: Watercolor)
```

They load into the library in `~/.local/share/colorbench` (or the folder named by `COLORBENCH_DATA`). The library must
already exist: start ColorBench once first. Restart ColorBench afterwards and choose the new **Medium** and **Brand** on
the Library page.

After all four, the library holds 864 colors. The catalog data is the manufacturers' published color information; see the
note on licensing in the [README](README.md#licence).

You can also add any paint by hand with **New Color**, and add brands, families and media in Settings.

---

## 15. The Admin page

The Admin page is for maintenance. It appears only when the program is started in **debug mode**, which the launcher
turns on by default; start with `COLORBENCH_DEBUG=0` to hide it. ![The Admin page](docs/images/admin.png)

The first time you open it, a **danger notice** explains
that these tools change library numbering or permanently remove colors; you can dismiss it for good.

Each operation opens a window that first **inspects** your data and shows what it found. For the six that change data
(and Rebuild Search Index, which only validates), you then confirm **once**, and the change runs on exactly what was inspected. Before any of them changes
data (a rebuild with nothing to change takes none), ColorBench takes a **verified safety backup by itself** and refuses to continue without it; if the change fails
part-way, all of it is rolled back. Even so, press **Create backup now** before anything you care about.

| Operation | Kind | What it does |
|---|---|---|
| **Renumber Library** | structural | Recalculates every color number from the current brand, family and alphabetical order, remapping every recipe, card and project reference. Custom and Extracted colors must be removed first. |
| **Delete Custom Colors** | destructive | Choose a brand, tick the Custom (**M**) colors to remove, and see what depends on them first. Nothing is deleted if one is in use elsewhere (5.6). |
| **Delete Extracted Colors** | destructive | The same for committed Extracted (**E**) colors. Pending extraction results are not touched. |
| **Delete Colors by Number Range** | destructive | Previews, then deletes an inclusive range of color numbers, with their own recipes and cards. Nothing is deleted if one is in use outside the range (5.6). |
| **Database Integrity Check** | diagnostic | Read-only: SQLite integrity, foreign keys, required values and logical references. |
| **Data Audit** | diagnostic | Read-only data-quality inspection of colors and their metadata. |
| **Find Duplicate Colors** | diagnostic | Colors that share exactly the same hex within the chosen brand. Nothing is deleted. |
| **Find Near-Duplicate Colors** | diagnostic | Colors that look almost the same (ΔE 2000), but are not identical. |
| **Find Orphan Records** | diagnostic | Records that point at colors or projects that no longer exist. |
| **Database Statistics** | diagnostic | Totals, counters, database size and backup status. |
| **Rebuild Color Names** | rebuild | Previews and regenerates the eligible *generated* names in a brand with the standard naming scheme. |
| **Recalculate Color Metadata** | rebuild | Recomputes the Lab values that differ from what the hex implies, and applies the family rule of 5.4 to manufacturer paints, in one brand or all. Families you chose by hand, and the families of your own colors, are kept. |
| **Rebuild Search Index** | rebuild | Validates the sources Search reads. Search has no stored index, so this checks rather than rebuilds. |

The Admin page also holds the backup tools of 13.3.

---

## 16. Worked examples

### 16.1 Mix a color and keep the recipe

1. **Library**: set **Medium** *Acrylic* and **Brand** *Golden Heavy Body*.
2. **Settings → Color pool**: choose *The whole library* (or add the paints you own to the Palette first, and keep
   *Only my Palette*). Press **Save settings**.
3. **Mixer**: in rows 01 to 03 enter `1-1` (Zinc White) 40, `1-9` (Ultramarine Blue) 10 and `1-2` (Yellow Oxide) 5.
4. Read the **Mud Check**. If it warns, try a different third paint, or accept it if you wanted a grey.
5. Press **Mix**. Rename the result, check the family, press **Add to library**.
6. Press **View Color Card**, choose **Keep**, **Save this card**, then **Export PDF**.

### 16.2 Match a color you have in mind

1. **Prediction**: type `#A3512F` and press **Suggest**.
2. If the verdict is **Rough**, press **Edit recipe**, tick *don't use* on the paint that looks wrong (or *keep* on
   one you want), and **Suggest** again.
3. When satisfied, press **Accept**. The color is saved with its recipe. Mix it for real, then use the Color Card's
   **Replace** with a photo of your real mix to record what you actually got.

### 16.3 Match a color from a photo

1. **Inspect → Choose Photo…**, pick a picture of the paint or object. Press **Done**.
2. **Prediction** opens with the target filled in. Press **Suggest**, then **Accept**.
3. The new Custom color keeps the photo and the recipe.

### 16.4 Build a palette from a painting or photo

1. **Project**: create a project (for example *Harbour study*) and press **Make Active**.
2. **Extract Palette from Image…**, choose the image, wait for the swatches.
3. Tick the ones you want, give an optional prefix, press **Add selected to library**.
4. The colors are now in the project and the Library, each with a predicted recipe.

### 16.5 Teach ColorBench your real paints (calibration)

1. Photograph your swatch chart or paint-outs in even daylight, with a neutral reference.
2. **Library → Edit Color… → Calibration → Upload photo…** for a few important colors (a white, a black, a red, a blue,
   a yellow). **Save** each.
3. Colors near those will now mix more accurately, even though you never measured them.
4. If a reading turns out wrong, **Delete calibration** restores the catalog value.

### 16.6 A tint ladder for a project

1. **Shades**: **Start** a color, **End** *Titanium White*, **Run**.
2. **Save as PDF** for a printed reference, and **Save to Project…** to keep it with your work.

### 16.7 Use a second, separate library

```bash
COLORBENCH_DATA=~/colorbench-test ./run-colorbench.sh
```

The first start asks whether to copy your main library or start empty. The two libraries never interfere.

---

## 17. Troubleshooting and questions

**A search or the Mixer's picker finds nothing.**
Check the header: *"Working in: …"* and *"Searching: …"*. With *"Palette only"*, add paints to the Palette or choose *The
whole library* in Settings. You can also change Medium/Brand on the Library. Also untick **Ignore Custom Colors** if you are looking for
your own mixes.

**"can't mix different media together".**
All paints in one mix must share a medium. Remove the paint of the other medium.

**"No slots filled in -- nothing to mix."**
Enter at least one color with a percentage above zero.

**"Palette is full".**
Raise **Maximum Palette colors** in Settings, or remove a color from the Palette.

**Save to Project says there is no active project.**
Press **Make Active** on the Projects page. Projects belong to one brand, and a color can only join a project of its
own brand (chapter 9).

**"Custom hex colors can be generated but not saved."**
Shades saves library colors only. Add the hex to the Library (**New Color…** or the Color Wheel), then use it.

**The color on screen does not match the paint.**
Screens, photos and paint all differ. Use **Calibration** (5.5), set your screen's **gamut** in Settings (5.8), and
verify real mixes with a Color Card's **Replace**.

**The Admin page is missing.**
It appears only in debug mode (chapter 15).

**Something is wrong with the library.**
Close ColorBench and restore the newest backup (13.3). The text of the error is also written to
`~/.local/share/colorbench/logs/colorbench.log`.

**Can I use ColorBench on two computers?**
Yes, but one at a time on one library. Copy the library folder between them (INSTALL.md, section 6).

**Is anything sent over the internet?**
No. ColorBench has no network code. Only installing the libraries (once) uses the network.

**Can I sell what I make with it?**
The recipes and colors you create are yours. The *program's* own code is under the MIT License, but the Mixbox mixing
engine it uses is non-commercial (CC BY-NC 4.0), so do not sell or commercially redistribute ColorBench without settling
that (see the README).

---

## 18. Reference

### 18.1 Files in the library folder

| Path | Contents |
|---|---|
| `colorbench.db` | the library: colors, recipes, projects, settings, presets, screens, activity log |
| `photos/` | photographs kept with colors, and a `_crop.jpg` version used on cards |
| `cards/` | Color Card PDFs |
| `swatches/` | Saved swatch images |
| `shades/` | Saved shade cards (PNG and PDF) |
| `calibration/` | Calibration photos, named by color number |
| `exports/` | Activity-log CSV, the manual as a PDF |
| `backups/` | Database backups; `…-startup`, `…-manual`, `…-pre-restore`, `…-admin-<operation>` |
| `logs/` | `colorbench.log`, rotated at 1 MB with five old files kept |

### 18.2 Numbers worth knowing

| Item | Value |
|---|---|
| Paints in one mix / Prediction recipe | up to 5 |
| Close / Fair match | ΔE 2000 ≤ 2 / ≤ 5 |
| Mud check | chroma < 12 strong, < 25 caution |
| Shade card steps | 20, in CIE L\*a\*b\* |
| Palette maximum | 500 per brand and medium, unless changed in Settings |
| Extraction: link an existing color if within | ΔE 1.5 |
| Project notes | up to 3,000 words |
| Backups kept | 10 routine (start-up, manual); 30 safety copies (before Admin operations and restores) |
| Activity log kept | 30 days |
| Harmony ignores colors with chroma below | 3 |

### 18.3 Keyboard and mouse

| Action | Keys |
|---|---|
| Quit | `Ctrl+Q` |
| Show / hide the sidebar | `Ctrl+B` |
| Run a search | `Enter` in the search box |
| Open a search result | double-click or `Enter` |
| Color Wheel zoom | mouse wheel |
| Color Wheel move | drag, or `Ctrl`+drag |
| Row actions in Library and Palette | right-click a row |

### 18.4 Command line

| Command | Purpose |
|---|---|
| `./run-colorbench.sh` | start ColorBench |
| `./run-colorbench.sh --stop` | ask the running ColorBench to close |
| `./run-colorbench.sh --check` | verify the environment |
| `packaging/linux/install.sh` | install or repair |
| `packaging/linux/install.sh --uninstall` | remove the menu entry |
| `.venv/bin/python import_*.py` | load a paint catalog (chapter 14) |

### 18.5 Known limits

* The mixing model is an estimate. It is more reliable for opaque, well-measured paints than for very transparent
  glazes, and tinting strength is only modelled approximately.
* Only the Library, Palette, Munsell, Harmony, Projects and Compare use the wide-gamut screen profile.
* Only some of the Tutorial's slides have pictures.
* The paint data comes from manufacturers' published information and may contain errors. Correct what you find with
  **Edit Color…**.

---

## 19. Glossary

- **Active project**: the one project that can be changed, and that "save to project" actions put things into.
- **Brand**: a product line, for example *Liquitex Heavy Body*.
- **Calibration**: recording a real reading of a color so ColorBench can trust and correct it.
- **Catalog value / electronic value**: the color the manufacturer's data gives; the snapshot kept when you measure.
- **Chroma**: colorfulness; low chroma looks grey or muddy.
- **Color pool**: where Mixer, Shades and Prediction look for paints: the Palette or the whole library.
- **Custom color**: a color you made (a mix, an accepted prediction, a photo measurement, one you typed).
- **ΔE 2000 (delta E)**: the standard measure of how different two colors look; smaller is closer.
- **Extracted color**: a color created by extracting a palette from an image.
- **Family**: a hue group such as blues or earths used for filtering and naming.
- **Hex**: a color written as `#RRGGBB`.
- **Lab (L\*a\*b\*)**: a perceptual color space in which distance approximates visual difference.
- **Medium**: acrylic, oil or watercolor; mixes never combine media.
- **Mixbox**: the pigment-mixing method used to predict mixes.
- **Mud check**: the Mixer's warning that a mix has lost its chroma.
- **Munsell**: a hue/value/chroma notation for color.
- **Number**: a color's `brand-sequence` identifier, such as `1-9`.
- **Palette**: the paints you own, per medium and brand.
- **Recipe**: the paints and percentages that make a color.
- **Revision (of a card)**: a numbered export of a Color Card; created only when something changed.
- **Verified (✓)**: a color with a recorded measurement.
- **Working context**: the Medium and Brand chosen on the Library, shared by the other pages.
