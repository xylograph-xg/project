"""Freeze a research protocol, bind a decision to it, or verify local evidence."""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

FIELDS = {
    "protocol": ("question", "assumptions", "sources", "candidates", "test", "rule"),
    "decision": ("finding", "evidence", "limits", "decision", "lesson", "next"),
}


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_document(doc, stage):
    if not isinstance(doc, dict):
        raise ValueError("expected a JSON object")
    for key in FIELDS[stage]:
        value = doc.get(key)
        if not isinstance(value, (str, list, dict)) or not value or isinstance(value, str) and not value.strip():
            raise ValueError(f"missing content in {key}")


def inspect(run, stage):
    wrapper = json.loads((run / (stage + ".lock.json")).read_bytes())
    record = wrapper["record"]
    if record["stage"] != stage or wrapper["sha256"] != digest(encode(record)):
        raise ValueError(f"changed {stage} record")
    check_document(record["document"], stage)
    for name, expected in record["attachments"].items():
        if file_hash(run / name) != expected:
            raise ValueError(f"changed attachment: {name}")
    return wrapper


def publish(path, wrapper):
    # Link a complete temporary file atomically. Concurrent writers cannot overwrite a receipt.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write((json.dumps(wrapper, ensure_ascii=False, indent=2) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            try:
                os.link(temp, path)
            except FileExistsError:
                if json.loads(path.read_bytes()) != wrapper:
                    raise ValueError(f"conflicting {path.name}; use a new run directory")
        finally:
            temp.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("freeze", "record", "verify"):
        sub = commands.add_parser(name)
        sub.add_argument("run", type=Path)
        if name != "verify":
            sub.add_argument("document", type=Path)
            sub.add_argument("--attach", type=Path, action="append", default=[])
        if name == "record":
            sub.add_argument("--against", required=True, help="SHA-256 printed by freeze")
    args = parser.parse_args()
    run = args.run.resolve()
    if args.command == "verify":
        protocol = inspect(run, "protocol")
        summary = {"protocol": protocol["sha256"], "status": "frozen"}
        if (run / "decision.lock.json").exists():
            decision = inspect(run, "decision")
            if decision["record"]["against"] != protocol["sha256"]:
                raise ValueError("decision belongs to a different protocol")
            summary.update(decision=decision["sha256"], status="recorded")
        print(json.dumps(summary))
        return
    stage = "protocol" if args.command == "freeze" else "decision"
    doc = json.loads(args.document.read_bytes())
    check_document(doc, stage)
    files = {os.path.relpath(path.resolve(), run): file_hash(path) for path in args.attach}
    record = dict(stage=stage, document=doc, attachments=files)
    if stage == "decision":
        if args.against != inspect(run, "protocol")["sha256"]:
            raise ValueError("requested protocol does not match this run")
        record["against"] = args.against
    run.mkdir(parents=True, exist_ok=True)
    sha = digest(encode(record))
    publish(run / (stage + ".lock.json"), {"sha256": sha, "record": record})
    print(sha)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"record: {exc}")
