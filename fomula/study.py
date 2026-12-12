"""Query the same content-addressed snapshot as the offline learning map."""
import argparse
import gzip
import json
import sys
import zlib
from pathlib import Path

from atlas_common import OUT, ROOT, configured_path, digest, fingerprint
from atlas.index import read_projection


def new_expression_count(data, exports):
    """Count published expression signatures absent from the reference snapshot."""
    from families import signature

    files = list(exports.glob("*.json"))
    if not files:
        raise ValueError("未找到逐篇公式导出")
    candidates = set()
    for file in files:
        raw = file.read_bytes()
        known = data["papers"].get(file.stem, {})
        if digest(raw) == known.get("fingerprint"):
            continue
        doc = json.loads(raw)
        if doc["export_schema_version"] != 3 or doc["paper_id"] != file.stem:
            raise ValueError(f"逐篇公式导出需核对：{file.name}")
        candidates.update(row["latex"] for row in doc["formulas"] if row["kind"] == "equation")
    if not candidates:
        return 0
    if "expressions" in data:
        return len({fingerprint(signature(expr)[0]) for expr in candidates} - set(data["expressions"]))
    baseline = {row["latex"] for row in data["rows"]}
    candidates -= baseline
    if not candidates:
        return 0
    return len({signature(expr)[0] for expr in candidates} - {signature(expr)[0] for expr in baseline})


def packet(data, kind, key, trust="execute"):
    graph = data["knowledge"]
    if kind == "failures":
        from trust import discovery_physics
        cards = discovery_physics(data, trust).get("lemmas", {})
        return dict(failures=[dict(lemma=name, premises=card["premises"], records=card["records"],
                                   assumptions=card["assumptions"], witness=card["counterexample"],
                                   solver=card["solver"])
                              for name, card in cards.items() if card.get("counterexample")
                              and (not key or key in (name, *card["records"], *card["premises"]))])
    if kind == "physics":
        from trust import discovery_physics
        return discovery_physics(data, trust)
    if kind == "list":
        return {name: [{k: v for k, v in item.items() if k in ("id", "title", "domain", "available")}
                       for item in graph[name].values()] for name in ("topics", "routes", "methods")}
    if kind == "symbol":
        from atlas.knowledge import quantity_leads
        index = graph.get("symbol_index") or quantity_leads(data["rows"])
        return dict(symbol=key, evidence="记号候选；需核对物理定义和条件", **{role:table.get(key, []) for role,table in index.items()})
    families = {f["id"]: f for f in data["families"]}
    rows = {r["id"]: r for r in data["rows"]}
    rows.update({m["key"]: m for m in data["models"]})
    if kind == "pending":
        # Project-maintained topic assignments are separate from the frozen transcriptions.
        return dict(unassigned=[dict(family=families[f], sources=[rows[m] for m in families[f]["members"]])
                                for f in graph["unassigned"] if key is None or f == key])
    if kind == "method":
        return dict(method=graph["methods"][key], families=[
            dict(id=f, title=families[f]["title"], topic=graph["topic_of"].get(f), evidence=members[key])
            for f,members in graph["method_of"].items() if key in members])
    if kind == "topic":
        topic = graph["topics"][key]
        topic_anchors = {name for name, ref in graph["anchors"].items()
                         if graph["topic_of"].get(ref["family"]) == key}
        related = {r["id"] for r in graph["relations"].values()
                   if topic_anchors.intersection(r["inputs"] + [r["output"]])}
        routes = [r for r in graph["routes"].values() if related.intersection(r["steps"])]
        return dict(topic=topic, routes=[r["id"] for r in routes],
                    unavailable_routes=[r["id"] for r in routes if not r["available"]],
                    next_topics=[t["id"] for t in graph["topics"].values() if key in t["prerequisites"]],
                    families=[dict(id=f,title=families[f]["title"], subtopic=graph.get("subtopic_of", {}).get(f)) for f,t in graph["topic_of"].items() if t==key])
    if kind == "family":
        node = families[key]
        links = [r for r in graph["relations"].values() if r["available"] and
                 any(graph["anchors"][a]["family"] == key for a in r["inputs"] + [r["output"]])]
        from atlas.knowledge import family_leads
        leads = family_leads(graph, set(node["members"]))
        result = dict(family=node, subtopic=graph.get("subtopic_of", {}).get(key), topic=graph["topic_of"].get(key), notation_leads=leads,
                      methods=graph["method_of"].get(key, {}))
        from inference_graph import inspect_family
        result.update(inspect_family(data.get("inference", {}), key))
        ids = set(node["members"]) | {e[k] for e in leads for k in ("source", "target")}
    else:
        route = graph["routes"][key]
        result = dict(route=route)
        links = [graph["relations"][s] for s in route["steps"]]
        ids = set()
    names = {a for r in links for a in r["inputs"] + [r["output"]]}
    anchors = {a: graph["anchors"][a] for a in sorted(names) if a in graph["anchors"]}
    ids.update(ref["record"] for ref in anchors.values())
    result.update(relations=links, anchors=anchors, unavailable={a:graph["unavailable"][a] for a in sorted(names-anchors.keys())},
                  sources={i:rows[i] for i in sorted(ids)}, papers={})
    for record in result["sources"].values():
        pid = record["paper"]
        result["papers"][pid] = data["papers"].get(pid) or record["citation"]
    return result


