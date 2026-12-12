"""Build an offline, source-linked atlas from the OLED per-paper export contract."""
import argparse
import base64
import fcntl
import gzip
import json
import os
import sqlite3
import subprocess
import sys
import zlib
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote, unquote

from atlas_common import ROOT, OUT, PROCESS, configured_path, digest, file_digest, reasoning_path
from atlas.index import compact, projections
from atlas.knowledge import make_knowledge
from atlas.release import publish, write
from families import make_families
from inference_graph import attach
from trust import CONFLICT_NOTE, REVIEW_NOTE

EXAMPLES = configured_path("FOMULA_EXAMPLES", PROCESS / "paper/reports/evidence/20261125-oled-corpus/examples")
WEB = ROOT / "web"
VENDOR = ROOT / "vendor/katex"
CONTROL = configured_path("FOMULA_CONTROL", "../paper/infrastructure/data/formula-only-control.json")


def configured_corpus(control=CONTROL):
    folder = Path(json.loads(control.read_bytes())["folder"])
    return (control.parent / folder).resolve().parent


def relative(path):
    return os.path.relpath(path, OUT)


def link(path):
    return quote(relative(path)) if path and Path(path).is_file() else ""


def review_key(record):
    return tuple(record.get(k) for k in ("paper_id", "source_batch", "pdf_page", "latex", "crop_path"))


def approved_formulas(doc):
    if not doc.get("training_review_sha256") or doc.get("training_status") != "has_verified_latex":
        return set()
    return {review_key(item) for item in doc.get("training_formulas", [])}


def attach_page_reviews(rows, papers):
    """Bind the latest cumulative review to an exact, unique source location."""
    reviews = sorted((OUT / "research").glob("review-*/review.json"))
    if not reviews:
        return
    ledger = reviews[-1]
    keys = ("paper", "pdf_sha256", "page", "label", "latex_sha256")
    sources = {}
    for row in rows:
        key = (row["paper"], papers[row["paper"]]["sha"], row["page"], row["label"], digest(row["latex"].encode()))
        sources.setdefault(key, []).append(row)
    for entry in json.loads(ledger.read_bytes()):
        matches = sources.get(tuple(entry.get(k) for k in keys), [])
        if len(matches) != 1:
            continue
        crop = ledger.parent / (entry.get("evidence") or "")
        checked = entry.get("visual") == "已与原页核符" and crop.is_file()
        matches[0]["page_review"] = dict(checked=checked, verdict=entry.get("visual"),
            ledger=relative(ledger), evidence=link(crop), evidence_sha256=digest(crop.read_bytes()) if checked else None)


def previous_exports(sources):
    """Reuse only verified, unchanged export conversions. Refresh mutable metadata below."""
    index = OUT / "reverse-index.json"
    if not index.exists():
        return {}
    try:
        prior = json.loads(index.read_bytes())
        for name in ("build.py", "trust.py", "atlas_common.py"):
            key = relative(ROOT / name)
            if prior["build"]["sha256"].get(key) != sources[key]:
                return {}
        raw = gzip.decompress((OUT / prior["current_snapshot"]).read_bytes())
        if digest(raw) != prior["data_sha256"]:
            raise ValueError("上次快照指纹不一致")
        data = json.loads(raw)
        grouped = defaultdict(list)
        for row in data["rows"]:
            row.pop("page_review", None)
            grouped[row["paper"]].append(row)
        return {pid:(paper, grouped[pid]) for pid,paper in data["papers"].items()}
    except (OSError, ValueError, KeyError, EOFError, zlib.error) as exc:
        print(f"无法复用上次快照，重新解析导出：{exc}", file=sys.stderr)
        return {}


def reuse_export(previous, file, sha, meta):
    if not previous:
        return False
    paper, rows = previous
    if paper["fingerprint"] != sha or paper["export"] != quote(relative(file)):
        return False
    if not all(url and (OUT / unquote(url)).is_file() for url in [paper["pdf"], *(r["crop"] for r in rows)]):
        return False
    paper["doi"] = meta[1] if meta and meta[3] == paper["sha"] else ""
    return True


