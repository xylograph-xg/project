"""Synthetic fixture. Never part of model context or production review."""

import json
from contextlib import closing
from fractions import Fraction
from functools import partial

from .physics import FOLLOW, TEXT, UNITS, require
from .queue import atomic, claim, connect, dump, enqueue, finish, recover, worker
from .review import install, lookup_graph, review, rollback
from .sources import ROOT, freeze, save


def run():
    home = ROOT / "calibration"
    with closing(connect(home)) as db, worker(home):
        recover(db)
        lookup = partial(lookup_graph, db, attached=True)
        if (home / "receipt.json").exists():
            return json.loads((home / "receipt.json").read_bytes())
        src = freeze(home)
        summary = {"origin": "人工校准，非研究成果", "snapshot": src["snapshot"]}
        for kind in ("opposite", "material"):
            key = enqueue(db, "flat", src["evidence"], "fixture-" + kind)
            current = db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()[0]
            if current == "queued":
                require(claim(db, src, 0, key)[0] == key, "校准任务顺序错误")
                x = {"E": [2000, 2100, 2200], "k": [1, 5, 2], "n": [1] * 3, "q": [50] * 3, "D": [100] * 3}
                c = dict(
                    result="candidate",
                    question=key,
                    assumptions="pulse-v1",
                    definitions=UNITS,
                    source_ids=[s["record"] for s in src["sources"]],
                    example=x,
                    kind=kind,
                    **{field: "人工校准 " + kind for field in TEXT},
                )
                with atomic(db):
                    db.execute(
                        "UPDATE jobs SET answer=?,state='received' WHERE id=?",
                        (dump({"content": dump(c), "finish": "stop"}), key),
                    )
                finish(db, key)
            checks = json.loads(
                db.execute("SELECT checks FROM candidates WHERE id=?", (key,)).fetchone()[0]
            )
            require(
                checks["exact"] == ["-100/3", "75/8"]
                and all(
                    abs(float(Fraction(a)) - b) < 0.001 for a, b in zip(checks["exact"], checks["forward"])
                ),
                "校准失败",
            )
            positive = kind == "opposite"
            if not db.execute("SELECT 1 FROM trusted.reviews WHERE id=?", (key,)).fetchone():
                review(
                    db,
                    home,
                    key,
                    {
                        "decision": "approve" if positive else "reject",
                        "layer": "derived" if positive else "none",
                        "next": FOLLOW,
                        "reason": "仅限构造的初始时刻" if positive else "无转移模型无法证明真实材料迁移",
                    },
                )
            summary[kind] = {"id": key, "checks": checks}
            if positive:
                if db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()[0] != "rolled_back":
                    existing = lookup()
                    record = existing[0] if existing else install(db, home, key, src, True)["record"]
                    require(install(db, home, key, src, True)["action"] == "unchanged", "重复导入")
                    require(
                        len(lookup(record["id"])) == 1
                        and all(lookup(s["record"])[0]["id"] == record["id"] for s in src["sources"]),
                        "双向查询失败",
                    )
                    rollback(db, key, True)
                require(
                    not lookup() and not db.execute("SELECT 1 FROM graph.edges").fetchone(), "撤销失败"
                )
                summary["graph"] = f"1 node, {len(src['sources'])} edges, reimport unchanged, rollback 0/0"
        summary["next"] = FOLLOW
        save(home / "receipt.json", dump(summary).encode())
        return summary
