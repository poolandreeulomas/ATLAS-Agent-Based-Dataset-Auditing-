#!/usr/bin/env bash
# One-command launcher for ATLAS on macOS and Linux.
# Usage: ./run.sh [--tui | --classic | --batch] [--reset-key] [--reinstall]

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 >/dev/null 2>&1; then
    exec python3 "${SCRIPT_DIR}/run.py" "$@"
elif command -v python >/dev/null 2>&1; then
    exec python "${SCRIPT_DIR}/run.py" "$@"
else
    echo "Error: Python 3.10+ is required. Install it from https://www.python.org/downloads/" >&2
    exit 1
fi
