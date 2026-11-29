"""Assemble study topics, source-bound derivations, and local notation leads."""
import hashlib
import re
from collections import defaultdict

from families import group_end, notation


def check_topics(topics):
    by_id = {t["id"]: t for t in topics}
    if len(by_id) != len(topics):
        raise ValueError("知识点标识重复")
    complete = set()

    def visit(key, path):
        if key in complete:
            return
        if key not in by_id or key in path:
            raise ValueError("先修路径无效：" + " → ".join(path + [key]))
        for parent in by_id[key]["prerequisites"]:
            visit(parent, path + [key])
        complete.add(key)

    for key in by_id:
        visit(key, [])
    return by_id


GREEK = set(r"\alpha \beta \gamma \delta \epsilon \varepsilon \eta \theta \kappa \lambda \mu \nu \rho \sigma \tau \phi \varphi \chi \psi \omega \Gamma \Delta \Theta \Phi \Psi \Omega".split())


def indexed_symbols(tokens):
    """Only full indexed symbols; bypass other script arguments and qualified states."""
    found = set()
    pos = 0
    while pos < len(tokens):
        base = tokens[pos]
        if base in {"_", "^"} and pos + 1 < len(tokens):
            if tokens[pos + 1] == "{":
                end = group_end(tokens, pos + 1)
                if end is None:
                    break
                pos = end + 1
            else:
                pos += 2
            continue
        start = pos
        pos += 1
        if not (base in GREEK or re.fullmatch("[a-zA-Z]", base)):
            continue
        if tokens[pos:pos+1] != ["_"] or pos + 1 >= len(tokens):
            continue
        end = group_end(tokens, pos+1) if tokens[pos+1] == "{" else pos+1
        if end is None:
            break
        pos = end + 1
        if tokens[pos:pos+1] not in (["^"], ["("], ["'"], ["_"]):
            found.add(tuple(tokens[start:pos]))
    return found


def quantity_leads(rows, families):
    outputs = defaultdict(list)
    uses = []
    for row in rows:
        tokens = notation(row["latex"])
        if tokens.count("=") != 1 or any(t.startswith(r"\begin") for t in tokens):
            continue
        pivot = tokens.index("=")
        lhs = tuple(tokens[:pivot])
        if lhs in indexed_symbols(list(lhs)):
            outputs[row["paper"], lhs].append(row)
        uses.append((row, indexed_symbols(tokens[pivot+1:])))
    result = []
    for row, symbols in uses:
        for symbol in sorted(symbols):
            for src in outputs[row["paper"], symbol]:
                if families[src["id"]] == families[row["id"]] or abs(src["page"] - row["page"]) > 3:
                    continue
                result.append(dict(source=src["id"], target=row["id"], symbol="".join(symbol)))
    return result


def make_knowledge(data, topics, assignments, plan, methods):
    by_topic = check_topics(topics)
    if set(assignments) - set(by_topic):
        raise ValueError("公式索引引用不存在的知识点")
    by_family = {f["id"]: f for f in data["families"]}
    topic_of = {}
    for key, members in assignments.items():
        for member in members:
            if member in topic_of:
                raise ValueError("公式组重复定位：" + member)
            if member in by_family:
                topic_of[member] = key
    unassigned = sorted(set(by_family) - set(topic_of))
    family_of = {source: f["id"] for f in data["families"] for source in f["members"]}
    records = defaultdict(list)
    for row in data["rows"]:
        sha = hashlib.sha256(row["latex"].encode()).hexdigest()
        records[row["paper"], row["page"], data["papers"][row["paper"]]["sha"], sha].append(row["id"])
    anchors = {}
    unavailable = {}
    for key, ref in plan["anchors"].items():
        matches = records[ref["paper"], ref["page"], ref["pdf_sha256"], ref["latex_sha256"]]
        if len(matches) == 1:
            anchors[key] = dict(record=matches[0], family=family_of[matches[0]])
        else:
            unavailable[key] = "来源版本未命中" if not matches else "同页命中多个记录"
    relations = {}
    for relation in plan["relations"]:
        key = relation["id"]
        endpoints = relation["inputs"] + [relation["output"]]
        if key in relations or set(endpoints) - plan["anchors"].keys():
            raise ValueError("学习关系配置无效：" + key)
        relations[key] = dict(relation, available=all(s in anchors for s in endpoints))
    routes = {}
    for route in plan["routes"]:
        key = route["id"]
        if key in routes or not route["steps"] or set(route["steps"]) - relations.keys():
            raise ValueError("学习路线配置无效：" + key)
        routes[key] = dict(route, available=all(relations[s]["available"] for s in route["steps"]))
    # Match mathematical notation in each original version; keep the exact record
    # that triggered each method so a composite family never inherits it silently.
    method_of = defaultdict(dict)
    method_tokens = {m["id"]: set(m["tokens"]) for m in methods}
    for record in data["rows"] + data["models"]:
        source = record.get("id") or record["key"]
        tokens = set(notation(record["latex"]))
        for mid, markers in method_tokens.items():
            if markers & tokens:
                method_of[family_of[source]].setdefault(mid, []).append(source)
    return dict(schema=1, methods={m["id"]:m for m in methods}, method_of=dict(method_of), topics=by_topic, topic_of=topic_of, unassigned=unassigned,
                anchors=anchors, unavailable=unavailable, relations=relations, routes=routes,
                leads=quantity_leads(data["rows"], family_of))
