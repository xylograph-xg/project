import argparse
from pathlib import Path
import json
from .workflow import run


def main():
    cli = argparse.ArgumentParser(prog="qlab")
    cmds = cli.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("run").add_argument("config", type=Path)
    cmds.add_parser("estimate").add_argument("config", type=Path)
    u = cmds.add_parser("convert")
    u.add_argument("value", type=float)
    u.add_argument("source")
    u.add_argument("target")
    cmds.add_parser("parse").add_argument("attempt", type=Path)
    cmds.add_parser("test")
    cmds.add_parser("doctor")
    prep = cmds.add_parser("embed")
    prep.add_argument("smiles")
    prep.add_argument("output", type=Path)
    prep.add_argument("--count", type=int, default=1)
    prep.add_argument("--seed", type=int, default=42)
    a = cmds.add_parser("analyze")
    a.add_argument("batch", type=Path)
    a.add_argument("step")
    a.add_argument("property")
    a.add_argument(
        "--independent",
        action="store_true",
        help="assert independent draws from the same specified distribution",
    )
    c = cmds.add_parser("compare")
    c.add_argument("batch", type=Path)
    c.add_argument("property")
    c.add_argument("steps", nargs="+")
    args = cli.parse_args()
    if args.cmd == "test":
        import unittest
        from .workflow import ROOT

        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
    if args.cmd == "parse":
        from .report import parse

        raw = json.loads((args.attempt / "raw.json").read_text())
        task = json.loads((args.attempt / "input.json").read_text())
        print(json.dumps(parse(raw, task, args.attempt), indent=2, allow_nan=False))
        return
    if args.cmd == "convert":
        from .units import convert

        print(json.dumps(convert(args.value, args.source, args.target), indent=2))
        return
    if args.cmd == "estimate":
        from .estimate import estimate

        print(json.dumps(estimate(args.config), indent=2))
        return
    if args.cmd == "run":
        _, ok = run(args.config)
        return int(not ok)
    if args.cmd == "embed":
        from .structure import embed

        embed(args.smiles, args.count, args.seed, args.output)
    elif args.cmd == "doctor":
        from .doctor import inspect

        print(json.dumps(inspect(), indent=2))
    else:
        from .analysis import analyze, compare

        if args.cmd == "analyze":
            print(analyze(args.batch, args.step, args.property, args.independent))
        else:
            print(json.dumps(compare(args.batch, args.property, args.steps), indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
