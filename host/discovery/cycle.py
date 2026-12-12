"""One bounded tick per independent Codex project automation."""

import fcntl
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing
from datetime import date, timedelta

from inference_graph import fingerprint

from . import capacity, depth, local
from .physics import in_branch, normalized, require, slopes
from .queue import (
    REVIEW_READY,
    atomic,
    claim,
    connect,
    dump,
    end,
    enqueue,
    event,
    execute_claim,
    plan,
    recover,
    today,
    worker,
)
from .report import report
from .review import CloudFailure, checked_receipt, inspect, install, mac, refresh_versions, review
from .sources import ROOT, freeze, save


def paused(db):
    return bool(db.execute("SELECT paused FROM control").fetchone()[0])


def summarize(db):
    unresolved = [
        r[0]
        for r in db.execute(f"SELECT j.id FROM jobs j WHERE state='review' AND NOT ({REVIEW_READY})")
    ]
    return dict(
        unconfirmed_reviews=unresolved,
        states=dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state")),
        nodes=db.execute("SELECT count(*) FROM graph.nodes").fetchone()[0],
        paused=paused(db),
    )


def run_slot(home, job, channel=None):
    with closing(connect(home)) as db:
        key = execute_claim(db, job, channel)
        return dict(
            db.execute(
                "SELECT j.id,branch,state,status FROM jobs j LEFT JOIN candidates c USING(id) WHERE j.id=?",
                (key,),
            ).fetchone()
        )


def sensitivity_questions(x, branch):
    """Find the nearest single-coordinate change per factor with a strict sign switch."""
    a, b = slopes(x)
    if not a or not b:
        return
    for field, label in (("n", "初始布居"), ("q", "辐射产率"), ("k", "总损失率"), ("D", "探测效率")):
        target = "yield" if branch == "flat" and field == "q" else branch
        changes = sorted(
            (abs(value - old), index, value)
            for index, old in enumerate(x[field])
            for value in range(1, 101)
            if value != old
        )
        for _, index, value in changes:
            inputs = dict(x)
            inputs[field] = x[field][:]
            inputs[field][index] = value
            if not in_branch(inputs, target):
                continue
            left, right = slopes(inputs)
            if a * b * left * right < 0:
                question = (
                    f"只改变第{index + 1}态的{label}，从{x[field][index]}改为{value}。"
                    "复核两条斜率的符号关系，说明这一扰动影响哪些归一化权重。"
                )
                yield target, inputs, question
                break


def extend(db, home, src):
    """Use signed cases as inputs. Stop after the first contrast and its sensitivity check."""
    rows = db.execute(
        """SELECT j.id,j.branch,c.anchor FROM jobs j JOIN trusted.reviews r USING(id)
          LEFT JOIN contrasts c ON c.job=j.id
          WHERE j.evidence=? AND j.state IN ('reject','imported') AND j.branch IN ('flat','response','yield')
          AND j.id NOT IN (SELECT id FROM version_holds)
          AND NOT EXISTS (SELECT 1 FROM contrasts WHERE job=c.anchor)
          AND NOT EXISTS (SELECT 1 FROM events WHERE id=j.id AND event='expanded')""",
        (src["evidence"],),
    ).fetchall()
    for key, branch, anchor in rows:
        bundle = inspect(db, key, src)
        receipt = checked_receipt(db, home, key, bundle)
        if not receipt:
            continue
        x = bundle["candidate"]["example"]
        a, b = slopes(x)
        variants = []
        if anchor:
            variants = list(sensitivity_questions(x, branch))
        elif len(x["E"]) >= 3 and (a == 0 or b == 0):
            for delta in (-1, 1):
                k = x["k"][:]
                k[-1] += delta
                if 1 <= k[-1] <= 100:
                    variants.append((branch, dict(x, k=k), "零斜率边界对照，仅改变最高能态总损失率 1/us"))
        elif len(x["E"]) >= 3 and branch in ("yield", "response"):
            variants.append(
                (
                    "flat",
                    dict(x, q=[50] * len(x["E"]), D=[100] * len(x["E"])),
                    "移除态依赖的光学权重，保留能量、布居和总损失率，考察方向是否改变",
                )
            )
        with atomic(db):
            added = 0
            for target, inputs, question in variants:
                if not in_branch(inputs, target):
                    continue
                shape = normalized({"example": inputs, "kind": "contrast"}, target)
                signature = fingerprint([src["evidence"], shape])
                if db.execute("SELECT 1 FROM contrasts WHERE signature=?", (signature,)).fetchone():
                    continue
                known = [
                    normalized({"example": inputs, "kind": kind}, target)
                    for kind in ("opposite", "not_opposite")
                ]
                if db.execute(
                    "SELECT 1 FROM candidates JOIN jobs USING(id) WHERE semantic IN (?,?) AND evidence=?",
                    (*known, src["evidence"]),
                ).fetchone():
                    continue
                new = enqueue(
                    db, target, src["evidence"], question + "，来自 " + key + "。" + signature[:12]
                )
                db.execute("INSERT INTO contrasts VALUES(?,?,?,?)", (new, key, dump(inputs), signature))
                added += 1
            event(db, key, "expanded", str(added))


