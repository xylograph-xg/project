#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 build.py
open ../../process/fomula/index.html
