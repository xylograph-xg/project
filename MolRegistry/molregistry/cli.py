import argparse
import json
import os
import sqlite3
import subprocess
from pathlib import Path

from .conform import generate
from .ingest import add_property, ingest
from .runtime import job, receive, refine
from .seed import seed
from .store import Registry, encode


def parser():
    p = argparse.ArgumentParser(description="OLED 分子结构与来源登记")
    p.add_argument(
        "--root",
        type=Path,
        default=Path(
            os.environ.get("MOLREGISTRY_DATA", Path.home() / "process/MolRegistry")
        ),
    )
    cmds = p.add_subparsers(dest="cmd", required=True)
    for name in ("init", "seed", "verify", "queue", "stats"):
        cmds.add_parser(name)
    sub = cmds.add_parser("import")
    sub.add_argument("file", type=Path)
    sub.add_argument("--format")
    sub.add_argument("--source")
    sub = cmds.add_parser("search")
    sub.add_argument("text", nargs="?", default="")
    sub = cmds.add_parser("show")
    sub.add_argument("id")
    sub = cmds.add_parser("md")
    sub.add_argument("id")
    sub.add_argument("sdf", type=Path)
    for arg in ("source", "method", "version"):
        sub.add_argument("--" + arg, required=True)
    sub = cmds.add_parser("property")
    sub.add_argument("id")
    sub.add_argument("json_file", type=Path)
    sub.add_argument("--source", required=True)
    sub.add_argument("--evidence", type=Path)
    sub = cmds.add_parser("review")
    sub.add_argument("issue", type=int)
    sub.add_argument("decision", choices=["accept", "reject"])
    sub.add_argument("--by", required=True)
    sub.add_argument("--reason", required=True)
    sub = cmds.add_parser("relate")
    sub.add_argument("first")
    sub.add_argument("second")
    sub.add_argument(
        "relation",
        choices=["protonation", "tautomer", "redox", "stereoisomer", "resolved_as"],
    )
    sub.add_argument("--source", required=True)
    sub = cmds.add_parser("state")
    sub.add_argument("id")
    sub.add_argument("label")
    sub.add_argument("--charge", required=True, type=int)
    sub.add_argument("--multiplicity", required=True, type=int)
    sub.add_argument("--source", required=True)
    sub = cmds.add_parser("conform")
    sub.add_argument("id")
    sub.add_argument("--charge", type=int)
    sub.add_argument("--multiplicity", type=int)
    sub.add_argument("--count", type=int, default=8)
    sub.add_argument("--seed", type=int, default=42)
    sub.add_argument("--rms", type=float, default=0.5)
    sub.add_argument("--iterations", type=int, default=500)
    sub.add_argument("--torsion-tolerance", type=float, default=0.15)
    sub = cmds.add_parser("job")
    sub.add_argument("conformer", type=int)
    sub.add_argument("engine", choices=["xtb", "crest"])
    sub.add_argument("--timeout", type=int, default=600)
    sub = cmds.add_parser("refine")
    sub.add_argument("conformer", type=int)
    sub.add_argument("engine", choices=["xtb", "crest"])
    sub.add_argument("--chem", default=os.environ.get("CHEM_CLI", "chem"))
    sub.add_argument("--timeout", type=int, default=600)
    sub = cmds.add_parser("receive")
    sub.add_argument("directory", type=Path)
    for name in ("backup", "restore"):
        sub = cmds.add_parser(name)
        sub.add_argument("new_directory", type=Path)
    return p


def rows(db, sql, *args):
    return [dict(r) for r in db.execute(sql, args)]


def resolve(db, ref):
    ids = db.execute(
        "SELECT molecule_id FROM molecules WHERE molecule_id=? UNION SELECT molecule_id FROM aliases WHERE name=?",
        (ref, ref),
    ).fetchall()
    if len(ids) != 1:
        raise ValueError("名称未找到或存在歧义，请用 search 查找 ID")
    return ids[0][0]


