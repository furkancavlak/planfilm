#!/bin/sh
# PlanFilm setup for macOS and Linux: picks a Python 3.11+ and runs install.py.
cd "$(dirname "$0")" || exit 1
for py in python3.13 python3.12 python3.11 python3 python; do
  if command -v "$py" >/dev/null 2>&1 &&
    "$py" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
    exec "$py" install.py "$@"
  fi
done
echo "PlanFilm needs Python 3.11 or newer; none of python3.13, python3.12, python3.11, python3, python is new enough." >&2
exit 1
