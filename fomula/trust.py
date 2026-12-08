"""Visibility of transcription evidence; symbolic inference has its own fingerprint gate."""


def page_conflict(row):
    return bool(row.get("page_conflict") or "同页回执存在冲突" in row.get("notes", []))


def needs_check(row):
    return (row.get("visual_review_required") or "原页需视觉复核" in row.get("notes", [])
            or row.get("status") == "needs_review")


def query_view(data, include_unverified=False):
    """Filter a deserialized query snapshot, including indirect route and family references."""
    data = dict(data)
    graph = data["knowledge"] = dict(data["knowledge"])
    physics = dict(data.get("inference", {}))
    if physics:
        data["inference"] = physics
        physics["unavailable"] = dict(physics.get("unavailable", {}))
    conflicts = {r["id"] for r in data["rows"] if page_conflict(r)}
    signatures = dict(physics.get("signatures", {}))
    if physics:
        physics["signatures"] = signatures
    for key in list(signatures):
        if signatures[key]["record"] in conflicts:
            del signatures[key]
            physics.setdefault("unavailable", {})[key] = "原页归属冲突"
    if physics:
        physics["lemmas"] = {k:c for k,c in physics.get("lemmas", {}).items() if c["premises"].keys() <= signatures.keys()}
        physics["claims"] = {k:c for k,c in physics["claims"].items() if c["premises"].keys() <= signatures.keys()}
    if include_unverified:
        return data
    checked = {s["record"] for s in signatures.values()}
    hidden = conflicts | {r["id"] for r in data["rows"] if needs_check(r)
                          and not r.get("scientific") and r["id"] not in checked}
    if not hidden:
        return data
    data["rows"] = [r for r in data["rows"] if r["id"] not in hidden]
    retained = []
    for family in data["families"]:
        members = [m for m in family["members"] if m not in hidden]
        if members:
            retained.append(dict(family, members=members))
    data["families"] = retained
    ids = {f["id"] for f in retained}
    for field in ("topic_of", "subtopic_of"):
        graph[field] = {k:v for k,v in graph.get(field, {}).items() if k in ids}
    graph["unassigned"] = [k for k in graph["unassigned"] if k in ids]
    graph["method_of"] = {k:{m:[r for r in rows if r not in hidden] for m,rows in methods.items()
                             if any(r not in hidden for r in rows)}
                          for k,methods in graph["method_of"].items() if k in ids}
    graph["anchors"] = dict(graph["anchors"])
    graph["unavailable"] = dict(graph["unavailable"])
    graph["relations"] = {k:dict(v) for k,v in graph["relations"].items()}
    graph["routes"] = {k:dict(v) for k,v in graph["routes"].items()}
    for name, anchor in list(graph["anchors"].items()):
        if anchor["record"] in hidden:
            del graph["anchors"][name]
            graph["unavailable"][name] = "转录待核对，未作为前提"
    for edge in graph["relations"].values():
        edge["available"] = all(k in graph["anchors"] for k in edge["inputs"]+[edge["output"]])
    for route in graph["routes"].values():
        route["available"] = all(graph["relations"][k]["available"] for k in route["steps"])
    graph["leads"] = [e for e in graph.get("leads", []) if hidden.isdisjoint((e["source"], e["target"]))]
    if "symbol_index" in graph:
        graph["symbol_index"] = {
            role: {s:visible for s,ids in symbols.items() if (visible := [i for i in ids if i not in hidden])}
            for role,symbols in graph["symbol_index"].items()
        }
    return data


def discovery_physics(data, mode):
    graph = dict(data.get("inference", {}))
    allowed = {r["id"] for r in data["rows"] if not page_conflict(r)
               and (mode!="approved" or r.get("scientific"))}
    specs = {k:s for k,s in graph.get("signatures", {}).items() if s["record"] in allowed
             and (mode!="execute" or s.get("math_binding",{}).get("passed"))}
    graph["signatures"] = specs
    executable = {k for k,s in specs.items() if s.get("math_binding",{}).get("passed")}
    for field in ("claims", "lemmas"):
        graph[field] = {k:c for k,c in graph.get(field, {}).items() if c["premises"].keys() <= executable}
    graph["trust_mode"] = mode
    return graph
