"""Export the public trial's bounded reading set from the pinned study snapshot."""
import gzip
import hashlib
import json
import os
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "../../process/fomula"
RUN = OUT / "research/theory-trial-01"
SNAPSHOT = "7f32897135752277f73711bc7e7d942c521e98af185f83c12b2ead6c2546440d"
# Indices in this specific snapshot, deliberately excluding unrelated transport equations.
SELECTION = {
    "bae121cc-acdf-4b56-9ae5-b152c3844ea6": range(5, 13),
    "4c047299-301d-4805-8eeb-46695faf2c2e": range(9),
    "16f7cd49-2d81-4e6a-a384-6da9cba4fc98": [*range(5, 17), 23],
    "31393ccd-0e02-4004-a475-73f3a4842563": range(2),
    "0a6a783f-ded0-46c6-b518-f48d8cfdf29a": range(1, 5),
    "06731113-bf91-49ee-8657-961ba3bc0a6a": range(5),
    "13d0514f-288d-41cc-882e-ad01de8f110b": [0, *range(3, 12)],
    "deb822d6-2ce1-40fb-b732-7caf42ddf317": [0],
}


def export():
    raw = gzip.decompress((OUT / "snapshots" / (SNAPSHOT + ".json.gz")).read_bytes())
    assert hashlib.sha256(raw).hexdigest() == SNAPSHOT
    data = json.loads(raw)
    family = {m: f["id"] for f in data["families"] for m in f["members"]}
    graph = data["knowledge"]
    wanted = {f"{paper}/{n}" for paper, indices in SELECTION.items() for n in indices}
    records = []
    papers = {}
    for row in data["rows"]:
        if row["id"] not in wanted:
            continue
        paper_id = row["paper"]
        paper = data["papers"][paper_id]
        if paper_id not in papers:
            pdf = OUT / paper["pdf"]
            assert hashlib.sha256(pdf.read_bytes()).hexdigest() == paper["sha"]
            papers[paper_id] = {**paper, "pdf": os.path.relpath(pdf, RUN),
                                "export": os.path.relpath(OUT / paper["export"], RUN)}
        fid = family[row["id"]]
        crop = OUT / row["crop"]
        assert crop.is_file()
        records.append({**row, "crop": os.path.relpath(crop, RUN), "family": fid,
                        "topic": graph["topic_of"].get(fid),
                        "methods": [k for k, ids in graph["method_of"].get(fid, {}).items() if row["id"] in ids]})
    assert {r["id"] for r in records} == wanted
    sample = random.Random(1128).sample([r["id"] for r in records], 10)
    return dict(snapshot=SNAPSHOT, papers=papers, records=records, page_audit_sample=sample)


if __name__ == "__main__":
    RUN.mkdir(parents=True, exist_ok=True)
    result = export()
    (RUN / "graph.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(len(result["papers"]), "papers,", len(result["records"]), "equations")
