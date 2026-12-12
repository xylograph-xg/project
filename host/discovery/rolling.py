"""One oMLX worker owns all active requests. The timed reviewer never owns its lock."""
import json
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import capacity, cycle, local
from .physics import require
from .queue import atomic, claim, event, plan, recover, worker


def admit(db, home, src, vacancies, interval):
    """Sign, verify and consume one fresh handoff without any network I/O."""
    with atomic(db):
        if cycle.paused(db) or db.execute("SELECT next FROM control").fetchone()[0] > time.time():
            return None, []
        # The short-start guard is per slot. One recent replacement must not
        # delay unrelated slots whose long-running requests have just ended.
        recent = db.execute("""SELECT count(*) FROM events e JOIN jobs j USING(id)
            WHERE e.event='leased' AND e.at>? AND j.state NOT IN ('leased','sending','received','uncertain')""",
            (time.time() - interval,)).fetchone()[0]
        vacancies -= recent + cycle.reserved_lanes(db)
        if vacancies <= 0:
            return None, []
        cycle.prepare_studies(db, home, src)
        body = cycle.request_body(db, home, src, vacancies, rolling=True)
        if not body:
            return None, []
        ticket = cycle.sign_handoff(db, home, body)["ticket"]
        require(cycle.verified_handoff(db, home, ticket) == body, "派发交接失效")
        jobs = []
        for key in body["jobs"]:
            job = claim(db, src, 0, key, ticket if not jobs else None)
            if not job:
                break
            jobs.append(job)
        if jobs and not db.execute("SELECT 1 FROM jobs WHERE state='queued'").fetchone():
            generation = db.execute("SELECT max(rowid) FROM events WHERE event='leased'").fetchone()[0]
            event(db, str(generation), "queue_empty", "已领取最后一题，等待中控定时检查")
        return ticket, jobs


def tune_completed(db):
    # Decisions may settle after later requests have already finished.
    with atomic(db):
        rows = db.execute("""SELECT id,detail FROM events e WHERE event='load_sample'
            AND NOT EXISTS (SELECT 1 FROM events t WHERE t.event='tuning' AND t.id=e.id)
            ORDER BY e.rowid""").fetchall()
        for ticket, raw in rows:
            capacity.tune(db, ticket, json.loads(raw))


def run(db, home, interval):
    with worker(home):
        recover(db)
        if cycle.paused(db):
            return "paused"
        cycle.refresh_versions(db, home)
        src = cycle.freeze(home)
        plan(db, src, dispatch_only=True)
        cycle.extend(db, home, src)
        tune_completed(db)
        with ThreadPoolExecutor(max_workers=capacity.MAX_LANES) as pool:
            return pump(db, home, interval, pool)


def pump(db, home, interval, pool):
    active, groups = {}, {}
    draining = False
    failure = None
    retry_at = next_reduction = 0
    stopped_groups = []
    while True:
        reading = None
        # Always keep supervising active sockets, including while paused, when
        # an attestation changes or when another slot fails to start.
        if active:
            done, _ = wait(active, timeout=capacity.POLL_SECONDS, return_when=FIRST_COMPLETED)
            reading = capacity.sample()
            for group in groups.values():
                group["samples"].append(reading)
            for future in done:
                ticket, key, channel = active.pop(future)
                group = groups[ticket]
                try:
                    item = future.result()
                    if item["state"] in ("resource_stopped", "queued"):
                        draining = True
                    group["items"].append(item)
                    if len(group["items"]) == group["count"]:
                        args = (ticket, group["limit"], group["samples"], group["items"])
                        if any(i["state"] == "resource_stopped" for i in group["items"]):
                            # Rest starts when surviving sockets finish. Never let a
                            # later successful group hide the temperature cut.
                            stopped_groups.append(args)
                        else:
                            capacity.record(db, *args)
                        del groups[ticket]
                        event(db, "dispatch", "tick", str(group["count"]))
                except Exception as exc:
                    failure = exc
                    draining = True
            if active and capacity.stop_reason(reading):
                capacity.observe(db, reading, capacity.stop_reason(reading))
                channels = [(key, ch) for _, key, ch in active.values()]
                if time.monotonic() >= next_reduction and cycle.reduce_one(db, channels, reading):
                    draining = True
                    next_reduction = time.monotonic() + capacity.POLL_SECONDS
                continue
            if done:
                retry_at = 0
        if draining:
            if active:
                continue
            for args in stopped_groups:
                capacity.record(db, *args)
            if failure:
                raise failure
            return "draining"
        if active and (len(active) >= capacity.MAX_LANES or time.monotonic() < retry_at):
            continue
        try:
            if cycle.paused(db):
                draining = True
                continue
            if not db.execute("SELECT 1 FROM jobs WHERE state='queued' LIMIT 1").fetchone():
                if not active:
                    return "waiting"
                retry_at = time.monotonic() + 2
                continue
            if db.execute("SELECT next FROM control").fetchone()[0] > time.time():
                if not active:
                    return "cooldown"
                retry_at = time.monotonic() + 1
                continue
            width, initial = capacity.capacity(db, reading)
            if width <= len(active) + cycle.reserved_lanes(db):
                if not active:
                    if width:
                        return "reconciliation_required"
                    return "sensor_unavailable" if capacity.stop_reason(initial) == "sensor" else "cooling"
                retry_at = time.monotonic() + 1
                continue
            src = cycle.freeze(home)
            ticket, jobs = admit(db, home, src, width - len(active), interval)
            if not jobs:
                if not active:
                    return "waiting"
                retry_at = time.monotonic() + 2
                continue
            groups[ticket] = dict(limit=width, count=len(jobs), samples=[initial], items=[])
            for job in jobs:
                channel = local.Channel()
                future = pool.submit(cycle.run_slot, home, job, channel)
                active[future] = (ticket, job[0], channel)
            retry_at = time.monotonic() + 2
        except Exception as exc:
            if not active:
                raise
            failure = exc
            draining = True
