"""Explore source-bound rational readouts from a frozen fomula snapshot."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from atlas_client import parse_args, query, run_atlas
from engine_lock import identity as engine_identity
from research_paths import ATLAS, ATLAS_OUT

import pint
import sympy as sp

UNITS = pint.UnitRegistry()


def parse(text, symbols, units):
    """Build a symbolic expression alongside its unit, before algebraic cancellation."""
    def visit(node):
        if isinstance(node, ast.Name) and node.id in symbols:
            return symbols[node.id], units[node.id]
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return sp.Integer(node.value), UNITS.dimensionless
        if not isinstance(node, ast.BinOp):
            raise ValueError("表达式只支持已登记变量、整数及四则运算")
        a, u = visit(node.left)
        b, v = visit(node.right)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            if u != v:
                raise ValueError(f"加减法要求统一单位：{u} 与 {v}")
            return (a+b if isinstance(node.op, ast.Add) else a-b), u
        if isinstance(node.op, ast.Mult):
            return a*b, u*v
        if isinstance(node.op, ast.Div):
            return a/b, u/v
        raise ValueError("未知运算")
    return visit(ast.parse(text, mode="eval").body)


def explore(graph, names, target, control, point, scales):
    specs = {n: graph["signatures"][n] for n in names}
    contexts = {s["domain"] for s in specs.values()}
    if len(contexts) != 1:
        raise ValueError("实验域不同，需先登记对象、条件与标定的桥接关系")
    quantities = graph["quantities"]
    keys = {k for s in specs.values() for k in [s["output"], *s["inputs"]]}
    symbols = {k:sp.Symbol(k, real=True) for k in keys}
    units = {k:UNITS.Unit(quantities[k]["dimension"]) for k in keys}
    exprs = {}
    for s in specs.values():
        out = s["output"]
        if out in exprs:
            raise ValueError("当前引擎要求每个输出有一个定义")
        rhs, unit = parse(s["sympy_expr"], symbols, units)
        if not (1*unit).to(units[out]).magnitude == 1:
            raise ValueError(f"{out} 需要显式换算单位")
        if rhs.free_symbols != {symbols[k] for k in s["inputs"]}:
            raise ValueError("输入声明与表达式不一致")
        exprs[out] = rhs
    expression = exprs[target]
    conditions = list(dict.fromkeys(c for s in specs.values() for c in s["conditions"]))
    candidates = []
    def append_candidate(item, result):
        if control and symbols[control] in result.free_symbols:
            v=symbols[control]
            derivative=sp.factor(sp.diff(result,v))
            item["partial_derivative"]=str(derivative)
            if derivative != 0:
                item["stationary_candidates"]=list(map(str,sp.solve(sp.numer(derivative),v)))
            if point is not None:
                item["right_limit"]=str(sp.limit(result,v,sp.Rational(point),dir="+"))
        candidates.append(item)

    for other, rhs in exprs.items():
        if other == target: continue
        if symbols[other] in expression.free_symbols:
            composed = sp.factor(expression.subs(symbols[other], rhs))
            guards = [sp.denom(sp.together(rhs)), sp.denom(sp.together(expression)).subs(symbols[other], rhs)]
            append_candidate(dict(eliminated=other, output=target, expression=str(composed),
                operation="substitution", nonzero=[str(g) for g in guards if g.free_symbols],
                independent_inputs=sorted(map(str, composed.free_symbols))), composed)
        for x in sorted(expression.free_symbols & rhs.free_symbols, key=str):
            residual, denominator = sp.fraction(sp.together(rhs-symbols[other]))
            poly = sp.Poly(residual, x)
            if poly.degree()!=1: continue
            pivot, offset = poly.all_coeffs()
            replacement = -offset/pivot
            result = sp.factor(expression.subs(x, replacement))
            if sp.simplify(result.subs(symbols[other],rhs)-expression)!=0: continue
            guards = [pivot, denominator.subs(x,replacement), sp.denom(sp.together(expression)).subs(x,replacement)]
            item = dict(operation="linear_elimination", eliminated=str(x), output=target, expression=str(result),
                        nonzero=sorted({str(sp.factor(g)) for g in guards if g.free_symbols}),
                        independent_inputs=sorted(map(str,result.free_symbols)))
            append_candidate(item,result)
    candidates.sort(key=lambda c:(len(c["independent_inputs"]),c["eliminated"]))
    # Express dependent readouts in primitive inputs before rank or invariance checks.
    expanded = {}
    def expand(name, stack):
        if name in stack:
            raise ValueError("方程构成循环，须另行指定求解分支")
        if name not in expanded:
            rhs = exprs[name]
            refs = {symbols[k]:expand(k, stack | {name}) for k in exprs if symbols[k] in rhs.free_symbols}
            expanded[name] = rhs.xreplace(refs)
        return expanded[name]
    readouts = [expand(name, set()) for name in exprs]
    invariant = None
    if scales:
        if set(scales) & set(exprs): raise ValueError("缩放须作用于输入")
        t=sp.Symbol("scale_factor", positive=True)
        change={symbols[k]:t*symbols[k] for k in scales}
        if all(sp.cancel(rhs.xreplace(change)-rhs)==0 for rhs in readouts):
            invariant=dict(operation="common_positive_scaling",inputs=sorted(scales),
                           unchanged_outputs=sorted(exprs),failure_regime="只给这些读数时，共同绝对尺度不可辨识；缩放前后均须满足原条件")
    independent = sorted(set().union(*(e.free_symbols for e in readouts)), key=str)
    jacobian = sp.Matrix(readouts).jacobian(independent)
    return dict(domain=contexts.pop(),conditions=conditions,candidates=candidates,scale_invariance=invariant,
                jacobian=dict(outputs=list(exprs), inputs=list(map(str,independent)),
                              entries=[[str(value) for value in row] for row in jacobian.tolist()],
                              generic_rank=jacobian.rank()))


def check_current(graph, pins):
    # A build may have switched the current snapshot during symbolic work.
    index = json.loads((ATLAS_OUT / "reverse-index.json").read_bytes())
    if index["data_sha256"] == graph["snapshot"]:
        return
    latest = query("physics")
    if latest.get("engine_lock") != graph["engine_lock"]:
        raise ValueError("当前引擎锁已变更，不登记")
    if any(latest["signatures"].get(k, {}).get("fingerprint") != v for k, v in pins.items()):
        raise ValueError("当前前提已变更，不登记")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("signatures", nargs="*")
    parser.add_argument("--target")
    parser.add_argument("--replay", help="重放指定 SHA256 回执，不写回")
    parser.add_argument("--control")
    parser.add_argument("--right-limit-at", help="有理数边界，使用者核实其物理可达性")
    parser.add_argument("--scale", nargs="+", default=[])
    parser.add_argument("--snapshot",type=Path)
    parser.add_argument("--register",action="store_true",help="登记已回代的条件恒等式与缩放不变性")
    args = parse_args(parser)
    saved = None
    if args.replay:
        import re
        if not re.fullmatch("[0-9a-f]{64}", args.replay) or args.register:
            parser.error("重放需要有效回执指纹且不能同时登记")
        saved=json.loads((ATLAS/"derived-claims"/(args.replay+".json")).read_bytes())
        payload={k:v for k,v in saved.items() if k!="snapshot"}
        if hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()!=args.replay:
            raise ValueError("回执内容指纹不一致")
        if saved.get("engine_lock")!=engine_identity():
            raise ValueError("stale: 引擎锁不匹配")
        args.snapshot=args.snapshot or ATLAS_OUT/"snapshots"/(saved["snapshot"]+".json.gz")
        args.signatures=saved["premise_order"]
        args.target,args.control,args.right_limit_at,args.scale=(saved[k] for k in ("target","control","right_limit_at","scale"))
    if not args.signatures or not args.target: parser.error("需要签名和目标量")
    graph = query("physics", snapshot=args.snapshot)
    lock=engine_identity()
    if graph.get("engine_lock")!=lock: raise ValueError("stale: 重建快照或使用锁定的研究环境")
    pins={k:graph["signatures"][k]["fingerprint"] for k in args.signatures}
    if saved and pins!=saved["premises"]: raise ValueError("stale: 前提指纹不匹配")
    result=explore(graph,args.signatures,args.target,args.control,args.right_limit_at,args.scale)
    if saved and any(saved.get(k)!=v for k,v in result.items()): raise ValueError("重放结果与归档不一致")
    if args.register:
        if not result["candidates"] and not result["scale_invariance"]: raise ValueError("没有已验证的代数结果")
        check_current(graph, pins)
        claim=dict(kind="conditional_algebra",origin="reasoning/explore.py",
                   engine_sha256=lock["source"],engine_lock=lock,premise_order=args.signatures,
                   snapshot=graph["snapshot"],premises=pins,
                   target=args.target,control=args.control,right_limit_at=args.right_limit_at,scale=args.scale,
                   **result)
        identity = {k:v for k,v in claim.items() if k != "snapshot"}
        digest=hashlib.sha256(json.dumps(identity,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        folder=ATLAS/"derived-claims";folder.mkdir(exist_ok=True)
        dest=folder/(digest+".json")
        with tempfile.NamedTemporaryFile(mode="w",dir=folder,delete=False) as f:
            json.dump(claim,f,ensure_ascii=False,indent=2);f.write("\n")
        try:
            os.link(f.name,dest)
        except FileExistsError:
            existing=json.loads(dest.read_bytes())
            if {k:v for k,v in existing.items() if k!="snapshot"} != identity:
                raise ValueError("已有同名回执内容冲突")
        finally:
            os.unlink(f.name)
        try:
            run_atlas("build.py", timeout=600)
            latest = query("physics")
            if digest not in latest["claims"]:
                raise ValueError("重建后的图谱未收录推论")
        except (OSError, KeyError, ValueError) as exc:
            raise ValueError(f"回执 {digest} 已保存，发布未确认：{exc}") from exc
        result["claim"]=digest
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, SyntaxError, pint.PintError) as exc:
        sys.exit(f"推导条件不满足：{exc}")
