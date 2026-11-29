#!/bin/bash
set -e
TOOL_SOURCE="$(cd -- "$(dirname -- "$0")" && pwd)"
TASK_ROOT="$(cd -- "${PAPER_WORKSPACE_ROOT:-$TOOL_SOURCE/../../../paper}" && pwd)"
test -f "$TASK_ROOT/workspace.json"
BUILD_DIR="$TASK_ROOT/workbench/desktop_widget/build"
if [ ! -d "$BUILD_DIR" ]; then
  BUILD_DIR="$HOME/process/paper/workbench/desktop_widget/build"
fi
TASK_APP="$BUILD_DIR/任务状态.app"
TASK_SOURCE="$TOOL_SOURCE/TaskPanel.swift"
if [ ! -x "$TASK_APP/Contents/MacOS/TaskPanel" ] || [ "$TASK_SOURCE" -nt "$TASK_APP/Contents/MacOS/TaskPanel" ]; then
  mkdir -p "$TASK_APP/Contents/MacOS" "$BUILD_DIR/module-cache"
  swiftc -O -module-cache-path "$BUILD_DIR/module-cache" "$TASK_SOURCE" -o "$TASK_APP/Contents/MacOS/TaskPanel"
  /usr/bin/python3 - "$TASK_ROOT" "$TASK_APP" <<'PY'
import plistlib,sys
from pathlib import Path
root,app=sys.argv[1:]
with (Path(app)/'Contents/Info.plist').open('wb') as f:
    plistlib.dump(dict(CFBundleExecutable='TaskPanel',CFBundlePackageType='APPL',CFBundleIdentifier='local.paper.task-status',CFBundleName='任务状态',CFBundleVersion='1',CFBundleShortVersionString='1.0',LSUIElement=True,NSHighResolutionCapable=True,TaskProjectRoot=root,TaskPython=str(Path(root) / 'infrastructure/environments/web/bin/python')),f)
PY
  codesign --force --sign - "$TASK_APP"
  /usr/bin/python3 - "$TASK_APP/Contents/MacOS/TaskPanel" <<'PY'
import os,signal,subprocess,sys
for line in subprocess.check_output(['ps','-axo','pid=,command='],text=True).splitlines():
    parts=line.strip().split(None,1)
    if len(parts)==2 and os.path.realpath(parts[1])==os.path.realpath(sys.argv[1]):
        try:os.kill(int(parts[0]),signal.SIGTERM)
        except ProcessLookupError:pass
PY
fi
open "$TASK_APP"