def check_claims(physics, kind, key):
    """Revalidate only queries that can return or use a derived claim."""
    claims = physics.get("claims", {})
    if not claims or kind not in ("family", "physics", "search"):
        return
    if kind == "family":
        relevant = {k for k,s in physics.get("signatures", {}).items() if s["family"] == key}
        if not any(relevant.intersection(c["premises"]) for c in claims.values()):
            return
    from inference_graph import engine_identity
    lock = engine_identity(ROOT)
    for name, claim in list(claims.items()):
        if not lock or claim.get("engine_lock") != lock:
            del claims[name]
            physics.setdefault("unavailable", {})[name] = "stale: 引擎锁不匹配"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="查询知识点、学习路线或公式组；输出含来源的 JSON")
    parser.add_argument("kind", choices=("research","list","topic","route","family","method","pending","new-count","physics","search","symbol","failures"))
    parser.add_argument("id", nargs="?")
    parser.add_argument("--snapshot", type=Path, help="重放指定的 .json.gz 版本")
    parser.add_argument("--input", action="append", default=[], help="可用的物理量，可重复")
    parser.add_argument("--output", help="求解目标物理量")
    parser.add_argument("--domain", help="要求的实验条件标识")
    parser.add_argument("--term", action="append", default=[], help="原文符号或关键词，可重复")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--include-unverified", action="store_true", help="显示待核转录及冲突来源供审阅")
    parser.add_argument("--context-pages", type=int, choices=(0,1,2), default=2)
    parser.add_argument("--record", help="按来源记录 ID 检索")
    parser.add_argument("--lemma", help="查询引理卡及其当前原式")
    parser.add_argument("--trust", choices=("discovery","candidate","execute","approved"))
    args = parser.parse_args()
    mode = args.trust or ("discovery" if args.kind=="search" else "execute")
    try:
        path = args.snapshot
        if not path or args.kind == "new-count":
            index = json.loads((OUT / "reverse-index.json").read_bytes())
            path = path or OUT / index["current_snapshot"]
        compressed = path.read_bytes()
        data = None
        if args.snapshot is None:
            sha = index["data_sha256"]
            if path.name != sha + ".json.gz":
                raise ValueError("发布索引与快照指纹不一致")
            data = read_projection(OUT, index, compressed, args.kind)
        if data is None:
            raw = gzip.decompress(compressed)
            sha = digest(raw)
            if path.name != sha + ".json.gz":
                raise ValueError("快照指纹不一致")
            data = json.loads(raw)
            if "knowledge" not in data:
                raise ValueError("此快照早于学习地图，请选择新版快照")
        check_claims(data.get("inference", {}), args.kind, args.id)
        if args.kind not in ("new-count", "research"):
            from trust import filter_snapshot
            data = filter_snapshot(data, args.include_unverified or args.kind in ("physics","search","failures"))
        if args.kind == "search":
            from inference_graph import search
            if not (args.term or args.input or args.output or args.record or args.lemma) or args.limit < 0:
                parser.error("search 需要关键词或物理量，以及非负的返回条数")
            result = search(data, args.input, args.output, args.domain, args.term, args.limit, include_unverified=args.include_unverified, radius=args.context_pages, record=args.record, lemma=args.lemma, trust=mode)
        elif args.kind == "research":
            host = configured_path("HOST_ROOT", "../host")
            if not (host / "discovery/review.py").is_file():
                raise ValueError("找不到研究查询模块，请检查 HOST_ROOT 下的 discovery/review.py")
            sys.path.insert(0, str(host))
            from discovery.review import lookup
            from discovery.sources import ROOT as host_root
            result = dict(project_research=lookup(host_root/"live",args.id,sha))
        elif args.kind == "new-count":
            exports = OUT / index["inputs"][0] / "web-organization/display-equations/by-paper"
            result = dict(newCount=new_expression_count(data, exports))
        else:
            result = packet(data, args.kind, args.id, mode)
        print(json.dumps(dict(snapshot=sha, **result), ensure_ascii=False, indent=2))
    except (KeyError, ValueError, OSError, EOFError, zlib.error, ImportError) as exc:
        parser.exit(1, f"查询失败：{exc}\n")
