"""Drain the selected, approved research jobs through the registered Codex CLI."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager


@contextmanager
def register(batch):
    path = batch / "task-status.json"
    with (batch / ".dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        original = path.read_text()
        data = json.loads(original)
        yield data["tasks"]
        updated = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        if updated != original:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(updated)
            tmp.replace(path)


def identity(pid):
    if not pid:
        return ""
    ps = subprocess.run(["ps", "-p", str(pid), "-o", "lstart=,comm="],
                        env=dict(os.environ, LC_ALL="C"), capture_output=True, text=True)
    return " ".join(ps.stdout.split())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def start(batch, job, codex):
    cwd = (batch / job["workdir"]).resolve()
    prompt = batch / job["dispatch"]
    receipt = (batch / job["receipt"]).resolve()
    events = (batch / job["events"]).resolve()
    target = (batch / job["result"]).resolve()
    if digest(prompt) != job["dispatch_sha256"] or any(
        digest(batch / p) != expected for p, expected in job["inputs"].items()
    ):
        raise ValueError("输入指纹已变更")
    if any(p.exists() for p in (target, events, receipt, cwd / target.name, cwd / "exit-code.txt")):
        raise ValueError("发现既有事件或产物，需核对原派发")
    env = dict(os.environ, HTTP_PROXY="http://127.0.0.1:7890",
               HTTPS_PROXY="http://127.0.0.1:7890", LC_ALL="C")
    # The wrapper records exit and publishes independently if the queue reader exits.
    wrapper = r'''
report=$6
target=$7
receipt=$3
prompt=$4
events=$5
if [ -n "$8" ]; then
    set -- "$1" -a never -s workspace-write exec -C "$PWD" resume --skip-git-repo-check --json -m gpt-6.2-astra -c "$2" -o "$3" "$8" -
else
    set -- "$1" -a never -s workspace-write exec --skip-git-repo-check --json -C "$PWD" -m gpt-6.2-astra -c "$2" -o "$3" -
fi
"$@" < "$prompt" > "$events" 2>cli.log &
child=$!
echo "$child" >worker.pid
wait "$child"
code=$?
if [ "$code" = 0 ] && [ -s "$report" ] && [ -s verify.py ] && grep -Fq -- "$report" "$receipt"; then
    ln "$report" "$target" || code=1
elif [ "$code" = 0 ]; then
    code=1
fi
echo "$code" >exit-code.txt
'''
    effort = job["effort"]
    if effort not in ("low", "medium", "high", "xhigh", "max"):
        raise ValueError("未登记受支持的推理档位")
    with (cwd / "delivery.log").open("xb") as log:
        subprocess.Popen(["/bin/sh", "-c", wrapper, "research-cli", codex,
                          f'model_reasoning_effort="{effort}"', str(receipt), str(prompt),
                          str(events), target.name, str(target), job.get("resumeSession", "")], cwd=cwd, env=env,
                         stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)
    for _ in range(80):
        pidfile = cwd / "worker.pid"
        if pidfile.exists() and pidfile.read_text().strip():
            pid = int(pidfile.read_text())
            job.update(pid=pid, processIdentity=identity(pid))
            return
        time.sleep(.05)
    raise RuntimeError("派发结果待核对")


def update_session(batch, job):
    if job.get("session") or not job.get("pid"):
        return
    path = batch / job["events"]
    if path.exists():
        with path.open() as stream:
            first = stream.readline()
        if first.endswith("\n"):
            event = json.loads(first)
            if event.get("type") == "thread.started":
                job["session"] = event["thread_id"]


def delivered(batch, job):
    result, receipt = (batch / job[key] for key in ("result", "receipt"))
    return (result.is_file() and result.stat().st_size > 0 and receipt.is_file()
            and result.name in receipt.read_text())


def desktop_slot_reserved(batch, job):
    if job.get("executionMode") != "desktop-thread" or delivered(batch, job):
        return False
    turn = job.get("desktopTurn")
    if not turn:
        return True  # The desktop sender may already be starting the registered job.
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        db = sqlite3.connect((home / "thread_history_1.sqlite").as_uri() + "?mode=ro",
                             uri=True, timeout=0.3)
        try:
            record = db.execute("SELECT status FROM thread_turns WHERE thread_id=? AND turn_id=?",
                                (job.get("session") or job.get("resumeSession"), turn)).fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return True  # Unknown status must not free a slot.
    return not record or record[0] not in ("completed", "interrupted", "failed")


def queue_research_continuations(batch, tasks):
    """Register a related follow-up after a verified handoff, once per parent."""
    parents = {j.get("resumeFrom") for j in tasks}
    for job in list(tasks):
        if (not job.get("continuousResearch") or not job.get("dispatchApproved")
                or job["id"] in parents or not job.get("session")
                or job.get("continuationIssue")):
            continue
        cwd = batch / job["workdir"]
        handoff = cwd / "next-question.md"
        if not handoff.is_file() and job.get("controllerHandoff"):
            handoff = cwd / "controller-next-question.md"
        if not handoff.is_file() or not (cwd / "exit-code.txt").is_file():
            continue
        if ((cwd / "exit-code.txt").read_text().strip() != "0" or not delivered(batch, job)
                or job.get("resumeSession", job["session"]) != job["session"]):
            continue
        try:
            question = handoff.read_text().strip()
        except (OSError, UnicodeError) as exc:
            job["continuationIssue"] = f"无法读取续题：{exc}"
            continue
        if not question:
            continue
        fingerprint = hashlib.sha256(question.encode()).hexdigest()
        if any(j.get("session") == job["session"] or j.get("resumeSession") == job["session"]
               for j in tasks if j.get("questionDigest") == fingerprint):
            job["continuationIssue"] = "续题与本会话已登记的问题重复，等主控核对"
            continue
        number = max(int(j["id"].split()[-1]) for j in tasks) + 1
        stage = job["stage"] + 1
        workdir = f"deep-{number}-continued"
        work = batch / workdir
        work.mkdir(exist_ok=True)
        report = f"oled-{number}-continued.md"
        previous = (batch / job["result"]).resolve()
        prompt = work / "prompt.txt"
        body = (f"任务 {number}。继续原 OLED 研究方向。本轮工作区 {work}，仅写入这个目录；"
                f"前阶段报告 {previous}。先核读原推导、检查点与下列科学问题，在同一会话实质推进。"
                f"\n本期问题与判别检验：\n{question}\n"
                "每得到一项结果，用反例、成立边界、竞争机制或独立预测决定下个检验并直接执行。"
                "写 progress.md，检查工作区 direction.md 中主控的方向调整。每个上海整点交小时思路摘要，"
                "记录为何继续或转向；交报后接着探索。聚焦物理机理，避免批量图文阅读，禁止外发或另调模型。"
                f"阶段交接时写 {work / report} 与可复算的 {work / 'verify.py'} 并实际运行，回执含报告文件名。"
                "如须退出且有具体相关研究可接续，在本工作区 next-question.md 写下一问题、新增点和判别检验。"
                "研究确有阻塞时记录所缺输入及可行替代为何不足。")
        if prompt.exists() and prompt.read_text() != body:
            job["continuationIssue"] = "续投工作区已有不同任务书，等主控核对"
            continue
        prompt.write_text(body)
        def rel(path):
            return os.path.relpath(Path(path).resolve(), batch.resolve())
        tasks.append(dict(id=f"任务 {number}", title=question.splitlines()[0].lstrip("# ")[:75],
                          question=question, questionDigest=fingerprint, researchLine=job["researchLine"],
                          stage=stage, campaign=job.get("campaign", "rolling"), effort=job["effort"],
                          detail=job["detail"], reason="沿原模型验证阶段回执提出的判别检验",
                          continuousResearch=True, queued=True, dispatchApproved=True,
                          resumeFrom=job["id"], resumeSession=job["session"], depends_on=[job["id"]],
                          inputs={rel(previous): digest(previous), rel(handoff): digest(handoff)},
                          workdir=workdir, dispatch=rel(prompt), dispatch_sha256=digest(prompt),
                          receipt=rel(work / "final.txt"), events=rel(work / "events.jsonl"),
                          progress=rel(work / "progress.md"), result=rel(previous.parent / report)))
        parents.add(job["id"])


def drain(batch, ids, limit, follow=False):
    codex = shutil.which("codex")
    if not codex:
        raise SystemExit("codex CLI 不可用")
    if (batch / "research-policy.json").is_file():
        if not follow:
            raise SystemExit("混合席位批次统一使用 --follow")
        from research_pool import tick
        from campaign_deadline import enforce, remaining
        while True:
            with register(batch) as tasks:
                policy = json.loads((batch / "research-policy.json").read_text())
                if enforce(batch, tasks, policy):
                    return
                tick(batch, tasks, codex, identity, update_session, desktop_slot_reserved)
            time.sleep(min(4, max(0, remaining(policy))))
    while True:
        with register(batch) as tasks:
            if follow:
                queue_research_continuations(batch, tasks)
            selected = [job for job in tasks if
                        (job.get("dispatchApproved") is True if follow else job["id"] in ids)]
            if not follow and len(selected) != len(ids):
                raise SystemExit("任务编号与登记不符")
            busy = 0
            active = False
            live_sessions = set()
            for job in tasks:
                if job in selected:
                    update_session(batch, job)
                recorded = job.get("processIdentity")
                running = desktop_slot_reserved(batch, job) if job.get("executionMode") == "desktop-thread" else (
                    recorded and identity(job.get("pid")) == recorded)
                if running:
                    busy += 1
                    live_sessions.update(filter(None, (job.get("session"), job.get("resumeSession"))))
                    active |= job in selected
            pending = [job for job in selected if job.get("queued") and job.get("executionMode") != "desktop-thread"]
            by_id = {job["id"]: job for job in tasks}
            ready = [job for job in pending if all(
                dep in by_id and delivered(batch, by_id[dep])
                for dep in job.get("depends_on", []))]
            for job in ready:
                if busy >= limit:
                    break
                session = job.get("resumeSession")
                if session and session in live_sessions:
                    continue
                job["queued"] = False
                try:
                    if session:
                        previous = by_id.get(job.get("resumeFrom"))
                        if (not previous or previous.get("session") != session
                                or previous["id"] not in job.get("depends_on", [])):
                            raise ValueError("原会话与前置任务登记不符")
                    start(batch, job, codex)
                except (OSError, ValueError, RuntimeError) as exc:
                    job["dispatchIssue"] = str(exc)
                    print(job["id"], str(exc), flush=True)
                else:
                    busy += 1
                    if session:
                        live_sessions.add(session)
                    print(job["id"], job["pid"], flush=True)
        if not follow and not pending and not active:
            return
        time.sleep(12 if follow and not pending else 4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--parallel", type=int, choices=range(1, 7), required=True)
    parser.add_argument("--follow", action="store_true")
    parser.add_argument("ids", nargs="*")
    args = parser.parse_intermixed_args()
    if args.follow == bool(args.ids):
        parser.error("指定本轮任务编号，或用 --follow 持续领取登记为已授权的任务")
    batch = args.batch.resolve()
    if args.follow:
        policy_path = batch / "research-policy.json"
        if policy_path.exists():
            policy = json.loads(policy_path.read_text())
            if policy.get("scienceMode") in ("reviewed", "freeze"):
                python = policy["verifyPython"]
                if os.path.abspath(sys.executable) != os.path.abspath(python):
                    os.execv(python, [python, "-B", *sys.argv])
        with (batch / ".follow.lock").open("a+") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            guard.seek(0)
            guard.truncate()
            guard.write(str(os.getpid()))
            guard.flush()
            drain(batch, set(), args.parallel, follow=True)
    else:
        drain(batch, set(args.ids), args.parallel)
