#!/usr/bin/env bash
# Restore Pustakam from a backup, then run the installer (Linux). See PustakamRestore.py.
# All options are passed on:  ./PustakamRestore.sh --help
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY=""
for cand in python3.14 python3.13 python3.12 python3.11 python3.10 python3.9 python3.8 python3; do
    if command -v "$cand" >/dev/null 2>&1 &&
       "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
        PY="$cand"; break
    fi
done
if [ -z "$PY" ]; then
    echo "ERROR: Python 3.8 or newer is required." >&2
    exit 1
fi
exec "$PY" "$HERE/PustakamRestore.py" "$@"
