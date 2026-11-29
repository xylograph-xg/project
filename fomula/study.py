"""Query the same content-addressed snapshot as the offline learning map."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "../../process/fomula"


def packet(data, kind, key):
    graph = data["knowledge"]
    if kind == "list":
        return {name: [{k: v for k, v in item.items() if k in ("id", "title", "domain", "available")}
                       for item in graph[name].values()] for name in ("topics", "routes", "methods")}
    families = {f["id"]: f for f in data["families"]}
    rows = {r["id"]: r for r in data["rows"]}
    rows.update({m["key"]: m for m in data["models"]})
    if kind == "pending":
        # Project-maintained topic assignments are separate from the frozen transcriptions.
        return dict(unassigned=[dict(family=families[f], sources=[rows[m] for m in families[f]["members"]])
                                for f in graph["unassigned"]])
    if kind == "method":
        return dict(method=graph["methods"][key], families=[
            dict(id=f, title=families[f]["title"], topic=graph["topic_of"].get(f), evidence=members[key])
            for f,members in graph["method_of"].items() if key in members])
    if kind == "topic":
        topic = graph["topics"][key]
        related = {r["id"] for r in graph["relations"].values() if r["available"] and
                   any(graph["topic_of"].get(graph["anchors"][a]["family"]) == key for a in r["inputs"]+[r["output"]])}
        return dict(topic=topic, routes=[r["id"] for r in graph["routes"].values() if related.intersection(r["steps"])],
                    next_topics=[t["id"] for t in graph["topics"].values() if key in t["prerequisites"]],
                    families=[dict(id=f,title=families[f]["title"]) for f,t in graph["topic_of"].items() if t==key])
    if kind == "family":
        node = families[key]
        links = [r for r in graph["relations"].values() if r["available"] and
                 any(graph["anchors"][a]["family"] == key for a in r["inputs"] + [r["output"]])]
        leads = [e for e in graph["leads"] if e["source"] in node["members"] or e["target"] in node["members"]]
        result = dict(family=node, topic=graph["topic_of"].get(key), notation_leads=leads,
                      methods=graph["method_of"].get(key, {}))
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
        result["papers"][pid] = record.get("citation") or data["papers"][pid]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="查询知识点、学习路线或公式组；输出含来源的 JSON")
    parser.add_argument("kind", choices=("list","topic","route","family","method","pending"))
    parser.add_argument("id", nargs="?")
    parser.add_argument("--snapshot", type=Path, help="重放指定的 .json.gz 版本")
    args = parser.parse_args()
    try:
        path = args.snapshot
        if not path:
            index = json.loads((OUT / "reverse-index.json").read_bytes())
            path = OUT / index["current_snapshot"]
        raw = gzip.decompress(path.read_bytes())
        sha = hashlib.sha256(raw).hexdigest()
        if path.name != sha + ".json.gz":
            raise ValueError("快照指纹不一致")
        data = json.loads(raw)
        if "knowledge" not in data:
            raise ValueError("此快照早于学习地图，请选择新版快照")
        result = packet(data, args.kind, args.id)
        print(json.dumps(dict(snapshot=sha, **result), ensure_ascii=False, indent=2))
    except (KeyError, ValueError, OSError, EOFError) as exc:
        parser.exit(1, f"查询失败：{exc}\n")
