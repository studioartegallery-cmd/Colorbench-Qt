# Installing ColorBench

This guide covers installing, starting, updating, moving and removing ColorBench on Linux. For what the program does
and how to use it, see the [README](README.md) and the [manual](MANUAL.md).

ColorBench installs **for one user, in one folder**. It does not need root, does not touch system Python and does not
install anything outside the project folder except an optional menu entry and icon under `~/.local/share`.

## 1. What you need

| | |
|---|---|
| Operating system | Linux with a graphical session (X11 or Wayland) |
| Python | 3.12, 3.13 or **3.14** (developed and tested on 3.14). The libraries are not yet available for 3.15. |
| Disk space | about 1.2 GB for the Python environment (PySide6 is most of it), plus a few MB for the library |
| Network | needed **once**, to download the libraries. ColorBench itself never uses the network. |
| `git` | only to download the source; you can also unpack a zip file |

Check Python:

```bash
python3 --version
```

If it is missing or too old, install it from your distribution:

```bash
sudo dnf install python3            # Fedora
sudo apt install python3 python3-venv   # Debian, Ubuntu
```

Qt 6 needs one system library to open its window on X11. Most desktops already have it. If ColorBench later complains
that it *"could not load the Qt platform plugin xcb"*, install it:

```bash
sudo dnf install xcb-util-cursor    # Fedora
sudo apt install libxcb-cursor0     # Debian, Ubuntu
```

## 2. Install

### 2.1 Get the source

```bash
git clone https://github.com/studioartegallery-cmd/Colorbench-Qt.git
cd Colorbench-Qt
```

Put the folder wherever you like and keep it there: the menu entry points at it. If you move the folder later, run the
installer again (section 5).

### 2.2 Run the installer

```bash
packaging/linux/install.sh
```

It does four things, and tells you as it goes:

1. creates a Python environment in `.venv` inside the project folder (kept if it already exists). It uses Python 3.14,
   3.13 or 3.12 when one is installed, even if your default `python3` is newer;
2. installs the libraries listed in `requirements.txt` into it;
3. runs `./run-colorbench.sh --check`, which proves every library imports and shows where your library will live;
4. adds **ColorBench** to your applications menu, with a *Stop ColorBench* right-click action.

Options:

| Option | Effect |
|---|---|
| `--no-desktop` | environment only; no menu entry |
| `--no-venv` | menu entry only; use the environment that is already there |
| `--name "ColorBench (Qt)"` | the name shown in the menu (and in *Stop …*) |
| `--uninstall` | remove the menu entry and icon (see section 7) |
| `PYTHON=/usr/bin/python3.14 packaging/linux/install.sh` | build the environment with a particular interpreter |

The installer is safe to run again at any time: it keeps the existing environment, refreshes the libraries and rewrites
the menu entry.

