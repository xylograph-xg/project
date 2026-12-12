"""Shared locations for module entry points and directly executed research scripts."""
import os
from pathlib import Path

if not __debug__:
    raise RuntimeError("Scientific checks require Python without -O or -OO")

ROOT = Path(__file__).resolve().parent


def configured(name, default, base=ROOT):
    return (base / Path(os.environ.get(name) or default).expanduser()).resolve()


PROCESS = configured("PROCESS_ROOT", Path.home() / "process")
RESEARCH = configured("REASONING_OUT", PROCESS / "reasoning") / "research"
ATLAS = configured("FOMULA_ROOT", "../fomula")
ATLAS_OUT = configured("FOMULA_OUT", PROCESS / "fomula", ATLAS)


def script_package(filename):
    """Restore the package context only for direct 'python path/to/file.py' launches."""
    import sys

    sys.path.insert(0, str(ROOT))
    return ".".join(Path(filename).resolve().parent.relative_to(ROOT).parts)
