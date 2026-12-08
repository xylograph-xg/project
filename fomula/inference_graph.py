"""Source-bound semantic annotations and exploratory retrieval for atlas snapshots."""
import ast
import hashlib
import json
import re
import os
import subprocess
from pathlib import Path
from collections import defaultdict



def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# SI base exponents (kg, m, s, A, mol) and relative scale. eV keeps a distinct
# energy scale: implicit conversion of a measured eV value to joules is invalid.
_UNITS = {
    "1": (0,0,0,0,0,0), "V": (1,2,-3,-1,0,0), "m": (0,1,0,0,0,0),
    "s": (0,0,1,0,0,0), "C": (0,0,1,1,0,0), "F": (-1,-2,4,2,0,0),
    "mol": (0,0,0,0,1,0), "W": (1,2,-3,0,0,0), "eV": (1,2,-2,0,0,1),
}


def dimension(text, symbols, unit=False):
    def visit(node):
        if isinstance(node, ast.Name):
            return symbols[node.id]
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return _UNITS["1"]
        if isinstance(node, ast.BinOp):
            left = visit(node.left)
            if unit and isinstance(node.op, ast.Pow) and isinstance(node.right, ast.Constant) and type(node.right.value) is int:
                return tuple(a*node.right.value for a in left)
            right = visit(node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)) and left == right:
                return left
            if isinstance(node.op, ast.Mult):
                return tuple(a+b for a,b in zip(left,right))
            if isinstance(node.op, ast.Div):
                return tuple(a-b for a,b in zip(left,right))
        raise ValueError(f"表达式单位或运算不兼容：{text}")
    return visit(ast.parse(text, mode="eval").body)


def research_python():
    return os.environ.get("REASONING_PYTHON", str(Path.home()/"venv/fomula-theory/bin/python"))


def engine_identity(root):
    try:
        return json.loads(subprocess.check_output([research_python(), root/"../reasoning/engine_lock.py"],
                                                   stderr=subprocess.DEVNULL))
    except (OSError, subprocess.CalledProcessError):
        return None


def attach(data, root):
    from trust import page_conflict
    catalog = json.loads((root / "physical-signatures.json").read_bytes())
    sources = defaultdict(list)
    for row in data["rows"]:
        if page_conflict(row):
            continue
        key = (row["paper"], data["papers"][row["paper"]]["sha"], row["page"], row["label"],
               hashlib.sha256(row["latex"].encode()).hexdigest())
        if row.get("page_review", {}).get("checked", True):
            sources[key].append(row["id"])
    family_of = {member: f["id"] for f in data["families"] for member in f["members"]}
    active, unavailable = {}, {}
    for name, spec in catalog["signatures"].items():
        key = tuple(spec[k] for k in ("paper", "pdf_sha256", "page", "label", "latex_sha256"))
        matches = sources[key]
        evidence = root / spec["evidence"]
        if len(matches) != 1 or not evidence.is_file() or hashlib.sha256(evidence.read_bytes()).hexdigest() != spec["evidence_sha256"]:
            unavailable[name] = "原式版本、唯一位置或原页证据缺失"
            continue
        symbols = {q: catalog["quantities"][q] for q in [spec["output"], *spec["inputs"]]}
        units = {k: dimension(q["dimension"], _UNITS, unit=True) for k,q in symbols.items()}
        operands = {n.id for n in ast.walk(ast.parse(spec["sympy_expr"], mode="eval")) if isinstance(n,ast.Name)}
        if operands != set(spec["inputs"]) or dimension(spec["sympy_expr"], units) != units[spec["output"]]:
            raise ValueError(f"物理签名 {name} 的输入或量纲不一致")
        active[name] = dict(spec, record=matches[0], family=family_of[matches[0]],
                            fingerprint=fingerprint([spec, symbols]))
    aliases = defaultdict(list)
    for q, info in catalog["quantities"].items():
        for alias in sorted({q, *info["aliases"]}):
            aliases[alias].append(dict(quantity=q,entity_level=info["entity_level"]))
    canonical = {a:items[0]["quantity"] for a,items in aliases.items() if len(items)==1}
    row_by_id = {r["id"]:r for r in data["rows"]}
    requests = {}
    for k,s in active.items():
        scoped = {**canonical, **catalog.get("source_aliases",{}).get(s["paper"],{})}
        requests[k] = dict(latex=row_by_id[s["record"]]["latex"], spec=s,
                           dimensions={q:catalog["quantities"][q]["dimension"] for q in [s["output"], *s["inputs"]]},
                           aliases={re.sub(r"\s+","",a):q for a,q in scoped.items()})
    try:
        receipts = json.loads(subprocess.check_output([research_python(),root/"math_binding.py"],
                              input=json.dumps(requests).encode()))
    except (OSError,subprocess.CalledProcessError):
        receipts = {}
    for name,s in active.items():
        check = receipts.get(name,dict(passed=False,reason="绑定检查器不可用"))
        if "diagnostics" in check:
            s["diagnostics"] = check.pop("diagnostics")
        s["math_binding"] = check
        s["entity_levels"] = {q:catalog["quantities"][q]["entity_level"] for q in [s["output"],*s["inputs"]]}
        s["fingerprint"] = fingerprint([s["fingerprint"],check,s["entity_levels"]])
        if check.get("nonzero"):
            s["conditions"] = [*s["conditions"], *(g+" ≠ 0" for g in check["nonzero"])]
    lock = engine_identity(root)
    claims = {}
    for file in sorted((root / "derived-claims").glob("*.json")):
        claim = json.loads(file.read_bytes())
        if fingerprint({k:v for k,v in claim.items() if k != "snapshot"}) != file.stem or not claim["premises"]:
            raise ValueError(f"推论回执指纹无效 {file.name}")
        if not lock or claim.get("engine_lock") != lock:
            unavailable[file.stem] = "stale: 引擎源码、SymPy 或 Pint 版本未锁定或已变更"
        elif all(active.get(k, {}).get("fingerprint") == v for k,v in claim["premises"].items()):
            claims[file.stem] = claim
        else:
            unavailable[file.stem] = "推论前提已变更，须重放"
    lemmas = {}
    for file in sorted((root / "lemma-cards").glob("*.json")):
        card = json.loads(file.read_bytes())
        if card["id"] != file.stem or not card["premises"]:
            raise ValueError(f"引理卡标识或前提无效 {file.name}")
        solver = root / card["solver"]
        if (all(active.get(k, {}).get("fingerprint") == v for k,v in card["premises"].items())
            and solver.is_file() and hashlib.sha256(solver.read_bytes()).hexdigest() == card["solver_sha256"]):
            lemmas[file.stem] = dict(card, records=[active[k]["record"] for k in card["premises"]])

        else:
            unavailable[file.stem] = "引理原式或算例程序已变更，须重放"
    return dict(engine_lock=lock,alias_index=dict(aliases),lemmas=lemmas, quantities=catalog["quantities"], signatures=active, claims=claims, unavailable=unavailable)


