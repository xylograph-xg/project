"""Group published transcriptions while retaining each source and its physical labels."""
import re
from collections import defaultdict

from atlas_common import digest, fingerprint

# Keep control words atomic: dropping spaces in raw TeX could turn "\\mu x" into "\\mux".
TOKEN = re.compile(r"\\[a-zA-Z]+|\\[\s\S]|\s+|.", re.S)
LAYOUT = {r"\left", r"\right", r"\,", r"\!", r"\;", r"\:", r"\quad", r"\qquad", r"\ "}
INDICES = set("ijkl")
BOUND = {r"\sum", r"\prod"}
TEXT = {r"\text", r"\mbox", r"\operatorname", r"\mathrm", r"\begin", r"\end"}


def group_end(tokens, start):
    depth = 0
    for pos in range(start, len(tokens)):
        if tokens[pos] == "{":
            depth += 1
        elif tokens[pos] == "}":
            depth -= 1
            if depth == 0:
                return pos
    return None


def notation(latex):
    tokens = TOKEN.findall(latex.strip())
    result = []
    pos = 0
    while pos < len(tokens):
        t = tokens[pos]
        pos += 1
        if t.isspace() or t in LAYOUT:
            continue
        if t in TEXT and tokens[pos:pos+1] == ["{"]:
            end = group_end(tokens, pos)
            if end is not None:
                result.append(t + "".join(tokens[pos:end+1]))
                pos = end + 1
                continue
        result.append(t)
    # Strip sentence punctuation only at the end of a mathematical statement.
    if len(result) > 1 and result[-1] in {".", ","} and not latex.rstrip().endswith(r"\right."):
        result.pop()
    # Normalize braces around one script atom. Keep complex arguments intact.
    normalized = []
    pos = 0
    while pos < len(result):
        if result[pos] in {"_", "^"} and pos+3 < len(result) and result[pos+1] == "{" and result[pos+3] == "}":
            normalized.extend((result[pos], result[pos+2]))
            pos += 4
        else:
            normalized.append(result[pos])
            pos += 1
    return normalized


def signature(latex):
    return _signature(notation(latex))


def _signature(tokens):
    tokens = tokens.copy()
    positions = set()
    for pos, token in enumerate(tokens[:-1]):
        if token != "_":
            continue
        first = pos + 1
        if tokens[first] in INDICES:
            positions.add(first)
        elif tokens[first] == "{":
            end = group_end(tokens, first)
            if end is None:
                continue
            inner = tokens[first+1:end]
            if inner and all(t in INDICES or t == "," for t in inner):
                positions.update(n for n in range(first+1,end) if tokens[n] in INDICES)
            elif pos and tokens[pos-1] in BOUND and len(inner) >= 3 and inner[0] in INDICES and inner[1] == "=":
                positions.add(first+1)
    # Avoid capture by bare symbols, functions, nested binders or local scopes.
    binders = [pos for pos,t in enumerate(tokens) if t in BOUND]
    if binders:
        start = binders[0]
        simple_sum = (len(binders) == 1 and tokens[:start].count("=") == 1
                      and start > 0 and tokens[start-1] == "=" and tokens[start+1:start+2] == ["_"])
        if not simple_sum:
            return tuple(tokens), {}
        if tokens[start+2:start+3] == ["{"]:
            end = group_end(tokens, start+2)
            if end is None:
                return tuple(tokens), {}
        else:
            end = start + 2
        # A top-level +/- could end the binder's scope. Keep such expressions literal.
        if any(t in {"+","-","=",",",r"\int"} for t in tokens[end+1:]):
            return tuple(tokens), {}
        bound_name = next((tokens[p] for p in sorted(positions) if start < p <= end), None)
        if bound_name is None or bound_name in tokens[:start]:
            return tuple(tokens), {}
    outside = {t for pos,t in enumerate(tokens) if pos not in positions}
    mapping = {}
    for pos in sorted(positions):
        name = tokens[pos]
        if name not in outside:
            tokens[pos] = mapping.setdefault(name, f"<index{len(mapping)+1}>")
    return tuple(tokens), mapping


def source_key(paper, sha, latex):
    return (paper, sha, digest(latex.encode()))


