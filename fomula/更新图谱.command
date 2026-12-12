#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 build.py
open "$(python3 -c 'from atlas_common import OUT; print(OUT / "index.html")')"
