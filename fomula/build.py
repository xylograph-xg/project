"""Build an offline, source-linked atlas from the OLED per-paper export contract."""
import argparse
import fcntl
import gzip
import hashlib
import json
import os
import sqlite3
import subprocess
from fractions import Fraction
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

from atlas_release import publish
from families import make_families
from knowledge import make_knowledge
from inference_graph import attach

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "../../process/fomula"
EXAMPLES = ROOT / "../../process/paper/reports/evidence/20261125-oled-corpus/examples"
VENDOR = ROOT / "vendor/katex"
CONTROL = ROOT / "../paper/infrastructure/data/formula-only-control.json"


def configured_corpus(control=CONTROL):
    folder = Path(json.loads(control.read_bytes())["folder"])
    return (control.parent / folder).resolve().parent


def relative(path):
    return os.path.relpath(path, OUT)


def link(path):
    return quote(relative(path)) if path and Path(path).is_file() else ""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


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


def assemble(corpus):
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
        doc = json.loads(raw)
        pid = doc["paper_id"]
        if doc["export_schema_version"] != 3 or pid != file.stem:
            raise ValueError(f"导出版本或论文标识需核对 {file.name}")
        meta = metadata.get(pid)
        papers[pid] = dict(title=doc["title"], doi=meta[1] if meta and meta[3] == doc["source_sha256"] else "",
                           pdf=link(doc["source_path"]), sha=doc["source_sha256"], export=link(file),
                           fingerprint=digest(raw), checked=len(doc["pages_checked"]), expected=len(doc["expected_pages"]),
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
            if page in doc["conflict_pages"] or record.get("page_conflict"):
                notes.append("同页回执存在冲突")
            if record.get("visual_review_required") or page in doc["visual_review_pages"]:
                notes.append("原页需视觉复核")
            if record.get("python_mapping_issues"):
                notes.append("代码映射待核对：" + ", ".join(record["python_mapping_issues"]))
            rows.append(dict(id=f"{pid}/{pos}", paper=pid, page=page, page_conflict=page in doc["conflict_pages"] or bool(record.get("page_conflict")),
                             visual_review_required=page in doc["visual_review_pages"] or bool(record.get("visual_review_required")),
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
        if digest(Path(pdf).read_bytes()) != sha:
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
    groups = make_families(rows, models, papers, rules)
    data = dict(schema=3, models=models, papers=papers, rows=rows, families=groups)
    topics, assignments, plan, methods = [json.loads((ROOT / name).read_bytes())
                                for name in ("topics.json", "topic-members.json", "learning-routes.json", "methods.json")]
    data["knowledge"] = make_knowledge(data, topics, assignments, plan, methods)
    for route in data["knowledge"]["routes"].values():
        name = route.get("research_index")
        if name:
            path = ROOT / name
            route["research_index"] = relative(path)
    data["inference"] = attach(data, ROOT)
    return data


PRESENTATION = {"@STYLE@": "style.css", "@SCRIPT@": "atlas.js", "@FAMILIES@": "families.js",
                "@STUDY@": "study.js", "@ORBIT@": "orbit.js", "@SPACE@": "space.js"}


def producer_files():
    names = ("atlas_release.py", "build.py", "families.py", "knowledge.py", "models.json", "family-rules.json",
             "topics.json", "topic-members.json", "learning-routes.json", "methods.json", "atlas.html",
             *PRESENTATION.values(), "vendor/katex/katex.min.js", "vendor/katex/katex.min.css")
    names += ("physical-signatures.json", "inference_graph.py", "math_binding.py", "trust.py", *sorted((ROOT / "derived-claims").glob("*.json")), *sorted((ROOT / "lemma-cards").glob("*.json")))
    return {relative(ROOT / name): digest((ROOT / name).read_bytes()) for name in names}


def git_output(*args):
    try:
        result = subprocess.run(["git", "--no-optional-locks", "-C", str(ROOT), *args],
                                capture_output=True, text=True)
    except FileNotFoundError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def research_inventory(path, routes):
    doc = json.loads(path.read_bytes())
    names = [item["path"] for item in doc.get("items", [])]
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
    sources = producer_files()
    revision = git_output("rev-parse", "HEAD")
    data = assemble(corpus)
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    version = digest(raw)
    snapshot = OUT / "snapshots" / (version + ".json.gz")
    snapshot.parent.mkdir(exist_ok=True)
    if not snapshot.exists():
        write(snapshot, gzip.compress(raw, mtime=0))
    html = (ROOT / "atlas.html").read_text()
    for token, value in PRESENTATION.items():
        html = html.replace(token, (ROOT / value).read_text())
    for name in ("katex.min.js", "katex.min.css"):
        if not (VENDOR / name).is_file():
            raise ValueError(f"缺少本地公式排版文件 {name}")
        html = html.replace("@" + name + "@", link(VENDOR / name))
    html = html.replace("@VERSION@", version).replace("@DATA@", raw.decode().replace("<", r"\u003c"))
    index = dict(project="fomula", current_snapshot=relative(snapshot), data_sha256=version, source=relative(ROOT / "build.py"), inputs=[relative(corpus),
                 relative(EXAMPLES),relative(ROOT / "models.json"), relative(ROOT / "family-rules.json"),
                 relative(ROOT / "topics.json"), relative(ROOT / "topic-members.json"), relative(ROOT / "learning-routes.json"), relative(ROOT / "methods.json")], items=[
                     dict(path="index.html", producer=relative(ROOT / "build.py"), consumer="本地浏览器"),
                     dict(path="snapshots/", producer=relative(ROOT / "build.py"), consumer="离线图谱与学习查询", consumer_sources=[relative(ROOT / "study.py")]),
                     dict(path=".build.lock", producer=relative(ROOT / "build.py"), consumer="并发构建互斥")])
    if (OUT / "previews").is_dir():
        index["items"].append(dict(path="previews/", producer="浏览器截图，取自 index.html",
                                   consumer="三维图谱预览", source=relative(ROOT / "space.js")))
    reasoning = OUT.parent / "reasoning"
    if (reasoning / "reverse-index.json").is_file():
        index["items"].append(dict(path=relative(reasoning / "reverse-index.json"), producer=relative(ROOT / "../reasoning/README.md"), consumer="公式学习路线与理论复算"))
    pilot = Path("../reasoning/research/2026-11-28")
    if (OUT / pilot / "report.html").is_file():
        index["items"].extend([
            dict(path=str(pilot / "report.html"), producer="项目理论选题调研及低偏压数值复算",
                 consumer="项目研究者", source=relative(ROOT / "../reasoning/quenching_pilot.py"),
                 entry=relative(ROOT / "README.md")),
            dict(path=str(pilot / "inputs"), producer="jsbangsund/low-bias-quenching",
                 revision="ce6f716cd873a0dc7d2a661e553905c0ba7ac14f",
                 consumer=relative(ROOT / "../reasoning/quenching_pilot.py"), report=str(pilot / "report.html")),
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
    if sources != producer_files() or revision != git_output("rev-parse", "HEAD"):
        raise ValueError("构建期间代码或配置改变，请重新运行")
    status = git_output("status", "--porcelain")
    index["build"] = dict(commit=revision, dirty=bool(status) if status is not None else None,
                          python=sys.version.split()[0], sha256=sources, html_sha256=html_hash)
    index["items"].extend([
        dict(path=".atlas-releases/", producer=relative(ROOT / "atlas_release.py"), consumer="图谱发布代次"),
        dict(path=".atlas-current", producer=relative(ROOT / "atlas_release.py"), consumer="index.html、reverse-index.json")])
    publish(OUT, {"reverse-index.json": json.dumps(index, ensure_ascii=False, indent=2).encode(),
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
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        sys.exit(f"图谱构建失败：{exc}")
