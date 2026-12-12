"""Assemble study topics, source-bound derivations, and local notation leads."""
import re
from collections import defaultdict

from atlas_common import digest
from families import group_end, notation
from trust import page_conflict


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
    """TeX quantity candidates, retaining qualifiers and walking function arguments."""
    found = set()
    pos = 0
    while pos < len(tokens):
        start = pos
        base = tokens[pos]
        pos += 1
        if base in (r"\sum", r"\prod") and tokens[pos:pos+2] == ["_", "{"]:
            end = group_end(tokens, pos+1)
            if end is not None and tokens[pos+3:pos+4] == ["="]:
                bound = tokens[pos+2]
                found.update(indexed_symbols(tokens[pos+4:end]))
                pos = end+1
                if tokens[pos:pos+1] == ["^"] and pos+1 < len(tokens):
                    upper = pos+1
                    end = group_end(tokens,upper) if tokens[upper]=="{" else upper
                    if end is not None:
                        found.update(indexed_symbols(tokens[upper:end+1]))
                        pos = end+1
                start_body = pos
                depth = 0
                while pos < len(tokens):
                    t = tokens[pos]
                    if not depth and t in ("+", "-", "=", ",", "}", ")"):
                        break
                    depth += (t in ("{","(")) - (t in ("}",")"))
                    pos += 1
                found.update(indexed_symbols(tokens[start_body:pos]) - {(bound,)})
                continue
        if base == r"\frac" and tokens[pos:pos+1] == ["{"]:
            mid = group_end(tokens, pos)
            if mid is not None and tokens[mid+1:mid+2] == ["{"]:
                end = group_end(tokens, mid+1)
                if end is not None:
                    num, den = tokens[pos+1:mid], tokens[mid+2:end]
                    if num[:1] in (["d"], [r"\partial"]) and num[:1] == den[:1] and len(num)>1 and len(den)>1:
                        found.add(tuple(tokens[start:end+1]))
                        found.update(indexed_symbols(num[1:]))
                        found.update(indexed_symbols(den[1:]))
                        pos = end+1
                        continue
        if not (base in GREEK or re.fullmatch("[a-zA-Z]", base) or
                re.fullmatch(r"\\(?:mathrm|mathbf|mathcal)\{[a-zA-Z]+\}", base)):
            continue
        while pos < len(tokens):
            if tokens[pos] == "'":
                pos += 1
            elif tokens[pos] in ("_", "^") and pos+1 < len(tokens):
                arg = pos + 1
                end = group_end(tokens, arg) if tokens[arg] == "{" else arg
                if end is None: break
                # Numeric powers operate on the variable; state superscripts qualify it.
                if tokens[pos] == "^" and "".join(tokens[arg:end+1]).strip("{}").isdigit():
                    found.add(tuple(tokens[start:pos]))
                pos = end+1
            else:
                break
        if tokens[pos:pos+1] == ["("]:
            depth = 1
            end = pos+1
            while end < len(tokens) and depth:
                depth += (tokens[end] == "(") - (tokens[end] == ")")
                end += 1
            if not depth:
                found.update(indexed_symbols(tokens[pos+1:end-1]))
                pos = end
        found.add(tuple(tokens[start:pos]))
    return found


def quantity_leads(rows, tokens_by_id=None):
    """Inverted postings keep common letters linear in corpus size."""
    definitions, uses = defaultdict(list), defaultdict(list)
    for row in rows:
        tokens = tokens_by_id[row["id"]] if tokens_by_id is not None else notation(row["latex"])
        parts = [[]]
        depth = 0
        for token in tokens:
            if token == "=" and not depth:
                parts.append([])
            else:
                parts[-1].append(token)
            depth = max(0, depth + (token in ("{", "(")) - (token in ("}", ")")))
        lhs = tuple(parts[0])
        defined = len(parts)>1 and lhs in indexed_symbols(parts[0])
        if defined:
            definitions["".join(lhs)].append(row["id"])
        symbols = set()
        for part in parts[int(defined):]:
            symbols.update(indexed_symbols(part))
        for symbol in sorted(symbols):
            uses["".join(symbol)].append(row["id"])
    return dict(definitions=dict(definitions), uses=dict(uses))


def family_leads(graph, members):
    index = graph.get("symbol_index")
    if index is None:
        return [e for e in graph["leads"] if e["source"] in members or e["target"] in members]
    found = []
    for symbol, defs in index["definitions"].items():
        users = index["uses"].get(symbol, [])
        for source in members.intersection(defs):
            found.extend(dict(source=source,target=t,symbol=symbol) for t in users if t not in members)
        for target in members.intersection(users):
            found.extend(dict(source=s,target=target,symbol=symbol) for s in defs if s not in members)
    return found


def make_knowledge(data, topics, assignments, plan, methods, *, tokens_by_id=None):
    by_topic = check_topics(topics)
    if set(assignments) - set(by_topic):
        raise ValueError("公式索引引用不存在的知识点")
    by_family = {f["id"]: f for f in data["families"]}
    topic_of = {}
    for key, members in assignments.items():
        for member in members:
            if member in topic_of:
                raise ValueError("公式组重复定位：" + member)
            if member not in by_family:
                raise ValueError(f"知识点 {key} 引用失效公式组：{member}")
            topic_of[member] = key
    unassigned = sorted(set(by_family) - set(topic_of))
    family_of = {source: f["id"] for f in data["families"] for source in f["members"]}
    records = defaultdict(list)
    for row in data["rows"]:
        if page_conflict(row):
            continue
        sha = digest(row["latex"].encode())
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
        tokens = set(tokens_by_id[source] if tokens_by_id is not None else notation(record["latex"]))
        for mid, markers in method_tokens.items():
            if markers & tokens:
                method_of[family_of[source]].setdefault(mid, []).append(source)
    subtopic_of = {}
    patterns = {key: [(label, re.compile(pattern, re.I)) for label, pattern in
                      topic.get("subtopic_patterns", {}).items()] for key, topic in by_topic.items()}
    for family, key in topic_of.items():
        if patterns[key]:
            title = by_family[family]["title"]
            subtopic_of[family] = next((label for label, pattern in patterns[key] if pattern.search(title)),
                                       "其他公式")
    return dict(subtopic_of=subtopic_of, schema=1, methods={m["id"]:m for m in methods}, method_of=dict(method_of), topics=by_topic, topic_of=topic_of, unassigned=unassigned,
                anchors=anchors, unavailable=unavailable, relations=relations, routes=routes,
                leads=[], symbol_index=quantity_leads(data["rows"], tokens_by_id))