def reserved_lanes(db):
    # Unknown requests may still occupy oMLX. Only reconciliation releases their slots.
    return db.execute("SELECT count(*) FROM jobs WHERE state='uncertain'").fetchone()[0]


def pending(db):
    return [
        r[0]
        for r in db.execute(f"""SELECT id FROM jobs j WHERE state IN ('sending','leased','received')
         OR (j.id NOT IN (SELECT id FROM version_holds) AND
             (state='approve' OR (state='review' AND {REVIEW_READY}))) ORDER BY j.rowid""")
    ]


def ready(db, src, limit, prefer):
    return [
        r[0]
        for r in db.execute(
            """SELECT id FROM jobs WHERE state='queued' AND evidence=? AND retry<=?
         AND (parent IS NULL OR parent NOT IN (SELECT id FROM version_holds))
         AND NOT EXISTS (SELECT 1 FROM contrasts WHERE job=jobs.id AND anchor IN (SELECT id FROM version_holds))
         AND (parent IS NULL OR EXISTS (SELECT 1 FROM jobs p WHERE p.id=jobs.parent
              AND p.evidence=jobs.evidence AND p.state IN ('invalid','imported','reject','revise')))
         AND NOT EXISTS (SELECT 1 FROM contrasts c LEFT JOIN jobs a ON a.id=c.anchor
             WHERE c.job=jobs.id AND (a.id IS NULL OR a.evidence!=jobs.evidence OR a.state NOT IN ('imported','reject')))
         ORDER BY row_number() OVER (PARTITION BY branch ORDER BY parent IS NULL,rowid),
         branch IS NOT ?, parent IS NULL,
         CASE branch WHEN 'two' THEN 0 WHEN 'response' THEN 1 ELSE 2 END,rowid LIMIT ?""",
            (src["evidence"], time.time(), prefer, limit),
        )
    ]


