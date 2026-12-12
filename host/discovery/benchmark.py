"""Explicit, isolated oMLX concurrency comparison. No production claims or reviews."""
import fcntl
import http.client
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing
from fractions import Fraction

from . import capacity, local
from .physics import require, slopes, strict_json
from .queue import dump, weight_sums, worker
from .report import register
from .sources import ROOT, save

LIVE = ROOT / "live"
CASES = [dict(E=[1800, 1900, 2100], k=k, n=n, q=[50]*3, D=[10, 20, 30])
         for k, n in [([1, 4, 2], [1, 1, 1]), ([2, 6, 1], [2, 1, 1]),
                      ([3, 7, 2], [1, 2, 1]), ([1, 8, 3], [1, 1, 2])]]


def messages(i):
    return [dict(role="system", content="只做精确有理数计算。只输出一个 JSON 数组，包含两个分数字符串。"),
            dict(role="user", content=dump(dict(
                problem="独立衰减态 w'=−kw，按 survivors、photons 顺序计算均值初始斜率。"
                        "对两套加权和分别使用 (sum_wE*sum_wk−sum_wEk*sum_w)/sum_w²，"
                        "用整数分数表达，不要求约分，不要解释。",
                sums=weight_sums(CASES[i]))))]


def check(i, text):
    try:
        pair = strict_json(text)
        return (isinstance(pair, list) and len(pair) == 2 and all(type(v) is str for v in pair)
                and list(map(Fraction, pair)) == slopes(CASES[i]))
    except (TypeError, ValueError, ZeroDivisionError):
        return False


def activity():
    try:
        with closing(http.client.HTTPConnection("127.0.0.1", 8000, timeout=3)) as conn:
            conn.request("GET", "/admin/api/stats", headers=local.headers())
            with conn.getresponse() as response:
                data = local.read_response(response)["active_models"]
            return dict(active=data["total_active_requests"], waiting=data["total_waiting_requests"],
                        generating=sum(len(m["generating"]) for m in data["models"] if m["id"] == local.MODEL))
    except (local.Offline, OSError, http.client.HTTPException, ValueError, KeyError, TypeError, RecursionError) as exc:
        return dict(active=None, waiting=None, generating=None, error=type(exc).__name__)


def run_one(i, channel):
    start = time.monotonic()
    try:
        body = local.generation_request(messages(i))
        result = local.request("chat/completions", body, channel, timeout=300)
        choice = result["choices"][0]
        content = choice["message"]["content"]
        ok = result["model"] == local.MODEL and choice["finish_reason"] == "stop" and check(i, content)
        return dict(case=i, seconds=round(time.monotonic()-start, 3), ok=ok, request=result["id"],
                    usage=result["usage"], answer=content, finish=choice["finish_reason"])
    except Exception as exc:
        return dict(case=i, seconds=round(time.monotonic()-start, 3), ok=False, error=type(exc).__name__)


def stop_reason(sample):
    if None in (sample["peak"], sample["free"]):
        return "missing_sensors"
    if sample["peak"] >= 90 or sample["free"] < 12:
        return "thermal_or_memory"
    return None


def wave(ids, db):
    def paused():
        return db.execute("SELECT paused FROM control").fetchone()[0]
    deadline = time.monotonic() + 150
    while True:
        require(not paused(), "Host 已暂停")
        require(time.monotonic() < deadline, "等待降温或空闲超时")
        sample = capacity.sample()
        if not stop_reason(sample) and sample["peak"] < 70 and sample["free"] >= 20:
            usage = activity()
            if usage["active"] == usage["waiting"] == 0:
                break
        time.sleep(3)
    channels = [local.Channel() for _ in ids]
    started = time.time()
    start = time.monotonic()
    samples = [dict(t=0, **sample, **usage)]
    reason = None
    print("start", time.strftime("%T"), ids, sample, flush=True)
    with ThreadPoolExecutor(max_workers=len(ids)) as pool:
        futures = [pool.submit(run_one, i, c) for i, c in zip(ids, channels)]
        try:
            while wait(futures, timeout=.8).not_done:
                sample = capacity.sample()
                samples.append(dict(t=round(time.monotonic()-start, 2), **sample, **activity()))
                reason = stop_reason(sample) or ("paused" if paused() else None)
                if not reason and time.monotonic()-start > 240:
                    reason = "timeout"
                if reason:
                    break
        finally:
            for channel, future in zip(channels, futures):
                if not future.done():
                    channel.stop(reason or "interrupted", pending=True)
        items = [f.result() for f in futures]
    elapsed = round(time.monotonic()-start, 3)
    completed = sum("usage" in r for r in items)
    summary = dict(width=len(ids), completed=completed, wall=elapsed, peak=max(s["peak"] or 0 for s in samples),
                   min_free=min(s["free"] or 0 for s in samples),
                   generating=max(s["generating"] for s in samples if s["generating"] is not None), passed=sum(r["ok"] for r in items),
                   tokens=sum(r["usage"]["completion_tokens"] for r in items) if completed == len(ids) else None,
                   stop=reason)
    print(dump(summary), flush=True)
    return dict(started=started, summary=summary, samples=samples, items=items)


def main():
    os.umask(0o077)
    local.check()
    require(capacity.server_limit() >= 4, "服务端不足四路")
    folder = ROOT / "calibration" / "benchmarks"
    path = folder / time.strftime("%Y%m%d-%H%M%S.json")
    data = dict(profile=local.profile(), cases=CASES, waves=[], origin="隔离开发集，非正式研究")
    with worker(LIVE), (LIVE / "host.lock").open("a") as lock, closing(sqlite3.connect(
            (LIVE / "queue.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not db.execute("SELECT 1 FROM jobs WHERE state IN ('leased','sending','uncertain')").fetchone(), "在途请求")
        require(not path.exists(), "当前批号已有记录")
        print(path, flush=True)
        for ids in ([0, 1], [2, 3], [0, 1, 2, 3]):
            data["pending"] = ids
            save(path, dump(data).encode())
            register()
            result = wave(ids, db)
            data["waves"].append(result)
            data.pop("pending")
            save(path, dump(data).encode())
            if result["summary"]["stop"] or result["summary"]["completed"] != len(ids):
                break


if __name__ == "__main__":
    main()
