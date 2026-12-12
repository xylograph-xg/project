"""Reconcile historical paths without moving source evidence. Run on the registered batch."""
import argparse
import os
from pathlib import Path

import research_control as ctrl
from science_gate import MODULES, refresh_graph

# Physical topic crosswalk; multiple entries are possible. Membership never implies a proof.
FAMILIES = {
    "A": "3 4 7 8 10 11 12 14 17 18 19 26 33 35 42 43 45 49 56 63 64 65 68 69 74 83 85 89 92 95 96 100 106",
    "B": "2 9 13 15 16 20 21 22 24 27 28 29 30 34 39 44 46 53 60 62 68 70 80 84 87 90",
    "C": "6 25 31 43 52 54 67 72 77 104",
    "D": "1 14 23 32 37 40 41 48 50 55 58 59 73 75 78 79 88 94 98 99 103",
    "E": "4 5 36 38 47 51 57 61 66 71 76 81 82 86 91 93 97 101 102 105",
}


def reconcile(batch, research, jobs):
    graph = refresh_graph(batch, jobs)["claims"]
    directory = research / "scratchpad_and_qa"
    def link(path):
        return os.path.relpath(path, directory)
    def existing(path):
        return path.is_file() and path.stat().st_size > 0
    rows = []
    topics_by_id = {}
    for job in sorted(jobs, key=lambda j: int(j["id"].split()[-1])):
        n = int(job["id"].split()[-1])
        work = batch / job["workdir"] if job.get("workdir") else None
        result = batch / job["result"]
        stages = []
        if work:
            stages = [p for p in [work / result.name, work / "progress.md",
                                  *sorted(work.glob("hourly-*.md"))] if existing(p)]
        topics = [k for k, v in FAMILIES.items() if str(n) in v.split()]
        if not topics:
            topics = sorted({t for k in job.get("depends_on", []) for t in topics_by_id.get(k, [])})
        topics_by_id[job["id"]] = topics
        rows.append(dict(id=job["id"], title=job["title"], result=link(result) if existing(result) else None,
                         delivery=ctrl.accepted(batch, job), stages=[link(p) for p in stages],
                         science=graph.get(job["id"]), parents=job.get("depends_on", []),
                         topics=topics))
    ctrl.save(directory / "历史证据.json", rows)
    theory = research / "axioms_and_theorems"
    rel = lambda path: os.path.relpath(path, theory)
    modules = [f"- [{k}](<{rel(path)}>)" for k, path in MODULES.items()]
    claims = [f"- **{k}**　{v['claim']} {v['scope']} "
              f"[独立裁决](<{rel(batch / 'science-reviews' / k.replace(' ', '-') / 'review.json')}>)"
              for k, v in graph.items()]
    summary = "# OLED 基础引理与已核准命题\n\n## 有显式证明的基础引理\n\n" + "\n".join(modules)
    summary += "\n\n## 已有任务中通过独立证书的命题\n\n" + "\n".join(claims) + "\n"
    ctrl.atomic(theory / "索引.md", summary.encode())
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("research", type=Path)
    args = parser.parse_args()
    from drain import register
    with register(args.batch) as jobs:
        rows = reconcile(args.batch, args.research, jobs)
    print(dict(registered=len(rows), reports=sum(bool(r["result"]) for r in rows),
               deliveries=sum(r["delivery"] for r in rows), claims=sum(bool(r["science"]) for r in rows),
               only_stages=sum(not r["result"] and bool(r["stages"]) for r in rows)))
