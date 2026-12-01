#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -x .venv-web/bin/python ]; then echo "Run setup first."; exit 1; fi
exec .venv-web/bin/python scripts/launcher.py stop
