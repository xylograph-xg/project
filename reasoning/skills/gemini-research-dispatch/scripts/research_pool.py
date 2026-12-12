"""Mixed-seat dispatcher for the hourly OLED campaign. Called under the batch lock."""

import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from campaign_deadline import remaining
import research_control as ctrl
import science_gate


def ready(batch, job, by_id):
    return all(
        k in by_id and by_id[k]["result"] in job["inputs"] and ctrl.accepted(batch, by_id[k])
        for k in job.get("depends_on", [])
    ) and all(
        (batch / p).is_file() and ctrl.digest(batch / p) == v for p, v in job["inputs"].items()
    )


def make_child(batch, jobs, parent, policy):
    line = parent["researchLine"]
    core = line in policy["coreLines"] and line not in policy.get("demotedLines", [])
    acceptance = ctrl.read(ctrl.evidence(batch, parent))
    kind = acceptance["disposition"].get("kind")
    if kind == "BLOCKED":
        parent["lineState"] = "BLOCKED"
        return
    cwd = batch / parent["workdir"]
    control = ctrl.control_dir(batch, parent)
    choices = [
        control / "direction.md",
        cwd / "controller-next-question.md",
        cwd / "next-question.md",
    ]
    path = next((p for p in choices if p.is_file() and p.read_text().strip()), None)
    if path is None and not core:
        return
    q = (
        path.read_text().strip()
        if path
        else (
            "沿已验算结果找最强反例，对竞争机制建立可计算的分界，"
            "用独立极限回代。先列本阶段相对上一阶段的新增问题。"
        )
    )
    reset = kind in ("NEW_MECHANISM", "REFUTED")
    n = max(int(j["id"].split()[-1]) for j in jobs) + 1
    wd = f"deep-{n}-continued"
    result = Path(parent["result"]).parent / f"oled-{n}-continued.md"
    child = {
        "id": f"任务 {n}",
        "title": q.splitlines()[0][:90],
        "question": q,
        "stage": parent["stage"] + 1,
        "researchLine": line,
        "controlKey": control.name,
        "continuousResearch": True,
        "dispatchApproved": True,
        "queued": False,
        "hypothesisCard": True,
        "detail": parent["detail"],
        "effort": parent["effort"],
        "depends_on": [parent["id"]],
        "predecessor": parent["id"],
        "workdir": wd,
        "inputs": {parent["result"]: ctrl.digest(batch / parent["result"])},
        "result": str(result),
        "dispatch": f"{wd}/prompt.txt",
        "dispatch_sha256": None,
        "events": f"{wd}/events.jsonl",
        "progress": f"{wd}/progress.md",
        "receipt": f"{wd}/final.txt",
    }
    child["hypothesis"] = {
        "claim": q.split("。")[0],
        "parents": [parent["id"]],
        "inputHashes": child["inputs"],
    }
    if reset:
        child["contextMode"] = "reset"
    else:
        child.update(resumeFrom=parent["id"], resumeSession=parent["session"])
    jobs.append(child)