def context_key(row, mapping):
    # Reuse a signature across papers only when both the named topic and variable
    # inventory agree. Definitions, including units and case, remain part of the key.
    title = " ".join(row["title"].split())
    variables = row.get("variables")
    if not variables or len(title) < 6 or title.lower() in {"formula", "equation", "未命名公式"}:
        return None
    items = variables.items() if isinstance(variables, dict) else ((name, "") for name in variables)
    roles = []
    for name, definition in items:
        if not isinstance(name, str) or not isinstance(definition, str):
            return None
        tokens = notation(name)
        roles.append((tuple(mapping.get(t, t) for t in tokens), definition.strip()))
    return title, tuple(sorted(roles))


def make_families(rows, models, papers, rules, *, pinned_ids=(), tokens_by_id=None, expressions=None):
    reviewed = {}
    for rule in rules:
        for member in rule["sources"]:
            key = (member["paper"], member["pdf_sha256"], member["latex_sha256"])
            if key in reviewed:
                raise ValueError("归并规则重复引用同一原式：" + str(key))
            reviewed[key] = rule
    sources = [(r["id"], r, papers[r["paper"]]["sha"]) for r in rows]
    sources.extend((m["key"], m, m["citation"]["sha"]) for m in models)
    buckets = defaultdict(list)
    unmatched = set(reviewed)
    for entry, row, sha in sources:
        tokens = notation(row["latex"])
        if tokens_by_id is not None:
            tokens_by_id[entry] = tokens
        form, mapping = _signature(tokens)
        if expressions is not None and "key" not in row:
            expressions.add(fingerprint(form))
        # Without a reviewed mapping, keep cross-paper notation in its own physical context.
        key = (row["paper"], sha, form)
        original = source_key(row["paper"], sha, row["latex"])
        unmatched.discard(original)
        rule = reviewed.get(original)
        buckets[key].append((entry, row, mapping, rule))
    if unmatched:
        raise ValueError("归并规则未命中原式：" + str(sorted(unmatched)))
    groups = {}
    contexts = defaultdict(list)
    for key, members in buckets.items():
        descriptors = {context_key(row, mapping) for _, row, mapping, _ in members}
        if len(descriptors) == 1 and None not in descriptors and not any(m[3] for m in members):
            contexts[(key[2], descriptors.pop())].append(key)
    def family_id(key):
        return fingerprint(key, ascii_only=True)

    # Keep a topic's original address when a second paper matches its context.
    shared = {}
    for context, keys in contexts.items():
        if len(keys) < 2:
            continue
        pinned = set(map(family_id, keys)).intersection(pinned_ids)
        if len(pinned) > 1:
            raise ValueError(f"同一跨文献公式组存在多个已定位标识：{sorted(pinned)}")
        identifier = next(iter(pinned)) if pinned else family_id(context)
        shared.update(dict.fromkeys(keys, identifier))
    for key, members in buckets.items():
        matches = {m[3]["key"]: m[3] for m in members if m[3]}
        if len(matches) > 1:
            raise ValueError("同一式形命中不兼容的归并规则：" + str(list(matches)))
        rule = next(iter(matches.values()), None)
        if rule and any(m[3] is None for m in members):
            missing = [entry for entry, _, _, match in members if match is None]
            raise ValueError(f"归并规则 {rule['key']} 含未声明成员：{missing}")
        identifier = rule["key"] if rule else shared.get(key) or family_id(key)
        family = groups.setdefault(identifier, dict(id=identifier, title=rule["title"] if rule else members[0][1]["title"],
            reason=rule["reason"] if rule else "", members=[]))
        if key in shared:
            family["reason"] = "不同条目的式形、主题和变量表匹配；适用条件仍需对照原文。"
        elif not rule and len(members) > 1:
            # Equal canonical forms differ only by their reversible index mappings.
            renamed = len({tuple(mapping.items()) for _,_,mapping,_ in members}) > 1
            family["reason"] = ("同一文献中，索引字母按首次出现的顺序一一对应，重复位置及运算保持一致。"
                                if renamed else "同一文献中原式一致，已统一数学空白、定界符尺寸及单符号上下标的括号。")
        if not rule and len({" ".join(row["title"].split()) for _, row, _, _ in members}) > 1:
            family["title"] = "同篇同式形 · 多个物理主题"
            family["reason"] = "仅按数学记法归组；各成员的物理主题分别列出，未认定为同一机理。"
        family["members"].extend(entry for entry,_,_,_ in members)
    actual = [source for group in groups.values() for source in group["members"]]
    if len(actual) != len(set(actual)) or set(actual) != {entry for entry, _, _ in sources}:
        raise ValueError("归并后来源未恰好覆盖一次")
    return sorted(groups.values(), key=lambda g: (-len(g["members"]),g["title"],g["id"]))