### 2.3 Install by hand (if you prefer)

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
./run-colorbench.sh --check
```

An environment called `.venv-fedora` is also recognised, so a setup made for the earlier development builds keeps
working.

## 3. Start ColorBench

* **From the menu:** open your applications list and choose **ColorBench**. (Some desktops need you to log out and in,
  or to wait a few seconds, before a new entry appears.)
* **From a terminal:** `./run-colorbench.sh` in the project folder. You can link it somewhere on your `PATH`:
  `ln -s "$PWD/run-colorbench.sh" ~/.local/bin/colorbench`.

Only one ColorBench can use a library at a time. Starting a second one does not open a second copy: it brings the
window of the first one to the front.

### 3.1 First start

A new installation has no library yet, so the first start asks one question:

* **Copy my library from …** – offered when ColorBench finds an existing library in its own folder or in a sibling folder
  named `Code`. You can also point it at any other folder that contains a
  `colorbench.db`.
* **Start with a new library** – creates a library with every included paint catalog (864 colors) and no projects or
  recipes of your own. See [the manual](MANUAL.md#14-adding-more-paint-catalogs).

Copying is **always a copy**. The original database and pictures are opened read-only and are never changed, moved or
deleted, so the old version keeps working exactly as it did. If anything goes wrong part-way, what was written is removed
again and you can retry. A database that is open in the old version at the time is copied consistently.

What is copied: the database and the `photos`, `cards`, `swatches`, `shades`, `calibration` and `exports` folders.
Old backups and logs are left behind on purpose.

If you close the question without answering, ColorBench quits and creates nothing.

### 3.2 Stop ColorBench

Close the window or use **File → Quit** (`Ctrl+Q`). To stop it from outside, for example when the window is hidden or
the program is busy:

* right-click the **ColorBench** entry in the applications menu and choose **Stop ColorBench**, or
* run `./run-colorbench.sh --stop`.

Both ask the running program to close itself properly, so the window position is saved and nothing is cut off mid-write.
They say *"ColorBench is not running."* if there is nothing to stop.

## 4. Where everything is

| What | Where |
|---|---|
| The program | the project folder you cloned |
| Python environment | `<project>/.venv` |
| Your library and pictures | `~/.local/share/colorbench/` (or `$XDG_DATA_HOME/colorbench/`) |
| Window size and position | `~/.config/ColorBench/ColorBench.conf` |
| Theme and sidebar state | stored inside the library, so they travel with it |
| Menu entry | `~/.local/share/applications/colorbench-qt.desktop` |
| Menu icon | `~/.local/share/icons/hicolor/scalable/apps/colorbench-qt.svg` |
| Log file | `~/.local/share/colorbench/logs/colorbench.log` (rotated; each up to 1 MB, with the five previous ones kept) |

Inside the library folder:

```
colorbench.db     the library (SQLite)
backups/          automatic and manual backups, newest 10 kept
photos/  cards/  swatches/  shades/  calibration/  exports/
logs/
```

### Environment variables

| Variable | Meaning |
|---|---|
| `COLORBENCH_DATA` | use this folder for the library instead of `~/.local/share/colorbench`. Handy for a second, separate library (a test one, or one per client). |
| `XDG_DATA_HOME` | moves the default data folder (and the menu entry) under it. Must be an absolute path. |
| `COLORBENCH_DEBUG` | `1` shows the **Admin** page, `0` hides it. The launcher sets `1` unless you set it. |
| `PYTHON` | (installer only) the interpreter used to build `.venv`. |

Example, a separate library on another disk:

```bash
COLORBENCH_DATA=/mnt/work/colorbench-client-a ./run-colorbench.sh
```

Each folder is an independent library with its own lock, so two different libraries *can* be open at the same time.

## 5. Update

```bash
cd Colorbench-Qt
git pull
packaging/linux/install.sh
```

Starting a new version **backs up your library first** (verified, in `backups/`) and then migrates its structure if the
new version needs it. If something looks wrong afterwards, stop ColorBench and restore the backup (manual, section 13).

If you moved the project folder, run `packaging/linux/install.sh` from the new location so the menu entry points there.

## 6. Move your library to another computer

1. Quit ColorBench.
2. Copy the whole `~/.local/share/colorbench` folder to the other machine, to the same place.
3. Install ColorBench there (section 2) and start it. It finds the library and opens it; it does not ask the first-run
   question because a library already exists.

Or leave the new machine's data folder empty and choose *Copy my library from…* on first start, pointing at the copied
folder.

## 7. Uninstall

```bash
packaging/linux/install.sh --uninstall      # removes the menu entry and icon only
rm -rf .venv                                # removes the Python environment
```

Then delete the project folder. **Your library is not removed by any of this.** It lives in
`~/.local/share/colorbench`; delete that folder yourself only if you are sure you no longer want your colors, mixes,
photos and cards.

## 8. Checking an installation

```bash
./run-colorbench.sh --check
```

prints, for a healthy installation:

```
ColorBench 5.18 environment OK; library folder: /home/you/.local/share/colorbench; Admin page: True
```

If a library is missing it names it (for example *"ColorBench is missing: mixbox — run packaging/linux/install.sh"*).

To run the program's own test suite (optional, takes a couple of minutes, needs no display):

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::ResourceWarning -m unittest discover -s tests
```

## 9. Troubleshooting

**The menu entry does not appear.**
Wait a few seconds or log out and in. Check the file exists:
`ls ~/.local/share/applications/colorbench-qt.desktop`. Run `packaging/linux/install.sh --no-venv` to rewrite it.
On a desktop that reads a different folder, set `XDG_DATA_HOME` to that folder's parent when you run the installer.

**Nothing happens when I click the menu entry.**
Run `./run-colorbench.sh` in a terminal; the error is printed there. Also look at
`~/.local/share/colorbench/logs/colorbench.log`.

**"ColorBench needs Python 3. Run packaging/linux/install.sh first."**
There is no `.venv` and no `python3` on your path. Run the installer.

**"Could not load the Qt platform plugin 'xcb'."**
Install the missing library from section 1 (`xcb-util-cursor` / `libxcb-cursor0`). On Wayland you can also try
`QT_QPA_PLATFORM=wayland ./run-colorbench.sh`.

**"ColorBench is already running" with a process number.**
Another copy holds this library and did not answer, usually because it is frozen. Use *Stop ColorBench*, or end that
process by its number with `kill <number>`, then start again. A lock left by a crashed copy is taken over automatically,
so this message means the other process is genuinely still alive.

**"ColorBench could not start — the library could not be opened."**
The message shows the reason. Common ones: the library folder is read-only; the disk is full; the database is damaged. If
the database is damaged, restore the newest file in `backups/` by copying it over `colorbench.db` while ColorBench is
closed (or use Admin → *Restore selected backup* if the program opens).

**pip fails while installing.**
You need a network connection for this step. An error that mentions `gfortran`, or pip compiling a library for a long
time, means there is no ready-made build for your Python version. Install Python 3.14 (on Fedora:
`sudo dnf install python3.14`) and run `packaging/linux/install.sh` again: it rebuilds the unfinished environment.

**The Admin page is in the sidebar and I don't want it.**
Start with `COLORBENCH_DEBUG=0 ./run-colorbench.sh`. To make that permanent, edit the `Exec=` line of the menu entry to
`env COLORBENCH_DEBUG=0 "…/run-colorbench.sh"`.

**I still have the old browser-based ColorBench entry.**
It is a separate entry (`colorbench.desktop`) pointing at the old folder, and keeps working. The new one is named
`colorbench-qt.desktop`. Give the new one a different name with `--name` if you want to tell them apart in the menu.
