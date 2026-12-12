"""Exact feasibility of an IQE gain from two EQEs and an outcoupling-ratio interval."""
import argparse
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import sys

from atlas_client import parse_args, query
from research_paths import ATLAS

CARD = "eqe-gain-identifiability"


def branches(e1, e2, low, high):
    if not (0 < e1 <= 1 and 0 < e2 <= 1 and 0 < low <= high):
        raise ValueError("要求 EQE 属于 (0,1]，出光比区间为正且有序")
    lower, upper = max(low, e2), min(high, 1/e1)
    if lower > upper:
        return dict(feasible=False, reason="出光比与两个效率上限不相容")
    observed = e2/e1

    def probe(direction):
        ratio = {"increase":lower, "equal":observed, "decrease":upper}[direction]
        if not lower <= ratio <= upper or (direction=="increase" and ratio >= observed
                                           or direction=="decrease" and ratio <= observed):
            return direction, dict(feasible=False, reason="可行出光比区间与该分支无交集")
        out1 = max(e1, e2/ratio)
        out2 = ratio*out1
        iq1, iq2 = e1/out1, e2/out2
        if not (max(out1,out2,iq1,iq2)<=1 and iq1*out1==e1 and iq2*out2==e2):
            raise ArithmeticError("见证回代失败")
        return direction, dict(feasible=True, outcoupling=list(map(str,(out1,out2))),
                               internal_efficiency=list(map(str,(iq1,iq2))))
    outcomes = dict(probe(direction) for direction in ("increase", "equal", "decrease"))
    return dict(feasible=True, tight_gain_interval=list(map(str,(observed/upper,observed/lower))), branches=outcomes)


def exact_source(packet, card):
    matches = [r for r in packet["lexical_hits"] if r["record"]==card["record"]
               and r["latex_sha256"]==card["latex_sha256"]
               and all(any(s["fingerprint"]==v for s in r["signatures"]) for v in card["premises"].values())]
    if len(matches)!=1: raise ValueError("原式 ID、LaTeX 或已核签名缺失或不唯一")
    return matches[0]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("values", nargs=4, type=F, metavar="VALUE", help="E1 E2 L U，可用分数")
    cli.add_argument("--snapshot", type=Path)
    args = parse_args(cli)
    card = json.loads((ATLAS / "lemma-cards" / (CARD + ".json")).read_bytes())
    packet = query("search", "--record", card["record"], snapshot=args.snapshot)
    source = exact_source(packet, card)
    if card["solver_sha256"] != hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        cli.exit(1,"引理算例程序已变更，须重验卡片\n")
    result=branches(*args.values)
    print(json.dumps(dict(snapshot=packet["snapshot"],card=CARD,source=source["record"],
                          approved=source["approved"],**result),ensure_ascii=False,indent=2))


if __name__=="__main__":
    try:
        main()
    except (OSError, KeyError, ValueError) as exc:
        sys.exit(f"EQE 计算失败：{exc}")
