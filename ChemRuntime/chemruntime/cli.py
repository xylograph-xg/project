import argparse
import json
import sys
import tempfile
from pathlib import Path

from . import store
from .model import DATA, ROOT, Job


def main():
    if sys.argv[1:] == ["_engine"]:
        from .engines import entry

        entry()
        return
    parser = argparse.ArgumentParser(prog="chem")
    subs = parser.add_subparsers(dest="action", required=True)
    for name in ("init", "work", "list", "doctor", "demo", "test"):
        subs.add_parser(name)
    for name in ("submit", "batch"):
        p = subs.add_parser(name)
        p.add_argument("files", nargs="+")
        p.add_argument("--fresh", action="store_true")
    for name in ("show", "cancel", "retry", "logs"):
        p = subs.add_parser(name)
        p.add_argument("id")
        if name == "retry":
            p.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    a = args.action
    try:
        store.initialize()
        if a == "init":
            print(DATA)
        elif a == "test":
            import pytest

            results = DATA / "tests"
            results.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=results) as temp:
                sys.exit(
                    pytest.main(
                        [
                            "-q",
                            "-p",
                            "no:cacheprovider",
                            "--basetemp",
                            temp,
                            "--junitxml",
                            str(results / "junit.xml"),
                            str(ROOT / "tests"),
                        ]
                    )
                )
        elif a == "demo":
            from .reference import demo

            sys.exit(0 if demo() else 1)
        elif a == "doctor":
            from .inventory import doctor

            sys.exit(0 if doctor() else 1)
        elif a in ("submit", "batch"):
            jobs = [Job.model_validate_json(Path(f).read_text()) for f in args.files]
            for j in jobs:
                print(store.submit(j, args.fresh))
        elif a == "work":
            store.drain()
        elif a == "retry":
            with store.tx() as con:
                store.recover(con)
                r = store.get(con, args.id)
            if r["status"] in ("RUNNING", "PENDING"):
                raise ValueError("运行中的任务不可重试")
            j = Job.model_validate_json((store.directory(r) / "input.json").read_text())
            print(store.submit(j, True, args.id, args.resume))
        else:
            with store.tx() as con:
                store.recover(con)
                if a == "list":
                    for row in con.execute(
                        "select id,status,priority from jobs order by rowid desc"
                    ):
                        print(*row)
                    return
                r = store.get(con, args.id)
                if a == "cancel" and r["status"] in ("RUNNING", "PENDING"):
                    r["cancel_requested"] = True
                    if r["status"] == "PENDING":
                        r["status"] = "CANCELLED"
                        r["timestamps"]["end"] = store.now()
                    store.save(con, r)
                if a == "logs":
                    for name in ("stdout.log", "stderr.log"):
                        f = store.directory(r) / name
                        if f.exists():
                            print(name, f.read_text(errors="replace"))
                else:
                    print(json.dumps(r, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(2, f"chem 错误：{exc}\n")