def request_body(db, home, src, limit, *, rolling=False):
    if paused(db) or (not rolling and pending(db)):
        return None
    keys = ready(db, src, limit, None)
    if not keys:
        return None
    results = []
    for row in db.execute(
        """SELECT id,state,branch FROM jobs
           WHERE evidence=? AND state IN ('imported','rolled_back','reject','revise','cannot_evaluate')
           AND id NOT IN (SELECT id FROM version_holds)
           ORDER BY rowid DESC LIMIT 5""",
        (src["evidence"],),
    ):
        key = row["id"]
        receipt = checked_receipt(db, home, key, inspect(db, key, src))
        require(receipt, "审核回执缺失")
        decision = receipt["decision"]["decision"]
        if decision == "approve":
            require(row["state"] in ("imported", "rolled_back"), "已批准结果尚未发布")
        else:
            require(row["state"] == decision, "审核状态与回执不符")
        results.append(
            dict(
                id=key,
                branch=row["branch"],
                decision=decision,
                state=row["state"],
                receipt=fingerprint(receipt),
            )
        )
    decisions = "、".join(r["branch"] + " " + r["decision"] for r in results)
    prompt = (
        ("最近裁决为 " + decisions + "。" if decisions else "无未决候选。")
        + "请仅派发本次指定的 "
        + str(len(keys))
        + " 项任务，收回后等待下一次审核。"
    )
    result = dict(
        evidence=src["evidence"],
        jobs=keys,
        profile=local.profile(),
        results=results,
        prompt=prompt,
        generation=db.execute("SELECT coalesce(max(rowid),0) FROM events WHERE event='leased'").fetchone()[
            0
        ],
    )

    studies = {}
    for key in keys:
        row = db.execute("SELECT field,idx,inputs FROM axes JOIN contrasts USING(job) WHERE job=?", (key,)).fetchone()
        if row:
            axis = dict(field=row["field"], index=row["idx"])
            change = depth.control(json.loads(row["inputs"]), axis)
            studies[key] = fingerprint([list(row), "population-v1", change])
    if studies:
        result["studies"] = studies
    if rolling:
        result["mode"] = "rolling"
        result["prompt"] = "只派发列明的任务，回执独立排审。"
        result["dependencies"] = {}
        for key in keys:
            row = db.execute("""SELECT parent,revision,note,c.anchor,c.inputs FROM jobs j
                LEFT JOIN contrasts c ON c.job=j.id WHERE j.id=?""", (key,)).fetchone()
            receipts = {}
            for dep in {row["parent"], row["anchor"]} - {None}:
                state = db.execute("SELECT state FROM jobs WHERE id=?", (dep,)).fetchone()[0]
                if state == "invalid" and dep == row["parent"]:
                    continue
                receipt = checked_receipt(db, home, dep, inspect(db, dep, src))
                require(receipt and (state == "imported" and receipt["decision"]["decision"] == "approve"
                                     or state in ("reject", "revise") and receipt["decision"]["decision"] == state),
                        "任务依赖缺少有效裁决")
                receipts[dep] = fingerprint(receipt)
            result["dependencies"][key] = fingerprint([list(row), receipts])
    return result


def prepare_studies(db, home, src):
    rows = db.execute("""SELECT j.id, j.branch, c.inputs, c.anchor FROM contrasts c
         JOIN jobs j ON j.id=c.job JOIN contrasts parent ON c.anchor=parent.job
         JOIN jobs basis ON basis.id=c.anchor AND basis.state IN ('imported','reject')
         AND basis.evidence=j.evidence
         LEFT JOIN axes a ON a.job=c.job WHERE a.job IS NULL AND j.state='queued'
         AND c.anchor NOT IN (SELECT id FROM version_holds)
         AND j.attempts=0 AND j.evidence=?""", (src["evidence"],)).fetchall()
    for key, branch, raw, anchor in rows:
        bundle = inspect(db, anchor, src)
        require(checked_receipt(db, home, anchor, bundle), "对照缺少审核回执")
        old = bundle["candidate"]["example"]
        x = json.loads(raw)
        changed = [(k, i) for k in old for i, v in enumerate(old[k]) if x[k][i] != v]
        if len(changed) != 1 or changed[0][0] not in ("n", "q", "k", "D"):
            continue
        field, index = changed[0]
        signature = depth.signature(x, branch, dict(field=field, index=index))
        prior = db.execute("""SELECT id FROM axes JOIN jobs ON id=job
                              WHERE signature=? AND evidence=?""", (signature, src["evidence"])).fetchone()
        if prior:
            end(db, key, "duplicate", "已覆盖同一整数域 " + prior[0])
        else:
            db.execute("INSERT INTO axes VALUES(?,?,?,?)", (key, field, index, signature))