def assemble(corpus, *, previous=None, expressions=None):
    folder = corpus / "web-organization/display-equations/by-paper"
    files = sorted(folder.glob("*.json"))
    if not files:
        raise ValueError(f"没有单篇导出，请检查文献盘及输入目录 {folder}")
    db = sqlite3.connect((corpus / "formulas.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    with db:
        metadata = {pid: (title, doi, pdf, sha) for pid, title, doi, pdf, sha in db.execute(
            "SELECT id,title,doi,source_path,source_sha256 FROM papers")}
    db.close()
    papers, rows = {}, []
    for file in files:
        raw = file.read_bytes()
        sha = digest(raw)
        cached = previous.get(file.stem) if previous else None
        if reuse_export(cached, file, sha, metadata.get(file.stem)):
            papers[file.stem] = cached[0]
            rows.extend(cached[1])
            continue
        doc = json.loads(raw)
        pid = doc["paper_id"]
        if doc["export_schema_version"] != 3 or pid != file.stem:
            raise ValueError(f"导出版本或论文标识需核对 {file.name}")
        meta = metadata.get(pid)
        papers[pid] = dict(title=doc["title"], doi=meta[1] if meta and meta[3] == doc["source_sha256"] else "",
                           pdf=link(doc["source_path"]), sha=doc["source_sha256"], export=link(file),
                           fingerprint=sha, checked=len(doc["pages_checked"]), expected=len(doc["expected_pages"]),
                           complete=doc["complete"], count=len(doc["formulas"]))
        approved = approved_formulas(doc)
        papers[pid].update(training_status=doc.get("training_status"), topic_status=doc.get("topic_status"),
                           training_review_sha256=doc.get("training_review_sha256"), verified_count=len(approved),
                           missing_pages=doc.get("missing_pages"), failed_batches_at_export=doc.get("failed_batches_at_export"))
        for pos, record in enumerate(doc["formulas"]):
            if record["paper_id"] != pid or record["kind"] != "equation":
                raise ValueError(f"公式归属需核对 {file.name} #{pos}")
            page = record["pdf_page"]
            notes = [str(record[k]) for k in ("visual_review_reason","external_review_reason","python_review_reason")
                     if record.get(k)]
            conflict = page in doc["conflict_pages"] or bool(record.get("page_conflict"))
            visual = page in doc["visual_review_pages"] or bool(record.get("visual_review_required"))
            if conflict:
                notes.append(CONFLICT_NOTE)
            if visual:
                notes.append(REVIEW_NOTE)
            if record.get("python_mapping_issues"):
                notes.append("代码映射待核对：" + ", ".join(record["python_mapping_issues"]))
            rows.append(dict(id=f"{pid}/{pos}", paper=pid, page=page, page_conflict=conflict,
                             visual_review_required=visual,
                             label=record.get("equation_label"),
                             python_lhs=record.get("python_lhs"), python_rhs=record.get("python_rhs"),
                             python_status=record.get("python_status"), python_mapping_issues=record.get("python_mapping_issues", []),
                             latex=record["latex"], title=record.get("topic") or "未命名公式", variables=record.get("variables") or [],
                             status=record.get("transcription_status") or "unknown", notes=notes, batch=record.get("source_batch"),
                             crop=link(record.get("crop_path")), scientific=review_key(record) in approved))
    attach_page_reviews(rows, papers)
    models = json.loads((ROOT / "models.json").read_bytes())
    examples = {ex["name"]: ex for ex in json.loads((EXAMPLES / "formulas.json").read_bytes())}
    for model in models:
        ex = examples[model["example"]]
        pid = ex["paper"]
        title, doi, pdf, sha = metadata[pid]
        if file_digest(Path(pdf)) != sha:
            raise ValueError(f"模型示例的 PDF 指纹不一致 {pid}")
        paper = dict(title=title, doi=doi, pdf=link(pdf), sha=sha)
        crop = link(EXAMPLES / ex["image"])
        if not crop:
            raise ValueError(f"缺少示例裁图 {ex['image']}")
        model.update(paper=pid, citation=paper, latex=ex["latex"], label=ex["equation"],
                     page=int(ex["region"][1:5]), crop=crop, tests=ex["tests"], region=ex["region"],
                     exampleSource=link(EXAMPLES / "formulas.json"))
        for study in model.values():
            if isinstance(study, dict) and "entry" in study:
                for part in (study, study.get("material_test", {})):
                    for field in ("entry", "index", "partition_entry"):
                        if field in part:
                            part[field] = link(ROOT / part[field])
    rules = json.loads((ROOT / "family-rules.json").read_bytes())
    topics, assignments, plan, methods = [json.loads((ROOT / name).read_bytes())
                                for name in ("topics.json", "topic-members.json", "learning-routes.json", "methods.json")]
    pinned = {key for members in assignments.values() for key in members}
    tokens = {}
    groups = make_families(rows, models, papers, rules, pinned_ids=pinned,
                           tokens_by_id=tokens, expressions=expressions)
    data = dict(schema=3, models=models, papers=papers, rows=rows, families=groups)
    data["knowledge"] = make_knowledge(data, topics, assignments, plan, methods, tokens_by_id=tokens)
    for route in data["knowledge"]["routes"].values():
        name = route.get("research_index")
        if name:
            path = ROOT / name
            route["research_index"] = relative(path)
    data["inference"] = attach(data, ROOT)
    return data


PRESENTATION = {"@STYLE@": "style.css", "@SCRIPT@": "atlas.js", "@FAMILIES@": "families.js",
                "@STUDY@": "study.js", "@ORBIT@": "orbit.js", "@SPACE@": "space.js"}


def producer_state():
    names = (
        "atlas_common.py", "build.py", "families.py", "inference_graph.py", "trust.py",
        *sorted((ROOT / "atlas").glob("*.py")),
        "models.json", "family-rules.json", "topics.json", "topic-members.json",
        "learning-routes.json", "methods.json", "physical-signatures.json",
        WEB / "atlas.html", *(WEB / name for name in PRESENTATION.values()),
        VENDOR / "katex.min.js", VENDOR / "katex.min.css",
        *sorted((ROOT / "derived-claims").glob("*.json")),
        *sorted((ROOT / "lemma-cards").glob("*.json")),
    )
    state = {}
    for name in names:
        path = ROOT / name
        st = path.stat()
        state[path] = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    return state


def producer_files(state=None):
    return {relative(path): file_digest(path) for path in (state or producer_state())}


def git_output(*args):
    try:
        result = subprocess.run(["git", "--no-optional-locks", "-C", str(ROOT), *args],
                                capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Git 元数据不可用：{exc}", file=sys.stderr)
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def research_inventory(path, routes):
    doc = json.loads(path.read_bytes())
    names = [item if isinstance(item, str) else item["path"] for item in doc.get("items", [])]
    names.extend(doc.get("outputs", []))
    for key in ("report", "verification", "results"):
        if isinstance(doc.get(key), str):
            names.append(doc[key])
    for check in doc.get("example_checks", []):
        file = path.parent / check["file"]
        names.append(check["file"])
        if check["route"] in routes and file.is_file():
            expected = routes[check["route"]]["example"]["expected"][check["quantity"]]["value"]
            measured = json.loads(file.read_bytes())[check["field"]]
            if float(Fraction(str(measured))) != expected:
                raise ValueError(f"{check['route']} 的教学算例与 {file.name} 中 {check['field']} 不一致")
    names = sorted(set(names))
    return dict(declared=len(names), missing=[n for n in names if not (path.parent / n).exists()])


def build(corpus):
    state = producer_state()
    sources = producer_files(state)
    revision = git_output("rev-parse", "HEAD")
    expressions = set()
    data = assemble(corpus, previous=previous_exports(sources), expressions=expressions)
    raw = compact(data)
    version = digest(raw)
    snapshot = OUT / "snapshots" / (version + ".json.gz")
    snapshot.parent.mkdir(exist_ok=True)
    if snapshot.exists():
        compressed = snapshot.read_bytes()
        if gzip.decompress(compressed) != raw:
            raise ValueError("已有快照损坏，请核对 " + snapshot.name)
    else:
        compressed = gzip.compress(raw, mtime=0)
        write(snapshot, compressed)
    cache = projections(data, expressions)
    html = (WEB / "atlas.html").read_text()
    for token, value in PRESENTATION.items():
        html = html.replace(token, (WEB / value).read_text())
    for name in ("katex.min.js", "katex.min.css"):
        if not (VENDOR / name).is_file():
            raise ValueError(f"缺少本地公式排版文件 {name}")
        html = html.replace("@" + name + "@", link(VENDOR / name))
    html = html.replace("@VERSION@", version).replace("@DATA@", base64.b64encode(compressed).decode("ascii"))
    index = dict(project="fomula", current_snapshot=relative(snapshot), data_sha256=version, source=relative(ROOT / "build.py"), inputs=[relative(corpus),
                 relative(EXAMPLES),relative(ROOT / "models.json"), relative(ROOT / "family-rules.json"),
                 relative(ROOT / "topics.json"), relative(ROOT / "topic-members.json"), relative(ROOT / "learning-routes.json"), relative(ROOT / "methods.json")], items=[
                     dict(path="index.html", producer=relative(ROOT / "build.py"), consumer="本地浏览器"),
                     dict(path="snapshots/", producer=relative(ROOT / "build.py"), consumer="离线图谱与学习查询", consumer_sources=[relative(ROOT / "study.py")]),
                     dict(path=".build.lock", producer=relative(ROOT / "build.py"), consumer="并发构建互斥")])
    if (OUT / "source-storage-20261128.json").is_file():
        index["items"].append(dict(path="source-storage-20261128.json",
                                   producer="本地工作区维护", consumer="Git 历史对象和 Python 缓存定位"))
    if (OUT / "previews").is_dir():
        index["items"].append(dict(path="previews/", producer="浏览器截图，取自 index.html",
                                   consumer="三维图谱预览", source=relative(WEB / "space.js")))
    reasoning = configured_path("REASONING_OUT", PROCESS / "reasoning", reasoning_path("../reasoning"))
    if (reasoning / "reverse-index.json").is_file():
        index["items"].append(dict(path=relative(reasoning / "reverse-index.json"), producer=relative(reasoning_path("../reasoning/README.md")), consumer="公式学习路线与理论复算"))
    pilot = Path(relative(reasoning / "research/2026-11-28"))
    if (OUT / pilot / "report.html").is_file():
        index["items"].extend([
            dict(path=str(pilot / "report.html"), producer="项目理论选题调研及低偏压数值复算",
                 consumer="项目研究者", source=relative(reasoning_path("../reasoning/quenching_pilot.py")),
                 entry=relative(ROOT / "README.md")),
            dict(path=str(pilot / "inputs"), producer="jsbangsund/low-bias-quenching",
                 revision="ce6f716cd873a0dc7d2a661e553905c0ba7ac14f",
                 consumer=relative(reasoning_path("../reasoning/quenching_pilot.py")), report=str(pilot / "report.html")),
        ])
    html_hash = digest(html.encode())
    linked = {route["research_index"] for route in data["knowledge"]["routes"].values() if route.get("research_index")}
    indexes = {path.resolve() for path in (OUT / "research").glob("*/reverse-index.json")}
    indexes.update((OUT / name).resolve() for name in linked if (OUT / name).is_file())
    for run_index in sorted(indexes):
        name = relative(run_index)
        inventory = research_inventory(run_index, data["knowledge"]["routes"])
        receipt = run_index.parent / "verification.json"
        if name in linked and receipt.is_file():
            check = json.loads(receipt.read_bytes())
            inventory["page_verification_current"] = (check.get("snapshot") == version and
                                                      check.get("page_sha256") == html_hash)
        index["items"].append(dict(path=name, producer="各课题的研究记录", consumer="项目研究者", **inventory))
        linked.discard(name)
    pdf_ids = {}
    for pid, paper in data["papers"].items():
        if paper["sha"]:
            pdf_ids.setdefault(paper["sha"], []).append(pid)
    index["shared_pdf_ids"] = {sha: ids for sha, ids in pdf_ids.items() if len(ids) > 1}
    index["missing_research_indexes"] = sorted(linked)
    index["projections"] = dict(snapshot=version, gzip_sha256=digest(compressed),
                                families_sha256=sources[relative(ROOT / "families.py")],
                                **{name:digest(blob) for name,blob in cache.items()})
    index["items"].extend(dict(path=name, producer=relative(ROOT / "atlas/index.py"),
                               consumer=relative(ROOT / "study.py")) for name in cache)
    status = git_output("status", "--porcelain")
    if revision != git_output("rev-parse", "HEAD") or state != producer_state():
        raise ValueError("构建期间代码或配置改变，请重新运行")
    index["build"] = dict(commit=revision, dirty=bool(status) if status is not None else None,
                          python=sys.version.split()[0], sha256=sources, html_sha256=html_hash)
    index["items"].extend([
        dict(path=".atlas-releases/", producer=relative(ROOT / "atlas/release.py"), consumer="图谱发布代次"),
        dict(path=".atlas-current", producer=relative(ROOT / "atlas/release.py"), consumer="index.html、reverse-index.json")])
    publish(OUT, {**cache, "reverse-index.json": json.dumps(index, ensure_ascii=False, indent=2).encode(),
                  "index.html": html.encode()})
    print(f"{len(data['papers'])} 份导出，{len(data['rows'])} 条公式，{len(data['models'])} 个整理示例，{len(data['families'])} 个公式组。\n{OUT.resolve() / 'index.html'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path, help="包含 formulas.sqlite3 和 web-organization 的目录")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        with (OUT / ".build.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            build(args.corpus.resolve() if args.corpus else configured_corpus())
    except (OSError, ValueError, KeyError, sqlite3.Error, EOFError, zlib.error) as exc:
        sys.exit(f"图谱构建失败：{exc}")