def decide(reg, a):
    db = reg.db
    r = db.execute(
        "SELECT * FROM review_records WHERE id=? AND status='OPEN'", (a.issue,)
    ).fetchone()
    if not r or not a.by.strip() or not a.reason.strip():
        raise ValueError("审核项已关闭、缺失或缺少审核说明")
    status = "CHECKED" if a.decision == "accept" else "REJECTED"
    subject = r["subject"]
    if subject.startswith("property/"):
        db.execute(
            "UPDATE properties SET status=? WHERE id=?",
            (status, int(subject.split("/")[1])),
        )
    elif subject.startswith("collection/"):
        db.execute(
            "UPDATE conformers SET status=? WHERE collection=?",
            (status, int(subject.split("/")[1])),
        )
    elif r["reason"] == "解析通过，结构来源待审核":
        db.execute(
            "UPDATE molecules SET status=?,confidence=?,version=version+1 WHERE molecule_id=?",
            (status, "reviewed", r["molecule_id"]),
        )
    elif (
        a.decision == "accept"
        and not db.execute(
            "SELECT graph_key FROM molecules WHERE molecule_id=?", (r["molecule_id"],)
        ).fetchone()[0]
    ):
        raise ValueError("缺少可核验结构，需另行导入并以 resolved_as 关联")
    db.execute(
        "UPDATE review_records SET status=?,decision=?,reviewer=?,decided=CURRENT_TIMESTAMP WHERE id=?",
        (status, a.reason, a.by, a.issue),
    )
    return dict(issue=a.issue, status=status)


