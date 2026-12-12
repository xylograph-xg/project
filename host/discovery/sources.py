"""Read published sources only. The pilot keeps an independent copy for replay."""

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import gzip
import hmac
import time
import json
import os
import tempfile

from atlas_common import digest as sha, file_digest
from inference_graph import fingerprint, search
from study import OUT
from trust import filter_snapshot

from .physics import require

ROOT = OUT.resolve().parent / "host"
PRIOR = OUT / "research/exciton-energy-statistics"
CHECK_TTL = 3 * 3600
PAPER = "30ae3dfe-446c-4869-91b4-c932d3ac25d0"
IDS = [PAPER + "/" + str(n) for n in (27, 44, 46)]
FILES = ("questions.md", "decision.json", "report.md", "checks.json", "verification.json", "literature.md")


def save(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def originals_due(home):
    """Only decide when to reread originals. Never authorize use of the cache here."""
    from .review import mac

    try:
        version = json.loads((OUT / "reverse-index.json").read_bytes())["data_sha256"]
        record = json.loads((home / "source-check.json").read_bytes())
        body = record["body"]
        return not (
            body["identity"]["snapshot"] == version
            and 0 <= time.time() - body["at"] < CHECK_TTL - 3600
            and hmac.compare_digest(record["mac"], mac(home, body))
        )
    except (OSError, ValueError, KeyError, TypeError):
        return True


def verify_files(home, paper, version, require_original=False):
    from .review import mac

    path = home / "source-check.json"
    identity = dict(snapshot=version, paper=PAPER, pdf=paper["sha"], export=paper["fingerprint"])
    live = home == ROOT / "live"
    signed = None
    if live:
        try:
            record = json.loads(path.read_bytes())
            body = record["body"]
            if (hmac.compare_digest(record["mac"], mac(home, body))
                    and body["identity"] == identity and 0 <= time.time() - body["at"] < CHECK_TTL):
                signed = body
        except (OSError, ValueError, KeyError, TypeError):
            pass

    export_path, pdf_path = OUT / paper["export"], OUT / paper["pdf"]

    def stamps():
        result = []
        for source in (export_path, pdf_path):
            info = source.stat()
            result.append([info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns])
        return result

    before = None
    try:
        before = stamps() if live else None
        unchanged = signed and signed.get("files") == before
        if unchanged and not require_original:
            return None
        export = export_path.read_bytes()
        pdf_hash = file_digest(pdf_path)
        if live:
            require(before == stamps(), "读取期间原件变更，等待复核")
    except PermissionError:
        if require_original or not live or not path.exists():
            raise
        require(signed and (not before or signed.get("files", before) == before),
                "本地原件校验记录已过期或签名失效，等待桌面复核")
        return None
    require(sha(export) == paper["fingerprint"] and pdf_hash == paper["sha"],
            "原式导出或 PDF 已变，需重建快照")
    if live and (not unchanged or time.time() - signed["at"] >= CHECK_TTL - 3600):
        signed = dict(identity=identity, at=time.time(), files=before)
        save(path, json.dumps(dict(body=signed, mac=mac(home, signed, True))).encode())
    return export


@lru_cache(maxsize=1)
def _atlas(version, compressed):
    """Cache only the verified projection, keyed by the exact snapshot bytes."""
    raw = gzip.decompress(compressed)
    require(sha(raw) == version, "图谱快照变更")
    data = filter_snapshot(json.loads(raw), True)
    paper = data["papers"][PAPER]
    rows = []
    for key in IDS:
        hits = search(data, [], None, None, [], 2, record=key, radius=1, trust="discovery")["lexical_hits"]
        require(len(hits) == 1 and not hits[0]["page_conflict"], "缺少唯一可回查来源")
        row = hits[0]
        require(
            (row["page"], row["label"]) == [(48, "(3.16)"), (109, "(7.7)"), (109, "(7.8)")][len(rows)],
            "原式位置漂移，请复核桥接关系",
        )
        rows.append(
            {
                k: row[k]
                for k in (
                    "record",
                    "latex",
                    "latex_sha256",
                    "page",
                    "label",
                    "title",
                    "variables",
                    "family",
                    "pdf_sha256",
                    "blockers",
                    "approved",
                )
            }
        )
    return paper, rows


# Bind the on-disk projection to the implementations loaded by this process.
_PROJECTION_CODE = {p.name: sha(p.read_bytes()) for p in (
    Path(__file__), Path(search.__code__.co_filename), Path(filter_snapshot.__code__.co_filename),
    Path(fingerprint.__code__.co_filename),
)}


def _projection(home, version, compressed):
    """Reuse the signed extraction across short-lived workers, never the prior or PDF checks."""
    from .review import mac
    if home != ROOT / "live":
        return deepcopy(_atlas(version, compressed))
    path = home / "source-view.json"
    identity = dict(version=version, compressed=sha(compressed), code=_PROJECTION_CODE)
    try:
        record = json.loads(path.read_bytes())
        body = record["body"]
        if body["identity"] == identity and hmac.compare_digest(record["mac"], mac(home, body)):
            return body["paper"], body["rows"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    paper, rows = deepcopy(_atlas(version, compressed))
    fields = {k: paper[k] for k in ("sha", "fingerprint", "export", "pdf")}
    body = dict(identity=identity, paper=fields, rows=rows)
    save(path, json.dumps(dict(body=body, mac=mac(home, body, True))).encode())
    return fields, rows


def freeze(home, *, require_original=False):
    index = json.loads((OUT / "reverse-index.json").read_bytes())
    version = index["data_sha256"]
    source = OUT / index["current_snapshot"]
    compressed = source.read_bytes()
    require(source.name == version + ".json.gz", "图谱快照变更")
    paper, rows = _projection(home, version, compressed)
    export = verify_files(home, paper, version, require_original)
    prior = {name: (PRIOR / name).read_bytes() for name in FILES}
    if home.name in ("pilot", "calibration"):
        copy = home / "copies" / version
        files = {source.name: compressed, "export.json": export, **prior}
        # A research note may change independently of the published atlas.
        if any(
            (copy / name).exists() and (copy / name).read_bytes() != blob for name, blob in prior.items()
        ):
            copy = copy / fingerprint({k: sha(v) for k, v in prior.items()})
        for name, blob in files.items():
            target = copy / name
            if not target.exists():
                save(target, blob)
            require(target.read_bytes() == blob, "隔离副本已变更")
    decision = json.loads(prior["decision.json"])
    questions = [s for s in prior["questions.md"].decode().splitlines() if s.startswith(("| Q2 ", "| Q7 "))]
    require(len(questions) == 2, "原问题池变更")
    context = {
        "sources": rows,
        "prior": decision,
        "questions": questions,
        "prior_hashes": {k: sha(v) for k, v in prior.items()},
        "export": paper["fingerprint"],
        "bridge": "Jankus (3.16) 低密度忽略二次项，逐态使用一阶损失；(7.7) 仅取总损失加和，"
        "(7.8) 是热平衡加权对照，不沿用快速平衡或固定四态。光子计数模型是另加假设。"
        "转录原式仅作线索，无可执行绑定。既有报告区分短门光子谱与存活布居。",
    }
    return dict(snapshot=version, evidence=fingerprint(context), **context)
