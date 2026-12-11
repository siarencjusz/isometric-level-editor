#!/usr/bin/env bash
# Start the level editor and open it in a browser.
#
#   ./start.sh                                   # example assets and levels
#   ./start.sh --assets ../game/game/levels --levels ../game/game/levels
#   ./start.sh --port 8080
#
# Any arguments are passed to editor/server.py (see: ./start.sh --help).
# Set PYTHON to use a specific interpreter.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-python3}"

if ! command -v "$PY" >/dev/null 2>&1; then
    echo "error: $PY not found (set PYTHON=/path/to/python3)" >&2
    exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "error: Python 3.10+ required, found $("$PY" --version 2>&1)" >&2
    exit 1
fi

exec "$PY" "$HERE/editor/server.py" --open "$@"
