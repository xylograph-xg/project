#!/bin/sh
set -eu
infra=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
paper=$(dirname "$infra")
tools=$(dirname "$paper")/tools
python=${PAPER_FORMULA_PYTHON:-"$infra/environments/web/bin/python"}
venv=$(dirname "$(dirname "$python")")
site=$("$python" -BS -c 'import sys; print("lib/python%d.%d/site-packages" % sys.version_info[:2])')
export PAPER_WORKSPACE_ROOT="$paper"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$tools/oled-formulas:$tools/codex_web_client:$tools/read:$infra:$paper:$venv/$site"
cd "$paper"
exec "$python" -BS -m oled_formulas "$@"
