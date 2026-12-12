import argparse
import fcntl
import json
import os
import signal
import sqlite3
import subprocess
import time
from contextlib import closing

from . import calibration, local
from .cycle import daily
from .physics import require
from .queue import (
    REVIEW_READY,
    atomic,
    block_dependents,
    close_unanswered,
    connect,
    dump,
    end,
    event,
    recover,
    run_one,
    status,
    today,
    worker,
)
from .report import register, report
from .review import CloudFailure, checked_receipt, inspect, install, lookup, review, review_lock, rollback
from .sources import ROOT, freeze, save


def serve(db, home, interval, once):
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with worker(home):
        recover(db)
        started = time.time_ns()

        def requested():
            if stopping:
                return True
            try:
                return int((home / "stop").read_text()) >= started
            except FileNotFoundError:
                return False
            except (OSError, ValueError):
                # The persistent pause bit still gates every claim.
                return False

        while not requested():
            if not once:
                daily(db, home, refresh=False)
            control = db.execute("SELECT * FROM control").fetchone()
            if not control["paused"] and control["next"] <= time.time():
                try:
                    key = run_one(db, home, interval)
                    if key:
                        print(dump({"id": key, "day": today()}), flush=True)
                        report(db, home)
                    else:
                        db.execute("UPDATE control SET next=max(next,?)", (time.time() + interval,))
                except (OSError, ValueError, KeyError, EOFError) as exc:
                    if once:
                        raise
                    event(db, "worker", "blocked", type(exc).__name__)
                    print("输入不可用，保留队列", type(exc).__name__, flush=True)
            if once:
                return status(db)
            register()
            for _ in range(min(interval, 60)):
                if requested():
                    break
                time.sleep(1)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="默认使用隔离区，正式审批和写入需分别显式授权")
    parser.add_argument(
        "command",
        choices=[
            "handoff",
            "inbox",
            "dispatch",
            "publish",
            "probe",
            "once",
            "serve",
            "stop",
            "pause",
            "resume",
            "status",
            "replay",
            "review",
            "import",
            "rollback",
            "graph",
            "report",
            "calibrate",
            "reconcile",
        ],
    )
    parser.add_argument("key", nargs="?")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--allow-cloud", action="store_true")
    parser.add_argument("--limit", type=int, default=2)
    parser.add_argument("--ticket")
    parser.add_argument("--prefer", choices=["two", "flat", "yield", "response", "equal"])
    parser.add_argument("--interval", type=int, default=900)
    parser.add_argument("--mock", choices=["approve", "reject", "revise", "cannot_evaluate"])
    parser.add_argument("--layer", choices=["open", "derived", "none"], default="none")
    parser.add_argument("--reason")
    parser.add_argument("--next")
    parser.add_argument("--not-sent", action="store_true")
    parser.add_argument("--retry-event", type=int)
    parser.add_argument("--planner-event", type=int)
    parser.add_argument("--no-receipt-event", type=int, metavar="ROWID",
                        help="人工确认请求已结束且无可用回执，保留原事件且不重发")
    args = parser.parse_args()
    cmd = args.command
    if args.no_receipt_event is not None:
        require(cmd == "reconcile" and args.key and args.reason and not args.not_sent
                and args.planner_event is None and args.retry_event is None,
                "结案须指定本地任务、发送事件和已结束且无回执的核对依据")
    if args.planner_event is not None:
        require(cmd == "reconcile" and args.live and args.not_sent and args.key and args.reason
                and args.retry_event is None, "仅凭未发送证据核对正式选题事件")
    home = ROOT / ("live" if args.live else "pilot")
    require(1 <= args.interval <= 86400, "间隔需在 1–86400 秒内")
    if cmd == "probe":
        local.check()
        return local.complete([{"role": "user", "content": "Reply only OK"}])
    if cmd == "calibrate":
        require(not args.live, "仅隔离校准")
        return calibration.run()
    with closing(connect(home)) as db:
        return execute(db, home, args)