def dispatch(reg, a):
    db = reg.db
    if a.cmd == "init":
        return dict(schema=db.execute("PRAGMA user_version").fetchone()[0])
    if a.cmd == "verify":
        reg.verify()
        return dict(integrity="ok")
    if a.cmd in ("backup", "restore"):
        return reg.snapshot(a.new_directory)
    if a.cmd == "seed":
        return seed(reg)
    if a.cmd == "import":
        return ingest(reg, a.file, a.source, a.format)
    if a.cmd == "queue":
        return rows(db, "SELECT * FROM review_records WHERE status='OPEN' ORDER BY id")
    if a.cmd == "stats":
        return {
            t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in (
                "molecules",
                "structures",
                "properties",
                "sources",
                "geometries",
                "conformers",
                "calculation_records",
            )
        } | dict(
            open_reviews=db.execute(
                "SELECT count(*) FROM review_records WHERE status='OPEN'"
            ).fetchone()[0]
        )
    if a.cmd == "search":
        return rows(
            db,
            """SELECT DISTINCT m.molecule_id,m.name,m.formula,m.inchikey,m.status FROM molecules m
            JOIN aliases a USING(molecule_id) WHERE a.name LIKE ? OR m.inchikey=? OR m.molecule_id=? ORDER BY m.name""",
            "%" + a.text + "%",
            a.text,
            a.text,
        )
    if a.cmd == "review":
        return decide(reg, a)
    if a.cmd == "job":
        return job(reg, a.conformer, a.engine, a.timeout)
    if a.cmd == "refine":
        return refine(reg, a.conformer, a.engine, a.timeout, a.chem)
    if a.cmd == "receive":
        return receive(reg, a.directory)
    if a.cmd == "relate":
        first, second = resolve(db, a.first), resolve(db, a.second)
        src = reg.source(
            a.source, reg.put(encode([first, second, a.relation]).encode())
        )
        db.execute(
            "INSERT OR IGNORE INTO relations VALUES(?,?,?,?)",
            (first, second, a.relation, src),
        )
        return [first, a.relation, second]
    mid = resolve(db, a.id)
    if a.cmd == "show":
        result = dict(
            db.execute("SELECT * FROM molecules WHERE molecule_id=?", (mid,)).fetchone()
        )
        for t in (
            "classes",
            "aliases",
            "structures",
            "geometries",
            "states",
            "calculation_records",
            "review_records",
        ):
            result[t] = rows(db, f"SELECT * FROM {t} WHERE molecule_id=?", mid)
        result["properties"] = rows(
            db,
            "SELECT p.*,c.details,s.locator AS citation FROM properties p JOIN conditions c ON c.id=p.condition_id JOIN sources s ON s.id=p.source WHERE molecule_id=?",
            mid,
        )
        result["conformers"] = rows(
            db,
            "SELECT c.* FROM conformers c JOIN geometries g ON g.id=c.geometry WHERE g.molecule_id=?",
            mid,
        )
        result["relations"] = rows(
            db, "SELECT * FROM relations WHERE first_id=? OR second_id=?", mid, mid
        )
        result["structure_sources"] = rows(
            db,
            "SELECT DISTINCT s.*,f.path FROM structures t JOIN sources s ON s.id=t.source JOIN files f ON f.sha256=s.file_hash WHERE molecule_id=?",
            mid,
        )
        return result
    if a.cmd == "conform":
        return generate(
            reg,
            mid,
            a.charge,
            a.multiplicity,
            a.count,
            a.seed,
            a.rms,
            a.iterations,
            a.torsion_tolerance,
        )
    if a.cmd == "md":
        from .trajectory import import_md

        return import_md(reg, mid, a.sdf, a.source, a.method, a.version)
    if a.cmd == "property":
        payload = a.json_file.read_bytes()
        digest = reg.put(payload)
        if a.evidence:
            with a.evidence.open("rb") as f:
                digest = reg.put_stream(f)
        src = reg.source(a.source, digest)
        db.execute(
            "INSERT OR IGNORE INTO property_inputs VALUES(?,?)", (src, reg.put(payload))
        )
        data = json.loads(payload)
        for row in data if isinstance(data, list) else [data]:
            add_property(reg, mid, src, row)
        return dict(source=src)
    if a.cmd == "state":
        m = db.execute(
            "SELECT formal_charge,elements FROM molecules WHERE molecule_id=?", (mid,)
        ).fetchone()
        if a.charge != m[0] or a.multiplicity < 1:
            raise ValueError("电荷改变请登记独立分子图并关联")
        from rdkit import Chem

        ne = (
            sum(
                Chem.GetPeriodicTable().GetAtomicNumber(k) * n
                for k, n in json.loads(m[1]).items()
            )
            - a.charge
        )
        if ne < a.multiplicity - 1 or (ne - a.multiplicity + 1) % 2:
            raise ValueError("电子数与多重度不符")
        src = reg.source(
            a.source, reg.put(encode([mid, a.label, a.charge, a.multiplicity]).encode())
        )
        db.execute(
            "INSERT OR IGNORE INTO states(molecule_id,label,charge,multiplicity,source) VALUES(?,?,?,?,?)",
            (mid, a.label, a.charge, a.multiplicity, src),
        )
        return dict(molecule_id=mid, label=a.label)


def main():
    p = parser()
    a = p.parse_args()
    if (
        a.cmd not in ("init", "seed", "import")
        and not (a.root / "registry.sqlite").is_file()
    ):
        p.exit(2, "未找到指定数据库\n")
    try:
        reg = Registry(a.root)
        with reg.db:
            if a.cmd not in (
                "backup",
                "restore",
                "show",
                "search",
                "stats",
                "verify",
                "queue",
                "job",
            ):
                reg.db.execute("BEGIN IMMEDIATE")
            result = dispatch(reg, a)
        reg.db.close()
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        if isinstance(result, dict) and result.get("status") in (
            "FAILED",
            "BLOCKED",
            "CANCELLED",
            "PAUSED",
            "UNSUPPORTED",
            "PARTIAL",
        ):
            raise SystemExit(3)
    except (
        ValueError,
        OSError,
        RuntimeError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
        sqlite3.Error,
    ) as err:
        p.exit(2, str(err) + "\n")


if __name__ == "__main__":
    main()
