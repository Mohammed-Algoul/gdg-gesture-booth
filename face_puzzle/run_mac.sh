#!/usr/bin/env bash
# ==========================================================================
#  GDG Face Puzzle - launcher for macOS (and Linux)
#  1st run: creates .venv and installs requirements (needs internet ONCE).
#  Later runs: starts the game directly (works offline).
#  Run:  ./run_mac.sh          (or double-click after: chmod +x run_mac.sh)
#  Extra options are passed through, e.g.:  ./run_mac.sh --camera 1
# ==========================================================================
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
    echo "[setup] Looking for Python 3.10 - 3.13 ..."
    PYCMD=""
    for c in python3.12 python3.13 python3.11 python3.10 python3; do
        if command -v "$c" >/dev/null 2>&1 && \
           "$c" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)' 2>/dev/null; then
            PYCMD="$c"; break
        fi
    done
    if [ -z "$PYCMD" ]; then
        echo "[ERROR] Python 3.10 - 3.13 was not found."
        echo "        Install Python 3.12 from https://www.python.org/downloads/macos/ and run this again."
        exit 1
    fi
    echo "[setup] Using: $PYCMD ($("$PYCMD" --version))"
    "$PYCMD" -m venv .venv
fi

# Install / update packages only when requirements.txt changed since the last install.
if ! cmp -s requirements.txt .venv/installed-requirements.txt; then
    echo "[setup] Installing packages (first run only, a few minutes) ..."
    .venv/bin/python -m pip install --upgrade pip --disable-pip-version-check -q
    .venv/bin/python -m pip install -r requirements.txt --disable-pip-version-check
    cp requirements.txt .venv/installed-requirements.txt
fi

.venv/bin/python scripts/download_models.py >/dev/null 2>&1 || true   # only if models are missing
.venv/bin/python scripts/make_frame.py --auto                         # picks up assets/gdg_logo.png
echo "[run] Starting GDG Face Puzzle ...   (Q or Esc to quit)"
exec .venv/bin/python main.py "$@"