def issue(db, home, limit=2):
    """Write the reviewer prompt only after all pending decisions have settled."""
    require(1 <= limit <= 8, "交接上限需在 1–8 之间")
    with worker(home), (home / "review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        recover(db)
        if not paused(db):
            refresh_versions(db, home)
        if paused(db) or pending(db):
            return dict(ticket=None, waiting=pending(db))
        src = freeze(home)
        plan(db, src)
        extend(db, home, src)
        with atomic(db):
            prepare_studies(db, home, src)
            body = request_body(db, home, src, limit)
            if not body:
                return dict(ticket=None, waiting=pending(db))
            return sign_handoff(db, home, body)


def sign_handoff(db, home, body):
    """Called inside the same write transaction as the eligibility check."""
    ticket = fingerprint(body)
    # A reviewer may switch the batch limit back before any ticket is consumed.
    cur = db.execute(
        """INSERT INTO trusted.handoffs VALUES(?,?,?,NULL)
           ON CONFLICT(id) DO UPDATE SET rowid=(SELECT max(rowid)+1 FROM trusted.handoffs)
           WHERE claimed IS NULL AND rowid < (SELECT max(rowid) FROM trusted.handoffs)
           AND body=excluded.body AND mac=excluded.mac""",
        (ticket, dump(body), mac(home, body, True)),
    )
    if cur.rowcount:
        event(db, ticket, "handoff_ready", dump(body["jobs"]))
    return dict(
        ticket=ticket,
        created=bool(cur.rowcount),
        jobs=body["jobs"],
        decisions=[(r["id"], r["decision"]) for r in body["results"]],
        prompt=body["prompt"],
    )


def inbox(db, home):
    if paused(db) or pending(db):
        return dict(ticket=None, waiting=pending(db), paused=paused(db))
    row = db.execute("SELECT * FROM trusted.handoffs ORDER BY rowid DESC LIMIT 1").fetchone()
    if not row or row["claimed"] is not None:
        return dict(ticket=None)
    body = json.loads(row["body"])
    require(
        fingerprint(body) == row["id"] and hmac.compare_digest(row["mac"], mac(home, body)), "交接签名无效"
    )
    return dict(
        ticket=row["id"],
        jobs=body["jobs"],
        decisions=[(r["id"], r["decision"]) for r in body["results"]],
        prompt=body["prompt"],
    )


def await_cooldown(db, home, ticket):
    """An early scheduled wake can finish the current cooldown without holding locks."""
    deadline = time.monotonic() + 900
    verified = False
    while True:
        remaining = db.execute("SELECT next FROM control").fetchone()[0] - time.time()
        if remaining <= 0 or remaining > 900 or time.monotonic() >= deadline:
            return
        if not verified:
            if inbox(db, home).get("ticket") != ticket:
                return
            verified = True
        elif paused(db) or pending(db) or not db.execute(
            "SELECT 1 FROM trusted.handoffs WHERE id=? AND claimed IS NULL "
            "AND rowid=(SELECT max(rowid) FROM trusted.handoffs)", (ticket,)
        ).fetchone():
            return
        # Dispatch always re-verifies the current ticket and dependencies.
        time.sleep(min(5, remaining))


def reduce_one(db, channels, reading):
    reason = capacity.stop_reason(reading)
    if reason:
        for key, channel in reversed(channels):
            if channel.stop(reason):
                sent = db.execute("SELECT at FROM events WHERE id=? AND event='sent' "
                                  "ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
                seconds = round(max(0, time.time() - sent[0]), 1) if sent else None
                event(db, key, "resource_step", dump(dict(reading, reason=reason, elapsed_seconds=seconds)))
                return key


def verified_handoff(db, home, ticket):
    row = db.execute(
        """SELECT * FROM trusted.handoffs WHERE id=? AND claimed IS NULL
           AND rowid=(SELECT max(rowid) FROM trusted.handoffs)""", (ticket,)
    ).fetchone()
    if not row:
        return None
    body = json.loads(row["body"])
    require(
        fingerprint(body) == ticket and hmac.compare_digest(row["mac"], mac(home, body)), "交接签名无效"
    )
    return body


def dispatch(db, home, limit, interval, prefer, ticket=None):
    with worker(home):
        recover(db)
        if not paused(db):
            refresh_versions(db, home)
        if paused(db) or pending(db):
            return []
        src = freeze(home)
        require(ticket and not prefer, "正式中控必须凭审核交接号派发")
        body = verified_handoff(db, home, ticket)
        if not body:
            return []
        require(body == request_body(db, home, src, len(body["jobs"])), "交接已过期，请审核窗口重新核对")
        keys = body["jobs"]
        require(len(keys) <= limit, "交接超出本轮上限")
        automatic = home.resolve() == (ROOT / "live").resolve()
        if automatic:
            width, initial = capacity.capacity(db)
            vacancies = width - reserved_lanes(db)
            if vacancies <= 0:
                return []
            keys = keys[:vacancies]
        jobs = []
        for key in keys:
            job = claim(db, src, 0, key, ticket if not jobs else None)
            if job:
                jobs.append(job)
        if not jobs:
            return []
        if not db.execute("SELECT 1 FROM jobs WHERE state='queued'").fetchone():
            generation = db.execute("SELECT max(rowid) FROM events WHERE event='leased'").fetchone()[0]
            event(db, str(generation), "queue_empty", "待派清零，收回结果后复盘")
        db.execute("UPDATE control SET next=max(next,?)", (time.time() + interval,))
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            channels = [(job[0], local.Channel() if automatic else None) for job in jobs]
            futures = [pool.submit(run_slot, home, job, channel)
                       for job, (_, channel) in zip(jobs, channels)]
            if automatic:
                samples = [initial]
                while wait(futures, timeout=capacity.POLL_SECONDS).not_done:
                    samples.append(capacity.sample())
                    reduce_one(db, channels, samples[-1])
                samples.append(capacity.sample())
            items = [f.result() for f in futures]
            if automatic:
                capacity.record(db, ticket, width, samples, items)
            return items


def publish(db, home, limit, only_new=False, *, approved_only=False):
    results = []
    with (home / "review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        refresh_versions(db, home)
        # Finish signed imports first. A crash after dispatch must not resend a cloud request.
        rows = db.execute(
            f"""SELECT j.id,j.state,j.evidence FROM jobs j JOIN candidates c USING(id)
          WHERE j.id NOT IN (SELECT id FROM version_holds) AND j.state IN ('approve','review') AND (?=0 OR j.state='review')
          AND (?=0 OR j.state='approve') AND
          (j.state='approve' OR {REVIEW_READY})
          ORDER BY j.state='approve' DESC,c.status='proved' DESC,j.rowid LIMIT ?""",
            (int(only_new), int(approved_only), limit),
        ).fetchall()
        for row in rows:
            if paused(db):
                break
            key = row["id"]
            if row["evidence"] != freeze(home)["evidence"]:
                with atomic(db):
                    end(db, key, "expired", "审批前来源变更")
                continue
            state = row["state"]
            if state == "review":
                try:
                    receipt = review(db, home, key)
                except (BlockingIOError, CloudFailure):
                    # Continue with other independent candidates in this batch.
                    continue
                state = receipt["decision"]["decision"]
            item = {"id": key, "decision": state}
            if state == "approve" and not paused(db):
                try:
                    original = freeze(home, require_original=True)
                except PermissionError:
                    results.append(dict(item, publication="waiting_for_original"))
                    continue
                applied = install(db, home, key, original, True)
                item["target"] = (
                    applied["record"]["id"] if applied["action"] == "added" else applied["target"]
                )
            results.append(item)
    return results


def daily(db, home, *, refresh=True):
    with (home / "daily.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        marker = home / "last-day"
        current = today()
        try:
            day = marker.read_text()
        except FileNotFoundError:
            day = current
            save(marker, day.encode())
        while day < current:
            report(db, home, day, deliver=True)
            day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
            save(marker, day.encode())
        if refresh:
            report(db, home, current)


def cycle(db, home, role, limit, interval, prefer=None, ticket=None):
    require(home.name == "live" and role in ("dispatch", "publish") and 1 <= limit <= (8 if role == "dispatch" else 4), "自动运行参数错误")
    if paused(db):
        return summarize(db)
    initial_changes = db.total_changes
    try:
        if role == "dispatch":
            items = dispatch(db, home, limit, interval, prefer, ticket)
        else:
            items = publish(db, home, limit)
        if items:
            event(db, role, "tick", str(len(items)))
        return dict(role=role, items=items, **summarize(db))
    finally:
        daily(db, home, refresh=db.total_changes != initial_changes)
