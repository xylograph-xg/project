"""Build an offline, source-linked atlas from the OLED per-paper export contract."""
import argparse
import fcntl
import gzip
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

from families import make_families
from knowledge import make_knowledge

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "../../process/fomula"
EXAMPLES = ROOT / "../../process/paper/reports/evidence/20261125-oled-corpus/examples"
VENDOR = ROOT / "vendor/katex"
DEFAULT = ROOT / "../../process/paper/archive-volume/paper-library/oled-formulas-20261125"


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
            rows.append(dict(id=f"{pid}/{pos}", paper=pid, page=page, label=record.get("equation_label"),
                             latex=record["latex"], title=record.get("topic") or "未命名公式", variables=record.get("variables") or [],
                             status=record.get("transcription_status") or "unknown", notes=notes, batch=record.get("source_batch"),
                             crop=link(record.get("crop_path")), scientific=record.get("scientific_verified") is True))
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
    rules = json.loads((ROOT / "family-rules.json").read_bytes())
    groups = make_families(rows, models, papers, rules)
    data = dict(schema=3, models=models, papers=papers, rows=rows, families=groups)
    topics, assignments, plan, methods = [json.loads((ROOT / name).read_bytes())
                                for name in ("topics.json", "topic-members.json", "learning-routes.json", "methods.json")]
    data["knowledge"] = make_knowledge(data, topics, assignments, plan, methods)
    return data


def build(corpus):
    data = assemble(corpus)
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    version = digest(raw)
    snapshot = OUT / "snapshots" / (version + ".json.gz")
    snapshot.parent.mkdir(exist_ok=True)
    if not snapshot.exists():
        write(snapshot, gzip.compress(raw, mtime=0))
    html = (ROOT / "atlas.html").read_text()
    for token, value in {"@STYLE@": "style.css", "@SCRIPT@": "atlas.js", "@FAMILIES@": "families.js", "@STUDY@": "study.js", "@ORBIT@": "orbit.js", "@SPACE@": "space.js"}.items():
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
    pilot = Path("research/2026-11-28")
    if (OUT / pilot / "report.html").is_file():
        index["items"].extend([
            dict(path=str(pilot / "report.html"), producer="项目理论选题调研及低偏压数值复算",
                 consumer="项目研究者", source=relative(ROOT / "quenching_pilot.py"),
                 entry=relative(ROOT / "README.md")),
            dict(path=str(pilot / "inputs"), producer="jsbangsund/low-bias-quenching",
                 revision="ce6f716cd873a0dc7d2a661e553905c0ba7ac14f",
                 consumer=relative(ROOT / "quenching_pilot.py"), report=str(pilot / "report.html")),
        ])
    for run_index in sorted((OUT / "research").glob("*/reverse-index.json")):
        index["items"].append(dict(path=relative(run_index), producer="各课题的研究记录", consumer="项目研究者"))
    write(OUT / "reverse-index.json", json.dumps(index, ensure_ascii=False, indent=2).encode())
    write(OUT / "index.html", html.encode())
    print(f"{len(data['papers'])} 份导出，{len(data['rows'])} 条公式，{len(data['models'])} 个整理示例，{len(data['families'])} 个公式组。\n{(OUT / 'index.html').resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path, default=DEFAULT, help="包含 formulas.sqlite3 和 web-organization 的目录")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        with (OUT / ".build.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            build(args.corpus.resolve())
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        sys.exit(f"图谱构建失败：{exc}")