def launch(batch, job, policy, by_id, codex, repair=False):
    if remaining(policy) <= 0:
        raise ValueError("已到批次截止时间")
    script = Path(__file__).with_name("research_worker.py")
    cwd = batch / job["workdir"]
    history = batch / "supervised" / job["id"].replace(" ", "-")
    if history.exists():
        raise ValueError("已有包装进程登记，禁止重复启动")
    if not job.get("dispatch_sha256"):
        cwd.mkdir(exist_ok=True)
        question = job["question"]
        body = f"在 {cwd} 深入探索。检验命题：{question}。用独立物理极限与竞争模型挑战所得结论。"
        ctrl.atomic(batch / job["dispatch"], body.encode())
        job["dispatch_sha256"] = ctrl.digest(batch / job["dispatch"])
    if ctrl.digest(batch / job["dispatch"]) != job["dispatch_sha256"]:
        raise ValueError("原任务书已变更")
    if policy.get("scienceMode") == "reviewed":
        baseline = science_gate.admission(batch, job, by_id)
        if not baseline or repair:
            raise ValueError("缺少本版独立科学裁决")
        # Use only the scoped claims in the approved decision when forming a new context.
        job.pop("resumeSession", None)
        job.pop("resumeFrom", None)
        job["contextMode"] = "clean"
        job["controlKey"] = "reviewed-" + job["researchLine"].replace(" ", "-")
        ctrl.atomic(cwd / "baseline_summary.md", baseline.encode())
    session = job.get("resumeSession")
    if session and not repair:
        previous = by_id[job["resumeFrom"]]
        if previous["id"] not in job["depends_on"] or previous.get("session") != session:
            raise ValueError("续投前置会话不符")
    if not repair and policy.get("scienceMode") != "reviewed" and (
        job.get("contextMode") in ("merge", "reset")
        or len(job.get("depends_on", [])) > 1
        and job.get("contextMode") != "single-model"
    ):
        job.pop("resumeSession", None)
        job["contextParents"] = list(job["depends_on"])
        if job.get("resumeFrom"):
            job.setdefault("predecessor", job.pop("resumeFrom"))
        job["contextMode"] = "clean"
        sections = []
        for k in job["depends_on"]:
            p = by_id[k]
            baseline = batch / p["workdir"] / "baseline_summary.md"
            record = ctrl.evidence(batch, p)
            checks = ctrl.read(record)["checks"]
            sections.append(
                f"## {k}　{p['title']}\n输入 SHA-256 {ctrl.digest(batch / p['result'])}\n"
                + (
                    baseline.read_text()
                    if baseline.is_file()
                    else (batch / p["receipt"]).read_text()
                )
                + f"\n交付脚本重放通过 {len(checks['dimensions'])} 项量纲及 {len(checks['limits'])} 项极限检验；计数不代表独立科学裁决。"
                + f"按需查具体验算：{record}，SHA-256 {ctrl.digest(record)}"
            )
        ctrl.atomic(cwd / "baseline_summary.md", ("\n\n".join(sections)).encode())
    if not repair and any((batch / job[k]).exists() for k in ("events", "receipt", "result")):
        raise ValueError("工作区已有执行记录")
    if not job.get("controlKey"):
        predecessor = by_id.get(job.get("resumeFrom"), {})
        job["controlKey"] = (
            predecessor.get("controlKey")
            or job.get("resumeSession")
            or job["researchLine"].replace(" ", "-")
        )
    ctrl.control_dir(batch, job).mkdir(parents=True, exist_ok=True)
    history.mkdir(parents=True)
    job["dispatchTime"] = job.get("dispatchTime", time.time()) if repair else time.time()
    job.update(
        verifyPython=policy["verifyPython"],
        supervised=True,
        repairLegacy=repair,
        queued=False,
        reportDue=ctrl.first_due(job["dispatchTime"]).isoformat(),
    )
    ctrl.save(history / "spec.json", job)
    env = dict(os.environ, HTTP_PROXY="http://127.0.0.1:7890", HTTPS_PROXY="http://127.0.0.1:7890")
    with (history / "worker.log").open("ab") as log:
        if remaining(policy) <= 0:
            raise ValueError("已到批次截止时间")
        worker = subprocess.Popen(
            [sys.executable, "-B", str(script), str(batch), str(history / "spec.json"), codex],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=env,
        )
    import drain

    job.update(pid=worker.pid, processIdentity=drain.identity(worker.pid))


def cutover(batch, job, policy, by_id, codex):
    """Existing shell wrappers finish independently. Keep original artifacts immutable."""
    cwd = batch / job["workdir"]
    if not (cwd / "exit-code.txt").is_file() or not job.get("session"):
        return
    if (cwd / "exit-code.txt").read_text().strip() != "0":
        job["dispatchIssue"] = "旧回合异常退出，核对原会话后恢复"
        return
    for name in ("verify.py", "exit-code.txt", "progress.md"):
        if (cwd / name).is_file():
            ctrl.atomic(batch / "legacy-evidence" / job["id"] / name, (cwd / name).read_bytes())
    old = Path(job["result"])
    job["legacyDelivery"] = {
        k: job[k] for k in ("events", "receipt", "result", "pid", "processIdentity")
    }
    job["result"] = str(old.with_name(old.stem + "-verified.md"))
    job["receipt"] = str(Path(job["workdir"]) / "final-verified.txt")
    job["events"] = str(Path(job["workdir"]) / "events-verified.jsonl")
    launch(batch, job, policy, by_id, codex, repair=True)


