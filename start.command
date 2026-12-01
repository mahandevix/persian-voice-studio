#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -f .venv-web/.studio-ready ] || [ ! -x .venv-web/bin/python ]; then exec ./setup.command; fi
exec .venv-web/bin/python scripts/launcher.py start
