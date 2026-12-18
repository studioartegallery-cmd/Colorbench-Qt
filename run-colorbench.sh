#!/usr/bin/env bash
# rev 2.0
# Starts ColorBench (the Qt desktop application).
#
#   ./run-colorbench.sh            start ColorBench (a second start just raises the open window)
#   ./run-colorbench.sh --stop     ask the running ColorBench to close itself
#   ./run-colorbench.sh --check    check the environment and exit
#
# Python comes from the project's own environment (.venv, or .venv-fedora), falling back to python3 on the PATH.
# The Admin page is shown unless COLORBENCH_DEBUG=0 is set. The library lives in ~/.local/share/colorbench
# (COLORBENCH_DATA chooses another folder).
set -euo pipefail

# Follow symlinks so a launcher linked into ~/.local/bin still finds the project.
source_path="${BASH_SOURCE[0]}"
while [[ -L "$source_path" ]]; do
    link_dir="$(cd -P -- "$(dirname -- "$source_path")" && pwd)"
    source_path="$(readlink -- "$source_path")"
    [[ "$source_path" != /* ]] && source_path="$link_dir/$source_path"
done
project_dir="$(cd -P -- "$(dirname -- "$source_path")" && pwd)"

python_bin=""
for candidate in "$project_dir/.venv/bin/python" "$project_dir/.venv-fedora/bin/python"; do
    if [[ -x "$candidate" ]]; then python_bin="$candidate"; break; fi
done
if [[ -z "$python_bin" ]]; then
    python_bin="$(command -v python3 || true)"
fi
if [[ -z "$python_bin" ]]; then
    echo "ColorBench needs Python 3. Run packaging/linux/install.sh first." >&2
    exit 1
fi

export COLORBENCH_DEBUG="${COLORBENCH_DEBUG:-1}"
cd "$project_dir"

if [[ "${1:-}" == "--check" ]]; then
    exec "$python_bin" -c '
import sys
missing = []
for name in ("PySide6", "numpy", "scipy", "PIL", "reportlab", "colour", "mixbox"):
    try:
        __import__(name)
    except ImportError:
        missing.append(name)
if missing:
    print("ColorBench is missing: " + ", ".join(missing) + " -- run packaging/linux/install.sh", file=sys.stderr)
    sys.exit(1)
from colorbench.core import paths, version
print(f"ColorBench {version.APP_VERSION} environment OK; library folder: {paths.data_root()}; Admin page: {version.DEBUG_MODE}")
'
fi

exec "$python_bin" -m colorbench.qt "$@"
