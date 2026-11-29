"""Resolve component imports against this checkout before installed checkout paths."""
import json
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
workspace = json.loads((root / "workspace.json").read_text())
parents = [str(root)]
for component in workspace["projects"].values():
    parent = str((root / component["path"]).resolve().parent)
    if parent not in parents:
        parents.append(parent)
sys.path[:] = parents + [item for item in sys.path if item not in parents]
if not sys.pycache_prefix:
    sys.pycache_prefix = str(Path.home() / "process/paper/bytecode")
