"""Read the active OLED panel and return the evidence that needs attention this hour."""
import argparse
import hashlib
from collections import Counter
from datetime import datetime
import json
import os
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

from drain import desktop_slot_reserved, identity, register
import research_control as ctrl
from science_gate import refresh_graph

CONFIG = Path(__file__).resolve().parents[4] / "paper/infrastructure/config/task_panel_projects.json"


def brief(config, hour):
    data = ctrl.read(config)
    panel = next(p for p in data["projects"] if p.get("adapter") == "codex_cli")
    batch = (config.parent / panel["root"]).resolve()
    outbox = (config.parent / panel["folders"]["待发给 Gemini"]).resolve()
    inbox = (config.parent / data["researchQuestions"]["inbox"]).resolve()
    research = outbox.parent
    key = hour.strftime("%Y%m%d-%H")
    reports = {}
    snapshots = batch / "hourly-snapshots" / key
    due = {p.stem for p in snapshots.glob("*.md")}
    live = []
    with register(batch) as jobs:
        policy = ctrl.read(batch / "research-policy.json")
        graph = refresh_graph(batch, jobs)["claims"]
        for job in jobs:
            if job.get("executionMode") == "desktop-thread":
                running = desktop_slot_reserved(batch, job)
            else:
                running = bool(job.get("processIdentity") and identity(job.get("pid")) == job["processIdentity"])
            if running:
                live.append(job["id"])
            start = job.get("dispatchTime")
            if not start or not job.get("workdir") or ctrl.first_due(start) > hour:
                continue
            path = batch / job["workdir"] / f"hourly-{key}.md"
            if running:
                due.add(job["id"])
            if path.is_file() and path.stat().st_size:
                reports[job["id"]] = str(path.relative_to(batch))
    index = research / "scratchpad_and_qa/历史证据.json"
    indexed = {r["id"]: r["science"] for r in ctrl.read(index) if r.get("science")} if index.exists() else {}
    changed = sorted(k for k in set(graph) | set(indexed) if graph.get(k) != indexed.get(k))
    pending = sorted(p.name for p in inbox.glob("????????-????-????-????-????????????.json")
                     if not (inbox / "receipts" / p.name).is_file())
    archived = []
    states = Counter()
    for path in (research / "gemini-exchanges").glob("*/receipt.json"):
        record = ctrl.read(path)
        if record.get("period") == hour.isoformat():
            archived.append({"file": str(path), "status": record.get("status")})
        if record.get("period") and record.get("status") != "received":
            states[record.get("status", "unknown")] += 1
    return dict(hour=key, mode=policy.get("scienceMode", "legacy"), batch=str(batch),
                running=live, queued=sum(bool(j.get("queued")) for j in jobs), hourly=reports,
                snapshots=sorted(p.stem for p in snapshots.glob("*.md")),
                missingReports=sorted(due-set(reports)), changedClaims=changed,
                pendingQuestions=pending, currentExchange=archived, exchangeStatusCounts=states)


def prepare(config, hour, content):
    """Publish the local report and one self-contained consultation; never submit to the web."""
    panel = ctrl.read(config)
    entry = next(p for p in panel["projects"] if p.get("adapter") == "codex_cli")
    batch = (config.parent / entry["root"]).resolve()
    outbox = (config.parent / entry["folders"]["待发给 Gemini"]).resolve()
    research = outbox.parent
    key = hour.strftime("%Y%m%d-%H")
    exchange = research / "gemini-exchanges"
    name = f"OLED-{key}-科研拓展.md"
    archive = exchange / Path(name).stem
    report = research / "deep-progress" / f"OLED-主控小时报告-{key}0000.md"
    mirrored = Path.home() / "ai" / report.name
    for field in ("report", "prompt"):
        if not isinstance(content.get(field), str) or not content[field].strip():
            raise ValueError(f"缺少 {field}")
    with register(batch):
        for path in exchange.glob("*/receipt.json"):
            prior = ctrl.read(path)
            if prior.get("period") == hour.isoformat():
                digest = hashlib.sha256((content["prompt"].rstrip() + "\n").encode()).hexdigest()
                if prior.get("prompt_sha256") != digest:
                    raise ValueError(f"本时段已有不同咨询，保留原件：{path}")
                return {"receipt": str(path), "status": prior.get("status"), "existing": True}
        with TemporaryDirectory() as tmp:
            for text, targets in ((content["report"], (report, mirrored)),
                                  (content["prompt"], (archive / name, outbox / name))):
                source = Path(tmp) / "source"
                source.write_text(text.rstrip() + "\n")
                for target in targets:
                    ctrl.deliver_once(source, target)
        receipt = archive / "receipt.json"
        ctrl.save(receipt, dict(period=hour.isoformat(), status="prepared", prompt=name,
                  prompt_sha256=ctrl.digest(outbox / name), source=os.path.relpath(report, archive),
                  source_sha256=ctrl.digest(report), delivery=os.path.relpath(mirrored, archive),
                  delivery_sha256=ctrl.digest(mirrored)))
    return {"receipt": str(receipt), "status": "prepared", "prompt": str(outbox / name)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hour", help="上海整点 YYYYMMDD-HH")
    parser.add_argument("--prepare", action="store_true", help="从 stdin 读入 report 和 prompt 两段 Markdown 的 JSON")
    args = parser.parse_args()
    hour = datetime.strptime(args.hour, "%Y%m%d-%H").replace(tzinfo=ctrl.SHANGHAI)
    result = prepare(CONFIG, hour, json.load(sys.stdin)) if args.prepare else brief(CONFIG, hour)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
