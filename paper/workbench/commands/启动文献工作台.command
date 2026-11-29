#!/bin/zsh
set -eu
root="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
export PAPER_WORKSPACE_ROOT="$root"
export PYTHONPATH="$root/../tools/paper_workbench:$root/infrastructure/bootstrap:$root${PYTHONPATH:+:$PYTHONPATH}"
cd "$root"
exec "${PAPER_PYTHON:-$root/infrastructure/environments/web/bin/python}" -m workbench.workbench_service "$@"
