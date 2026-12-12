"""Round-trip actual local receipts. Consumers' original files are read only."""

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chemevidence.core import Library
from chemevidence.exchange import export_record, receive


def main():
    process = Path.home() / "process"
    db = Library(
        Path(os.environ.get("CHEMEVIDENCE_DATA", process / "ChemEvidence")) / "demo"
    )
    sources = {
        "ChemRuntime": "ChemRuntime/reference-results.json",
        "MolRegistry": "MolRegistry/seed-receipt.json",
        "QuantumLab": "QuantumLab/tasks/*/*/report.json",
        "MDWorkbench": "MDWorkbench/spce-*/simulation.json",
    }
    rows = []
    for name, pattern in sources.items():
        files = sorted(process.glob(pattern))
        if not files:
            rows.append(dict(platform=name, status="未验证，缺少上游回执"))
            continue
        src = files[0]
        meta = receive(db, name, src)
        with TemporaryDirectory(dir=db.root) as temp:
            dest = Path(temp) / "returned.json"
            export_record(db, meta["sha256"], dest)
            if src.read_bytes() != dest.read_bytes():
                raise ValueError("回执往返不一致")
        rows.append(
            dict(
                platform=name,
                status="字节往返一致",
                sha256=meta["sha256"],
                source=os.path.relpath(src, db.root),
            )
        )
    (db.root / "platform-check.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
    )
    print(json.dumps(rows, ensure_ascii=False))


if __name__ == "__main__":
    main()
