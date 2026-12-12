"""Replay the three spacer stages as a single independently verifiable run."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import fcntl
import hashlib
import json
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from . import RUN

ARCHIVE = RUN.parent / "quench-spacer"
MODULE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources(folder):
    paths = [MODULE / name for name in ("__init__.py", "spacer_read.py", "spacer_models.py",
                                        "spacer_accessible.py", "spacer_replay.py")]
    paths.append(ARCHIVE / "Yang-PRX.pdf")
    return {os.path.relpath(p, folder): sha(p) for p in paths}


def fingerprint(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def verify(folder):
    record = json.loads((folder / "manifest.json").read_bytes())
    if folder.name != fingerprint(record):
        raise ValueError("重放清单与代次不符")
    for name, expected in {**record["inputs"], **record["outputs"]}.items():
        if sha(folder / name) != expected:
            raise ValueError(f"重放依赖或产物已改变：{name}")
    return record


def replay(root):
    from . import spacer_read, spacer_models, spacer_accessible

    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp)
        inputs = sources(stage)
        def save(name, data):
            (stage / name).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")

        save("markers.json", spacer_read.main(stage / "fig2d.png"))
        save("models.json", spacer_models.main(stage))
        save("accessible-fraction.json", spacer_accessible.main(stage))
        if inputs != sources(stage):
            raise ValueError("重放期间依赖发生变化")
        record = dict(inputs=inputs, outputs={p.name: sha(p) for p in stage.iterdir()},
                      command="python -m quenching_study.spacer_replay", python=sys.version,
                      packages={p: version(p) for p in ("numpy", "scipy", "PyMuPDF", "Pillow")})
        (stage / "manifest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2))
        generation = root / fingerprint(record)
        try:
            stage.rename(generation)
        except OSError:
            if not generation.is_dir():
                raise
            verify(generation)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        link = Path(temp) / "current"
        link.symlink_to(generation.name)
        os.replace(link, root / "current")
    return generation


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="核对当前重放的代码、输入和产物")
    if parser.parse_args().verify:
        folder = (ARCHIVE / "replays/current").resolve(strict=True)
        verify(folder)
    else:
        root = ARCHIVE / "replays"
        root.mkdir(exist_ok=True)
        with (root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            folder = replay(root)
    print(folder)
