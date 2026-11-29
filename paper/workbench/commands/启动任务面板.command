#!/bin/bash
set -e
PAPER_WORKSPACE_ROOT="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
export PAPER_WORKSPACE_ROOT
exec "$PAPER_WORKSPACE_ROOT/../tools/desktop_widget/desktop_widget/启动任务面板.command" "$@"
