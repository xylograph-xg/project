"""Enforce an optional absolute stop time for the supervised CLI pool under its register lock."""
import os
import signal
import subprocess
import time
from datetime import datetime

from interruption import snapshot
import research_control as ctrl


def remaining(policy):
    if not policy.get("stopAt"):
        return float("inf")
    deadline = datetime.fromisoformat(policy["stopAt"])
    if deadline.tzinfo is None:
        raise ValueError("stopAt 必须含时区")
    return deadline.timestamp() - time.time()


def process_groups():
    result = subprocess.run(["ps", "-axo", "pid=,pgid=,stat=,lstart=,comm="],
                            env=dict(os.environ, LC_ALL="C"), capture_output=True, text=True, check=True)
    groups = {}
    for line in result.stdout.splitlines():
        pid, group, status, stamp = line.split(None, 3)
        if not status.startswith("Z"):
            groups.setdefault(int(group), {})[pid] = " ".join(stamp.split())
    return groups


def enforce(batch, jobs, policy):
    if remaining(policy) > 0:
        return False
    policy["scienceMode"] = "freeze"
    ctrl.save(batch / "research-policy.json", policy)
    receipt = batch / "deadline-receipts" / (datetime.fromisoformat(policy["stopAt"]).strftime("%Y%m%dT%H%M%S%z") + ".json")
    state = ctrl.read(receipt) if receipt.exists() else {"stopAt": policy["stopAt"], "groups": {}}
    observed = process_groups()
    for job in jobs:
        if job.get("queued") or job.get("hypothesisCard"):
            job.update(queued=False, hypothesisCard=True)
        if not job.get("supervised"):
            continue
        owner_path = batch / "supervised" / job["id"].replace(" ", "-") / "owner.json"
        owner = ctrl.read(owner_path) if owner_path.is_file() else {
            "pid": job.get("pid"), "identity": job.get("processIdentity")}
        pid = owner["pid"]
        if not pid or not owner.get("identity"):
            continue
        members = observed.get(pid, {})
        if members.get(str(pid)) == owner["identity"] and pid != os.getpgrp():
            state["groups"][str(pid)] = dict(job=job["id"], members=members)
    ctrl.save(receipt, state)

    def outstanding():
        current = process_groups()
        return [int(group) for group, record in state["groups"].items()
                if any(current.get(int(group), {}).get(pid) == identity
                       for pid, identity in record["members"].items())]

    for sig in (signal.SIGTERM, signal.SIGKILL):
        groups = outstanding()
        if not groups:
            break
        for group in groups:
            try:
                os.killpg(group, sig)
            except ProcessLookupError:
                pass
            except PermissionError:
                if group in outstanding():
                    raise
        time.sleep(0.5)
    if outstanding():
        raise RuntimeError("截止后仍有登记的工作进程，请核对截止回执")
    stopped = {record["job"] for record in state["groups"].values()}
    for job in jobs:
        if job["id"] in stopped and not job.get("stoppedAtDeadline"):
            history = batch / "supervised" / job["id"].replace(" ", "-")
            turns = sorted(history.glob("turn-[0-9][0-9]"))
            if turns and job.get("workdir") and job.get("result") and not ctrl.accepted(batch, job):
                note = turns[-1] / "handoff-unverified.json"
                if not note.exists():
                    ctrl.save(note, snapshot(batch, job, turns[-1], "batch_deadline"))
            job["stoppedAtDeadline"] = policy["stopAt"]
        if job.get("supervised"):
            ctrl.collect_hourly(batch, job, datetime.now(ctrl.SHANGHAI))
    state["verifiedAt"] = datetime.now(ctrl.SHANGHAI).isoformat()
    ctrl.save(receipt, state)
    return True

def watch(batch):
    """Cover live workers if the queue reader exits while a deadline is armed."""
    import fcntl
    from drain import register
    with (batch / ".deadline-watch.lock").open("a+") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        guard.seek(0)
        guard.truncate()
        guard.write(str(os.getpid()))
        guard.flush()
        while True:
            policy = ctrl.read(batch / "research-policy.json")
            if not policy.get("stopAt"):
                return
            delay = remaining(policy)
            if delay > 0:
                time.sleep(min(delay, 60))
                continue
            with register(batch) as jobs:
                if enforce(batch, jobs, ctrl.read(batch / "research-policy.json")):
                    return


if __name__ == "__main__":
    from pathlib import Path
    import sys
    watch(Path(sys.argv[1]).resolve())
