#!/bin/bash
set -e
cd "$(dirname "$0")"
for candidate in python3.11 python3.12 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,12)))'; then
    exec "$candidate" scripts/launcher.py setup "$@"
  fi
done
echo "Vajin requires Python 3.11. Install it from https://www.python.org/downloads/ and reopen setup.command."
exit 1
