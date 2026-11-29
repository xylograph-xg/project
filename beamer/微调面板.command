#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec "${YANYUAN_PYTHON:-$HOME/venv/bin/python}" panel/server.py "$@"
