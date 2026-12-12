"""Rebuild the curated selection in a dedicated, resumable database."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chemevidence.core import Library, compare


def read(p):
    return json.loads(p.read_text())


def build(db, library, preserve=False):
    seed = ROOT / "seed"
    manifest = read(seed / "sources.json")
    for entry in manifest:
        s = entry["metadata"]
        if not (db.assets / s["pdf_hash"]).exists():
            db.source(s, library / entry["library_path"])
        else:
            db.source(s, db.assets / s["pdf_hash"])
    report = []
    for key in sorted({e["metadata"]["paper_id"] for e in manifest}):
        c = read(seed / (key + ".json"))
        if (
            preserve
            and db.db.execute("SELECT 1 FROM cards WHERE id=?", (key,)).fetchone()
        ):
            if db.latest(key, 1)[1] != c:
                raise ValueError("同名方法的首版与种子不同 " + key)
            rev, c = db.latest(key)
        else:
            rev = db.save(c)
        if preserve:
            continue
        pack = db.package(key)
        report.append(
            dict(
                method_id=key,
                doi=c["doi"],
                revision=rev,
                category=c["method_category"],
                evidence_items=len(c["evidence"]),
                consumer=pack["consumer"],
                assessment=pack["assessment"],
            )
        )
        (db.root / (key + "-candidate.json")).write_text(
            json.dumps(pack, ensure_ascii=False, indent=2) + "\n"
        )
    db.benchmark(read(seed / "benchmark-aizawa.json"))
    if preserve:
        return report
    (db.root / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )
    return report


if __name__ == "__main__":
    root = (
        Path(os.environ.get("CHEMEVIDENCE_DATA", Path.home() / "process/ChemEvidence"))
        / "demo"
    )
    if sys.argv[1:] == ["--seed-library"]:
        build(
            Library(),
            Path(os.environ.get("CHEMEVIDENCE_LIBRARY", Path.home() / "data/文献库")),
            preserve=True,
        )
        print("已登记五篇初始文献及冻结算例")
        sys.exit(0)
    db = Library(root)
    results = build(
        db, Path(os.environ.get("CHEMEVIDENCE_LIBRARY", Path.home() / "data/文献库"))
    )
    print(
        json.dumps(
            dict(
                methods=len(results),
                evidence_items=sum(x["evidence_items"] for x in results),
                production_allowed=sum(
                    x["assessment"]["production_allowed"] for x in results
                ),
                report=str(root / "report.json"),
                comparison=compare(
                    db.latest("aizawa-adc")[1], db.latest("ehrmaier-adc")[1], "ΔEST"
                )["status"],
            ),
            ensure_ascii=False,
        )
    )
