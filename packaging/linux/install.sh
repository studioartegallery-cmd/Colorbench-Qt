#!/usr/bin/env bash
# rev 1.1
# Installs ColorBench for the current user: a Python environment with the libraries it needs, and (optionally)
# an entry in the applications menu with a "Stop" action. Nothing is installed system-wide and nothing needs root.
#
#   packaging/linux/install.sh                 environment + menu entry
#   packaging/linux/install.sh --no-desktop    environment only
#   packaging/linux/install.sh --no-venv       menu entry only (use the Python environment that already exists)
#   packaging/linux/install.sh --name "ColorBench (Qt)"     the name shown in the menu
#   packaging/linux/install.sh --uninstall     remove the menu entry and icon (the library and the environment stay)
#
# Environment variables: PYTHON (interpreter to build the environment with; default the newest of python3.14,
# 3.13 and 3.12 that is installed, else python3), XDG_DATA_HOME (where the menu entry goes, default ~/.local/share).
set -euo pipefail

project_dir="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
apps_dir="$data_home/applications"
icons_dir="$data_home/icons/hicolor/scalable/apps"
desktop_id="colorbench-qt"
name="ColorBench"
do_venv=1
do_desktop=1
uninstall=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-venv) do_venv=0 ;;
        --no-desktop) do_desktop=0 ;;
        --uninstall) uninstall=1 ;;
        --name) shift; name="${1:?--name needs a value}" ;;
        -h|--help) sed -n '2,16p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
    esac
    shift
done

if [[ $uninstall -eq 1 ]]; then
    rm -f "$apps_dir/$desktop_id.desktop" "$icons_dir/$desktop_id.svg"
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$apps_dir" 2>/dev/null || true
    echo "Removed the ColorBench menu entry. Your library (~/.local/share/colorbench) was not touched."
    exit 0
fi

if [[ $do_venv -eq 1 ]]; then
    # The pinned libraries are published ready-made for Python 3.12 to 3.14. A newer default python3 would have to
    # compile them, which fails without extra compilers, so one of these is preferred when it is installed.
    python="${PYTHON:-}"
    if [[ -z "$python" ]]; then
        for candidate in python3.14 python3.13 python3.12; do
            if command -v "$candidate" >/dev/null 2>&1; then python="$candidate"; break; fi
        done
        python="${python:-python3}"
    fi
    if ! command -v "$python" >/dev/null 2>&1; then
        echo "Python 3 was not found. Install it first (for example: sudo dnf install python3)." >&2
        exit 1
    fi
    if ! "$python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
        echo "ColorBench needs Python 3.12 or newer; $("$python" --version 2>&1) was found." >&2
        exit 1
    fi
    if ! "$python" -c 'import sys; sys.exit(0 if sys.version_info < (3, 15) else 1)'; then
        if [[ -z "${PYTHON:-}" ]]; then
            echo "ColorBench's libraries are not yet available for $("$python" --version 2>&1)." >&2
            echo "Install Python 3.14 (for example: sudo dnf install python3.14) and run this installer again." >&2
            exit 1
        fi
        echo "Warning: the libraries may not install with $("$python" --version 2>&1); 3.14 is the tested version." >&2
    fi
    venv="$project_dir/.venv"
    # An environment left half-built by a failed run with another Python version is built again.
    version_of='import sys; print("%d.%d" % sys.version_info[:2])'
    if [[ -x "$venv/bin/python" && "$("$venv/bin/python" -c "$version_of")" != "$("$python" -c "$version_of")" ]] \
            && ! "$venv/bin/python" -c 'import PySide6, numpy, scipy, PIL, reportlab, colour, mixbox' >/dev/null 2>&1; then
        echo "Rebuilding the unfinished Python environment in $venv ..."
        "$python" -m venv --clear "$venv"
    fi
    if [[ ! -x "$venv/bin/python" ]]; then
        echo "Creating the Python environment in $venv ..."
        "$python" -m venv "$venv"
    fi
    echo "Installing the libraries ColorBench needs ..."
    "$venv/bin/python" -m pip install --upgrade pip >/dev/null
    "$venv/bin/python" -m pip install -r "$project_dir/requirements.txt"
fi

chmod +x "$project_dir/run-colorbench.sh"
"$project_dir/run-colorbench.sh" --check

if [[ $do_desktop -eq 1 ]]; then
    mkdir -p "$apps_dir" "$icons_dir"
    cp "$project_dir/static/img/colorbench-mark.svg" "$icons_dir/$desktop_id.svg"
    sed -e "s|@PROJECT@|$project_dir|g" -e "s|@NAME@|$name|g" -e "s|@ICON@|$desktop_id|g" \
        "$project_dir/packaging/linux/colorbench.desktop.in" > "$apps_dir/$desktop_id.desktop"
    chmod 644 "$apps_dir/$desktop_id.desktop"
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$apps_dir" 2>/dev/null || true
    echo "Added \"$name\" to the applications menu ($apps_dir/$desktop_id.desktop)."
fi

echo "Done. Start ColorBench from the menu, or with: $project_dir/run-colorbench.sh"
