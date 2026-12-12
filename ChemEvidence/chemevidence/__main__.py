"""Command line for local evidence curation."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

from .core import Library, compare, validate
from .exchange import export_record, receive
from .spec import ROOT, SPECS


def read(path):
    return json.loads(Path(path).read_text())


def parser():
    p = argparse.ArgumentParser(description="ChemEvidence 方法证据库")
    p.add_argument("--data", help="运行库目录")
    sub = p.add_subparsers(dest="cmd", required=True)
    commands = {
        "extract": ["source_id"],
        "receive": ["platform", "path"],
        "export-record": ["id", "path"],
        "doctor": (),
        "asset": ["path"],
        "source": ["metadata", "pdf"],
        "import-card": ["path"],
        "show": ["id"],
        "assess": ["id"],
        "review": ["id", "revision", "decision", "reviewer", "reason"],
        "diff": ["id", "v1", "v2"],
        "compare": ["left", "right", "property"],
        "query": [],
        "queue": [],
        "report": [],
        "export": ["id"],
        "validate": ["kind", "path"],
        "benchmark": ["path"],
        "benchmarks": [],
        "result": ["id", "path"],
        "history": ["id"],
        "runs": ["id"],
    }
    for name, args in commands.items():
        q = sub.add_parser(name)
        for a in args:
            q.add_argument(a, type=int if a in ("revision", "v1", "v2") else str)
        if name == "import-card":
            q.add_argument("--base", type=int, default=0)
        if name == "extract":
            q.add_argument("--max-turns", type=int, default=0)
            q.add_argument("--dispatch", action="store_true")
        if name == "export":
            q.add_argument("--production", action="store_true")
        if name == "show":
            q.add_argument("--revision", type=int)
        if name == "query":
            q.add_argument("--text", default="")
            q.add_argument("--category")
    return p


def dispatch(db, a):
    cmd = a.cmd
    if cmd == "receive":
        return receive(db, a.platform, a.path)
    if cmd == "export-record":
        return export_record(db, a.id, a.path)
    if cmd == "extract":
        from .extract import extract

        return extract(db, a.source_id, a.max_turns, a.dispatch)
    if cmd == "doctor":
        for k, s in SPECS.items():
            Draft202012Validator.check_schema(s)
            if read(ROOT / "schemas" / f"{k}-1.0.json") != s:
                raise ValueError("Schema 版本漂移")
        if db.db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("SQLite 校验失败")
        return dict(database=str(db.root), schema="1.0", sqlite="ok")
    if cmd == "validate":
        validate(a.kind, read(a.path))
        if a.kind == "card":
            db.check(read(a.path))
        return "ok"
    if cmd == "asset":
        return db.asset(a.path)
    if cmd == "source":
        db.source(read(a.metadata), a.pdf)
        return "ok"
    if cmd == "import-card":
        return db.save(read(a.path), a.base)
    if cmd == "show":
        return db.latest(a.id, a.revision)[1]
    if cmd == "diff":
        return db.diff(a.id, a.v1, a.v2)
    if cmd == "assess":
        rev, c = db.latest(a.id)
        return db.assessment(c, rev)
    if cmd == "review":
        db.review(a.id, a.revision, a.decision, a.reviewer, a.reason)
        return "ok"
    if cmd == "export":
        return db.package(a.id, a.production)
    if cmd == "history":
        return dict(
            revisions=[
                r[0]
                for r in db.db.execute(
                    "SELECT rev FROM cards WHERE id=? ORDER BY rev", (a.id,)
                )
            ],
            reviews=[
                dict(zip(("revision", "sequence", "decision", "reviewer", "reason"), r))
                for r in db.db.execute(
                    "SELECT rev,seq,decision,reviewer,reason FROM reviews WHERE id=? ORDER BY seq",
                    (a.id,),
                )
            ],
        )
    if cmd == "compare":
        return compare(db.latest(a.left)[1], db.latest(a.right)[1], a.property)
    if cmd == "benchmark":
        db.benchmark(read(a.path))
        return "ok"
    if cmd == "benchmarks":
        return [
            json.loads(r[0])
            for r in db.db.execute("SELECT body FROM benchmarks ORDER BY id")
        ]
    if cmd == "result":
        return db.run(a.id, read(a.path))
    if cmd == "runs":
        return [
            json.loads(r[0])
            for r in db.db.execute(
                "SELECT body FROM runs WHERE benchmark=? ORDER BY seq", (a.id,)
            )
        ]
    rows = []
    for (key,) in db.db.execute("SELECT DISTINCT id FROM cards ORDER BY id"):
        rev, c = db.latest(key)
        if cmd == "query" and (
            a.text.casefold() not in json.dumps(c, ensure_ascii=False).casefold()
            or a.category
            and a.category != c["method_category"]
        ):
            continue
        assessment = db.assessment(c, rev)
        if cmd == "queue" and assessment["approval"] != "pending":
            continue
        row = dict(
            method_id=key, revision=rev, title=c["title"], status=assessment["status"]
        )
        if cmd == "report":
            row["assessment"] = assessment
        rows.append(row)
    return rows


def main():
    args = parser().parse_args()
    try:
        result = dispatch(Library(args.data), args)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, ValidationError, KeyError, OSError, sqlite3.Error) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
