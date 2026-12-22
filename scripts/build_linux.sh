#!/bin/sh
# Builds the engine and the plugin package on Linux x64.
# Usage: scripts/build_linux.sh   (set PYTHON to choose the interpreter)
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
"${PYTHON:-python3}" "$here/build_engine.py"
"${PYTHON:-python3}" "$here/package_plugin.py"
