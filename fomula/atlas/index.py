"""Optional current-generation projections. Frozen .json.gz files stay self-contained."""
import gzip
import json

from atlas_common import ROOT, digest, file_digest


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def projections(data, expressions):
    # Routes only reference anchors. Trust filtering also needs all signature sources.
    graph = data["knowledge"]
    records = {a["record"] for a in graph["anchors"].values()}
    records.update(s["record"] for s in data["inference"]["signatures"].values())
    rows = [r for r in data["rows"] if r["id"] in records]
    lookup = dict(rows=rows, models=data["models"], inference=data["inference"],
                  papers={r["paper"]: data["papers"][r["paper"]] for r in rows},
                  families=[], knowledge={k:graph[k] for k in (
                      "topics", "routes", "methods", "anchors", "relations", "unavailable")})
    lookup["knowledge"].update(unassigned=[], method_of={})
    counts = dict(papers={k:{"fingerprint":v["fingerprint"]} for k,v in data["papers"].items()},
                  expressions=sorted(expressions))
    return {"lookup.json.gz": gzip.compress(compact(lookup), mtime=0),
            "expressions.json.gz": gzip.compress(compact(counts), mtime=0)}


def read_projection(out, index, compressed, kind):
    if kind in ("list", "route", "physics", "failures", "research"):
        name = "lookup.json.gz"
    elif kind == "new-count":
        name = "expressions.json.gz"
    else:
        return None
    cache = index.get("projections", {})
    if cache.get("snapshot") != index["data_sha256"] or cache.get("gzip_sha256") != digest(compressed):
        return None
    if kind == "new-count" and cache.get("families_sha256") != file_digest(ROOT / "families.py"):
        return None
    try:
        blob = (out / name).read_bytes()
    except OSError:
        return None
    # A concurrent publish may already have switched the public links.
    if digest(blob) != cache.get(name):
        return None
    return json.loads(gzip.decompress(blob))