def inspect_family(graph, key):
    names = [k for k, s in graph.get("signatures", {}).items() if s["family"] == key]
    return dict(signatures=names, derived_claims=[c for c in graph.get("claims", {}).values()
                if any(n in c["premises"] for n in names)])


def search(data, inputs, output, domain, terms, limit, *, include_unverified=False, radius=2, record=None, lemma=None, trust=None):
    from trust import discovery_physics, page_conflict

    rows = data["rows"]
    approved = {r["id"] for r in rows if r.get("scientific") and not page_conflict(r)}
    mode = trust or "discovery"
    graph = discovery_physics(data, mode)
    local = {s["record"] for s in data.get("inference",{}).get("signatures",{}).values()}
    executable = {s["record"] for s in graph["signatures"].values() if s.get("math_binding",{}).get("passed")}
    local.update(r["id"] for r in rows if r.get("page_review",{}).get("checked"))
    allowed = {"approved":approved,"candidate":local,"execute":executable}
    eligible = rows if mode=="discovery" else [r for r in rows if r["id"] in allowed[mode] and not page_conflict(r)]
    specs = graph["signatures"]
    groups = {member:f["id"] for f in data["families"] for member in f["members"]}
    # A domain is a required common experimental context, not just a topic tag.
    paths, gaps = [], []
    quantities = graph.get("quantities", {})
    aliases = graph.get("alias_index", {})
    def resolve(value):
        if not value: return value
        name,_,level = value.partition("@")
        matches = [v["quantity"] for v in aliases.get(name,[]) if not level or v["entity_level"]==level]
        if len(matches)==1: return matches[0]
        if len(matches)>1 or level:
            gaps.append(dict(symbol=value, reason="作用对象未唯一确定",choices=matches))
            return value+" [unresolved]"
        return name
    raw_inputs, raw_output = inputs, output
    inputs = [resolve(q) for q in inputs]
    output = resolve(output)
    edges = {k:s for k,s in specs.items() if s.get("math_binding",{}).get("passed")}
    for cid, claim in graph.get("claims", {}).items():
        for i, candidate in enumerate(claim["candidates"]):
            guards = [g + " ≠ 0" for g in candidate["nonzero"]]
            edges[f"{cid}/{i}"] = dict(domain=claim["domain"], output=candidate["output"],
                inputs=candidate["independent_inputs"], conditions=claim["conditions"] + guards)
    for context in sorted({s["domain"] for s in edges.values()}):
        available = {(q,quantities[q]["entity_level"]):[] for q in inputs if q in quantities}
        for _ in range(len(edges)):
            before = len(available)
            for name, s in edges.items():
                if s["domain"] != context: continue
                levels = s.get("entity_levels", {})
                port = lambda q: (q, levels.get(q,quantities[q]["entity_level"]))
                out = port(s["output"])
                if out not in available and all(port(q) in available for q in s["inputs"]):
                    available[out] = list(dict.fromkeys([step for q in s["inputs"] for step in available[port(q)]] + [name]))
            if before == len(available): break
        target = (output, quantities.get(output,{}).get("entity_level"))
        known = {q for q,level in available if quantities[q]["entity_level"]==level}
        if target in available and available[target]:
            steps = available[target]
            if domain and domain != context:
                gaps.append(dict(domain=context, requested=domain, steps=steps,
                                 reason="需要证明实验对象与适用条件可桥接"))
            else:
                paths.append(dict(domain=context, steps=steps, conditions=list(dict.fromkeys(
                    c for n in steps for c in edges[n]["conditions"]))))
        if output:
            for name,s in edges.items():
                if s["domain"]==context and s["output"]==output and set(s["inputs"])-known:
                    gaps.append(dict(step=name,domain=context,missing_inputs=sorted(set(s["inputs"])-known)))
    quantities = graph.get("quantities", {})
    for gap in gaps:
        conflicts = []
        for needed in gap.get("missing_inputs", []):
            for given in inputs:
                left, right = quantities.get(given, {}), quantities.get(needed, {})
                shared = sorted(set(left.get("aliases", [])) & set(right.get("aliases", [])))
                if shared and needed != given:
                    conflicts.append(dict(supplied=given, needed=needed, shared_symbols=shared,
                        supplied_entity=left["entity_level"], required_entity=right["entity_level"],
                        action="分别定义两者的分子和分母，另证对象转换或计数关系"))
        if conflicts: gap["quantity_conflicts"] = conflicts
    if output and not any(s["output"] == output for s in edges.values()):
        gaps.append(dict(output=output, reason="目标量尚无结构化的输出定义"))
    # Unknown quantities still participate in literal search, never in symbolic substitution.
    words = list(dict.fromkeys([*terms, *raw_inputs, *([raw_output] if raw_output else [])]))
    labels = graph.get("quantities", {})
    def pattern(word):
        spelling, _, level = word.partition("@")
        variants = {spelling}
        for match in aliases.get(spelling, []):
            if not level or level == match["entity_level"]:
                variants.update(labels[match["quantity"]]["aliases"])
        return re.compile("|".join(r"(?<![A-Za-z0-9_])"+re.escape(v)+r"(?![A-Za-z0-9_])"
                                   for v in variants))
    patterns = [pattern(word) for word in words]
    by_page = defaultdict(list)
    hits = []
    def source(row):
        return dict(record=row["id"], page=row["page"], label=row.get("label"), latex=row["latex"],
                    variables=row.get("variables", []), title=row["title"], status=row.get("status"),
                    latex_sha256=hashlib.sha256(row["latex"].encode()).hexdigest(),crop=row.get("crop"),
                    page_review=row.get("page_review"), python_mapping_issues=row.get("python_mapping_issues", []),
                    python_lhs=row.get("python_lhs"), python_rhs=row.get("python_rhs"), python_status=row.get("python_status"),
                    blockers=(["页冲突"] if page_conflict(row) else []) + ([] if row["id"] in local else ["缺少绑定原页复核"])
                             + ([] if row["id"] in executable else ["无可执行数学绑定"]),
                    approved=row["id"] in approved, page_conflict=page_conflict(row), notes=row.get("notes", []))
    for row in eligible:
        by_page[row["paper"], row["page"]].append(row)
        text = " ".join((row["title"], row["latex"], json.dumps(row.get("variables", []), ensure_ascii=False)))
        if lemma and row["id"] not in graph.get("lemmas", {}).get(lemma, {}).get("records", []):
            continue
        if (not record or row["id"] == record) and (patterns or record or lemma) and all(p.search(text) for p in patterns):
            hits.append(row)
    hits.sort(key=lambda row: (
        row["id"] not in approved,
        -sum(bool(p.search(row["title"])) for p in patterns),
        -sum(bool(p.search(row["latex"])) for p in patterns),
    ))
    packets = []
    for row in hits[:limit]:
        pid, page = row["paper"], row["page"]
        family = groups[row["id"]]
        paper = data["papers"][pid]
        nearby = [source(other) for n in range(page-radius, page+radius+1)
                  for other in by_page[pid,n] if other["id"] != row["id"]]
        packets.append(dict(**source(row), family=family, paper=pid, pdf_sha256=paper["sha"],
            doi=paper.get("doi"), pdf=paper.get("pdf"), topic=data["knowledge"]["topic_of"].get(family),
            signatures=[s for s in specs.values() if s["record"]==row["id"]],
            counterexamples=[c.get("counterexample") for c in graph.get("lemmas",{}).values()
                             if row["id"] in c.get("records",[]) and c.get("counterexample")], context=nearby))
    hit_ids = {r["id"] for r in hits}
    matching = {n for n,s in specs.items() if s["record"] in hit_ids}
    cards = [c for c in graph.get("lemmas", {}).values() if c["premises"].keys() <= specs.keys()
             and (matching.intersection(c["premises"]) or output in c["quantities"])]
    return dict(conditional_paths=paths, bridge_gaps=gaps, lexical_count=len(hits),
                lexical_hits=packets, lemma_cards=cards, eligible_records=len(eligible),
                approved_records=len(approved), trust_mode=mode,
                lexical_evidence="原式或标题共现，量纲、对象与适用域须另证")
