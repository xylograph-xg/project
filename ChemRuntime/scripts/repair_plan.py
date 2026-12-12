"""Print explicit lock entries whose package metadata or installed files are missing."""

import json
import sys
from pathlib import Path

prefix, lock = map(Path, sys.argv[1:])
valid = set()
for meta in (prefix / "conda-meta").glob("*.json"):
    package = json.loads(meta.read_text())
    if all((prefix / f).exists() for f in package["files"] if not f.endswith(".pyc")):
        valid.add(package["url"] + "#" + package["md5"])
missing = [
    line
    for line in lock.read_text().splitlines()
    if line.startswith("https://") and line not in valid
]
if missing:
    print("@EXPLICIT", *missing, sep="\n")
