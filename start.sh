#!/usr/bin/env bash
# Starts the app on macOS and Linux. Runs the setup first if needed.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || ./setup.sh
exec .venv/bin/python main.py
