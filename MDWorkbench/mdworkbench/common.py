import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path.home() / "process/MDWorkbench"


def sha(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, obj):
    path = Path(path)
    content = json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
        stream.write(content)
        tmp = Path(stream.name)
    os.replace(tmp, path)


def fresh(label):
    DATA.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=label + "-", dir=DATA))
    save(
        folder / "origin.json",
        {
            "kind": label,
            "project": os.path.relpath(ROOT, folder),
            "index": "../reverse-index.json",
        },
    )
    from .index import refresh

    refresh()
    return folder


def run(args, folder, log, stdin=None, stdin_file=None):
    with (folder / log).open("x") as stream:
        stream.write(json.dumps(list(map(str, args))) + "\n")
        stream.flush()
        result = subprocess.run(
            args,
            check=False,
            cwd=folder,
            input=stdin,
            stdin=stdin_file,
            text=True,
            stdout=stream,
            stderr=subprocess.STDOUT,
            env={**os.environ, "GMX_MAXBACKUP": "-1", "OMP_NUM_THREADS": "1"},
        )
    if result.returncode:
        raise RuntimeError(f"执行失败 {folder / log}")
    return (folder / log).read_text(errors="replace")