def tick(batch, jobs, codex, identity, update_session, desktop_reserved):
    policy = ctrl.read(batch / "research-policy.json")
    now = datetime.now(ctrl.SHANGHAI)
    by_id = {j["id"]: j for j in jobs}
    active = []
    for j in jobs:
        history = batch / "supervised" / j["id"].replace(" ", "-")
        if not j.get("supervised") and (history / "owner.json").is_file():
            # The supervisor may have started before a previous registry commit was interrupted.
            spec, owner = ctrl.read(history / "spec.json"), ctrl.read(history / "owner.json")
            if spec["id"] == j["id"] and spec["workdir"] == j["workdir"]:
                j.update(spec, pid=owner["pid"], processIdentity=owner["identity"], queued=False)
        if j.get("dispatchApproved"):
            update_session(batch, j)
        if j.get("executionMode") == "desktop-thread":
            live = desktop_reserved(batch, j)
        else:
            live = bool(j.get("processIdentity") and identity(j.get("pid")) == j["processIdentity"])
        if j.get("migrationPending") or j.get("supervised"):
            ctrl.collect_hourly(batch, j, now)
        if live:
            active.append(j)
            ctrl.snapshot(batch, j, now)
    mode = policy.get("scienceMode", "legacy")
    if mode != "legacy":
        science_gate.refresh_graph(batch, jobs)
    if mode not in ("legacy", "reviewed"):
        for job in jobs:
            if job.get("queued") and job not in active:
                job.update(queued=False, hypothesisCard=True)
        return
    core = set(policy["coreLines"]) - set(policy.get("demotedLines", []))
    children = set()
    for child in jobs:
        parent_id = child.get("predecessor") or child.get("resumeFrom")
        if parent_id in by_id and by_id[parent_id]["result"] in child.get("inputs", {}):
            children.add(parent_id)
    for j in list(jobs):
        if (
            mode == "legacy"
            and j.get("migrationPending")
            and j not in active
            and not j.get("supervised")
            and not j.get("dispatchIssue")
        ):
            try:
                cutover(batch, j, policy, by_id, codex)
                if j.get("supervised"):
                    active.append(j)
            except (OSError, ValueError, KeyError) as exc:
                j["dispatchIssue"] = str(exc)
        if j.get("supervised") and j not in active and ctrl.accepted(batch, j):
            decision = ctrl.read(ctrl.evidence(batch, j)).get("disposition", {})
            if decision.get("kind") == "BLOCKED":
                j["lineState"] = "BLOCKED"
            elif mode == "legacy" and j["id"] not in children:
                make_child(batch, jobs, j, policy)
    by_id = {j["id"]: j for j in jobs}
    active_lines = {j.get("researchLine") for j in active}
    active_sessions = {j.get("session") or j.get("resumeSession") for j in active}
    active_sessions.discard(None)
    blocked = {j["researchLine"] for j in jobs if j.get("lineState") == "BLOCKED"}
    reserved = core - blocked
    candidates = [
        j
        for j in jobs
        if j.get("dispatchApproved")
        and j.get("researchLine")
        and j["researchLine"] not in blocked
        and not j.get("dispatchIssue")
        and (j.get("queued") or j.get("hypothesisCard"))
    ]
    candidates.sort(key=lambda j: j["researchLine"] not in reserved)
    queue = []
    for j in candidates:
        if mode == "reviewed":
            ok = len(queue) < 6 and bool(science_gate.admission(batch, j, by_id))
        else:
            ok = len(queue) < 6 and ready(batch, j, by_id)
        j["queued"] = ok
        j["hypothesisCard"] = not ok
        if ok:
            queue.append(j)
    for j in queue:
        if len(active) >= 6:
            break
        line = j["researchLine"]
        if (
            j.get("resumeSession") in active_sessions
            or line in active_lines
            or (
                line not in reserved
                and sum(a["researchLine"] not in reserved for a in active) >= 6 - len(reserved)
            )
        ):
            continue
        try:
            launch(batch, j, policy, by_id, codex)
        except (ValueError, OSError, KeyError) as exc:
            j["dispatchIssue"] = str(exc)
            j["queued"] = False
        else:
            active.append(j)
            active_lines.add(line)
            if j.get("resumeSession"):
                active_sessions.add(j["resumeSession"])