def execute(db, home, args):
    cmd, key = args.command, args.key
    register()
    if args.retry_event is not None:
        require(cmd == "review" and args.live and args.allow_cloud and key and not args.mock
                and args.reason and not args.not_sent, "指定发送记录重试需要正式审核、任务号与授权理由")
        return review(db, home, key, retry_event=args.retry_event, reason=args.reason)
    if cmd in ("handoff", "inbox"):
        from .cycle import inbox, issue

        require(args.live and not args.mock and not key, "交接仅用于正式队列")
        return issue(db, home, args.limit) if cmd == "handoff" else inbox(db, home)
    if cmd in ("dispatch", "publish"):
        from .cycle import cycle

        require(args.live and not args.mock and not key, "自动化仅使用正式队列，禁止模拟")
        require(cmd == "dispatch" or (args.allow_cloud and args.apply), "审核发布需 --allow-cloud --apply")
        if cmd == "dispatch":
            from .cycle import await_cooldown

            require(args.ticket and not args.prefer, "请在审核完成后凭 inbox 的 --ticket 派发")
            require(1 <= args.limit <= 8, "派发上限需在 1–8 之间")
            await_cooldown(db, home, args.ticket)
        result = cycle(db, home, cmd, args.limit, args.interval, args.prefer, args.ticket)
        if cmd == "publish" and not result.get("paused"):
            from .cycle import issue

            result["handoff"] = issue(db, home, args.limit)
        return result
    if cmd in ("once", "serve"):
        require(not args.live, "正式队列只接受审核后的 dispatch --ticket，隔离区可用 once 或 serve")
        return serve(db, home, args.interval, cmd == "once")
    if cmd == "stop":
        db.execute("UPDATE control SET paused=1")
        save(home / "stop", str(time.time_ns()).encode())
        return {"stop_requested": True, "paused": True}
    if cmd in ("pause", "resume"):
        db.execute("UPDATE control SET paused=?", (int(cmd == "pause"),))
    if cmd in ("status", "pause", "resume"):
        return status(db)
    if cmd == "graph":
        return lookup(home, key, freeze(home)["snapshot"])
    if cmd == "report":
        return report(db, home, key)
    if cmd == "replay":
        result = inspect(db, key)
        return dict(result, receipt=checked_receipt(db, home, key, result))
    if cmd == "reconcile":
        if args.no_receipt_event is not None:
            close_unanswered(db, key, args.no_receipt_event, args.reason)
            return status(db)
        require(args.reason and args.not_sent, "仅凭未发送证据解锁")
        if args.planner_event is not None:
            from .planner import confirm_not_sent
            confirm_not_sent(db, home, key, args.planner_event, args.reason)
            return status(db)
        with review_lock(home, key), atomic(db):
            row = db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()
            if row and row[0] == "review" and args.live:
                event(db, key, "codex_cleared", args.reason)
                return status(db)
            require(row and row[0] == "uncertain", "非待核对项")
            end(db, key, "queued", args.reason)
            block_dependents(db)
        return status(db)
    if cmd == "import":
        return install(db, home, key, freeze(home, require_original=True), args.apply)
    if cmd == "rollback":
        return rollback(db, key, args.apply)
    if cmd == "review":
        with (home / "review.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            keys = [
                r[0]
                for r in db.execute(
                    "SELECT id FROM jobs j WHERE state='review' AND (? IS NULL OR id=?) "
                    f"AND (? OR {REVIEW_READY}) ORDER BY rowid LIMIT 5",
                    (key, key, key is not None or not args.allow_cloud),
                )
            ]
            if args.mock:
                require(
                    not args.live and key and args.next and args.reason,
                    "模拟审批需隔离区、ID、理由与下一步",
                )
                return review(
                    db,
                    home,
                    key,
                    {"decision": args.mock, "layer": args.layer, "reason": args.reason, "next": args.next},
                )
            if not args.allow_cloud:
                return [inspect(db, k) for k in keys]
            require(args.live, "云端审批限正式队列")
            results = []
            for k in keys:
                try:
                    results.append(review(db, home, k))
                except (BlockingIOError, CloudFailure) as exc:
                    if key is not None:
                        raise
                    results.append(dict(id=k, error=type(exc).__name__))
            return results


if __name__ == "__main__":
    try:
        result = main()
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError, local.Offline, KeyError) as exc:
        raise SystemExit(str(exc))
    finally:
        if ROOT.exists():
            register()
