"""Shared paths and stable content identities for the offline atlas."""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def configured_path(name, default, root=ROOT):
    return root / Path(os.environ.get(name) or default).expanduser()


PROCESS = configured_path("PROCESS_ROOT", "../../process")
OUT = configured_path("FOMULA_OUT", PROCESS / "fomula")


def reasoning_path(path, root=ROOT):
    """Resolve historical sibling references against the configured checkout."""
    path = Path(path)
    if path.is_relative_to("../reasoning"):
        return configured_path("REASONING_ROOT", "../reasoning", root) / path.relative_to("../reasoning")
    return root / path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def fingerprint(value, *, ascii_only=False):
    # Family IDs encode tuples with ASCII escapes. Inference receipts use sorted UTF-8.
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=ascii_only).encode())
