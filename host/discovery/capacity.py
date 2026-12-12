"""Local admission limits for oMLX. Temperatures in °C, memory in percent."""
import ctypes
import json
import re
import subprocess
import time

from . import local
from .queue import dump, event
from .sources import ROOT

SMC = "/Applications/Stats.app/Contents/Resources/smc"
_SYSCTL = getattr(ctypes.CDLL(None), "sysctlbyname", None)
_TEMPERATURE = re.compile(
    r"(?m)^[ \t]*\[?(?:Tg|Tp|TC)\w{2}\]?(?:[ \t]*[:=][ \t]*|[ \t]+)(\d+(?:\.\d+)?)(?=\s|°|$)"
)


def memory_free():
    """Read the macOS memory-pressure percentage without launching a second process."""
    value = ctypes.c_int()
    size = ctypes.c_size_t(ctypes.sizeof(value))
    if (_SYSCTL and _SYSCTL(b"kern.memorystatus_level", ctypes.byref(value), ctypes.byref(size), None, 0) == 0
            and size.value == ctypes.sizeof(value) and 0 <= value.value <= 100):
        return value.value
    return None


def sample():
    values = {}
    for key, command in (("peak", [SMC, "list", "-t"]), ("free", ["/usr/bin/memory_pressure", "-Q"])):
        try:
            if key == "free":
                free = memory_free()
                if free is not None:
                    values[key] = free
                    continue
            raw = subprocess.check_output(command, text=True, timeout=3, stderr=subprocess.DEVNULL)
            if key == "peak":
                sensors = _TEMPERATURE.findall(raw)
                values[key] = round(max(float(v) for v in sensors if 5 <= float(v) <= 125), 1)
            else:
                values[key] = int(re.findall(r"(\d+)%", raw)[-1])
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
            values[key] = None
            values.setdefault("errors", {})[key] = (
                "unrecognized_reading" if isinstance(exc, (ValueError, IndexError)) else type(exc).__name__
            )
    if (ROOT / "live/sleep.json").exists():
        values["sleep"] = True
    return values


def server_limit():
    try:
        settings = local.settings()
        return max(1, min(8, int(settings["scheduler"]["max_concurrent_requests"])))
    except (OSError, KeyError, ValueError, TypeError):
        return 1


MAX_LANES = 4
CEILING = 100
QUIET_CEILING = 90
POLL_SECONDS = 1
RESTART_BELOW = 90
REST_SECONDS = 60


def stop_reason(current):
    ceiling = QUIET_CEILING if current.get("sleep") else CEILING
    if current["peak"] is not None and current["peak"] >= ceiling:
        return "temperature"
    if current["free"] is not None and current["free"] < 12:
        return "memory"
    if current["peak"] is None or current["free"] is None:
        return "sensor"
    return None


def lanes(current, last, maximum):
    if stop_reason(current):
        return 0
    maximum = min(MAX_LANES, maximum)
    if current["free"] < 20:
        maximum = min(maximum, 2)
    # The former temperature controller's width is not a limit for this policy.
    if not last or "stopped" not in last:
        return maximum
    width = last["limit"]
    if last["errors"] or (last["quality"] is not None and last["quality"] < .5):
        maximum = min(maximum, max(1, width - 1))
    if last["stopped"]:
        if current["peak"] >= RESTART_BELOW:
            return 0
        maximum = min(maximum, max(1, width - 1))
    elif current["peak"] >= RESTART_BELOW:
        maximum = min(maximum, width + 1)
    return maximum


def observe(db, reading, reason):
    """Log transitions, not one record per second of a persistent outage."""
    row = db.execute("SELECT event,detail FROM events WHERE event IN "
                     "('capacity_blocked','capacity_restored') ORDER BY rowid DESC LIMIT 1").fetchone()
    blocked = row and row[0] == "capacity_blocked"
    if reason:
        if not blocked or json.loads(row[1])["reason"] != reason:
            event(db, "sensors", "capacity_blocked", dump(dict(reading, reason=reason)))
    elif blocked:
        event(db, "sensors", "capacity_restored", dump(reading))


def capacity(db, reading=None):
    prev = db.execute("SELECT id,detail FROM events WHERE event='load_sample' ORDER BY rowid DESC LIMIT 1").fetchone()
    current = sample() if reading is None else reading
    width = lanes(current, tune(db, prev[0], json.loads(prev[1])) if prev else None, server_limit())
    observe(db, current, None if width else (stop_reason(current) or "restart_temperature"))
    return width, current


def record(db, ticket, limit, samples, items):
    if not items:
        return
    # A missing reply reserves a lane, but supplies no quality measurement.
    completed = [i for i in items if i["state"] not in ("resource_stopped", "uncertain", "no_receipt")]
    good = sum(i["status"] == "proved" or i["state"] == "none" for i in completed)
    errors = sum(i["state"] == "queued" for i in items)
    stopped = sum(i["state"] == "resource_stopped" for i in items)
    data = dict(limit=limit, count=len(items), errors=errors, stopped=stopped,
                unanswered=len(items) - len(completed) - stopped,
                quality=good / len(completed) if completed else None)
    for name, reduce in (("peak", max), ("free", min)):
        readings = [s[name] for s in samples]
        data[name] = None if None in readings else reduce(readings)
    if data["stopped"]:
        db.execute("UPDATE control SET next=max(next,?)", (time.time() + REST_SECONDS,))
    event(db, ticket, "load_sample", dump(data))


def tune(db, ticket, last):
    """Assess the previous batch only after its review decisions have settled."""
    prior = db.execute("SELECT detail FROM events WHERE id=? AND event='tuning'", (ticket,)).fetchone()
    if prior:
        return json.loads(prior[0])
    body = db.execute("SELECT body FROM trusted.handoffs WHERE id=?", (ticket,)).fetchone()
    if not body:
        return last
    keys = json.loads(body[0])["jobs"][:last["count"]]
    placeholders = ",".join("?" for _ in keys)
    jobs = db.execute(f"SELECT state,answer,reason FROM jobs WHERE id IN ({placeholders})", keys).fetchall()
    if len(jobs) != len(keys):
        return last
    if any(j["state"] in ("review", "approve", "leased", "sending", "received", "uncertain") for j in jobs):
        return last
    jobs = [j for j in jobs if j["state"] not in ("resource_stopped", "no_receipt")]
    counts = {s: sum(j["state"] == s for j in jobs) for s in ("invalid", "reject", "revise", "imported")}
    truncated = unknown = budget_hits = 0
    for job in jobs:
        try:
            answer = json.loads(job["answer"])
        except (ValueError, TypeError, RecursionError):
            answer = None
        if not isinstance(answer, dict) or not isinstance(answer.get("finish"), str):
            unknown += 1
        else:
            truncated += answer["finish"] == "length"
            usage = answer.get("usage")
            details = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
            tokens = details.get("reasoning_tokens") if isinstance(details, dict) else None
            budget = answer.get("thinking_budget", local.THINKING)
            if type(tokens) is int and type(budget) is int and tokens >= budget > 0:
                budget_hits += 1
    reasons = " ".join(j["reason"] or "" for j in jobs if j["state"] in ("reject", "revise", "invalid"))
    previous = db.execute("SELECT detail FROM events WHERE event='tuning' ORDER BY rowid DESC LIMIT 1").fetchone()
    last_quality = json.loads(previous[0])["quality"] if previous else None
    failures = sum(counts[s] for s in ("invalid", "reject", "revise"))
    quality = min(last["quality"], (len(jobs) - failures) / len(jobs)) if jobs and last["quality"] is not None else None
    feedback = "检查分母、符号、根和分支端点，逐一核对假设，保留最小反例。"
    thinking, output = local.THINKING, local.EXTENDED_OUTPUT if truncated else local.OUTPUT
    if last.get("stopped"):
        diagnosis = "资源保护已逐路停发，复核触发读数与剩余任务质量"
    elif truncated:
        diagnosis = "上轮发生截断，增加输出余量，核对下一批完整率"
    elif budget_hits:
        diagnosis = "思考预算已用满，核对推导完整性和反例覆盖，不推定输出截断"
    elif counts["invalid"]:
        diagnosis = "上轮结构错误，检查字段和当前任务编号，核对下一批无效率"
        feedback = "输出前核对字段集合、题号和固定数组，candidate 禁止增加 reason。"
    elif counts["reject"] or counts["revise"]:
        diagnosis = "上轮未通过独立复核，加强反证，跟踪下一批复核通过率"
    else:
        diagnosis = "在完整率和独立审核通过率稳定时试升并发，监测峰温"
    if any(term in reasons for term in ("换算", "乘法", "约分", "公共因子", "算术", "缩放")):
        feedback = ("保留分数原始分子分母并交叉相乘，再把全部光子权重除以 10000，"
                    "两次斜率须完全相同。核对 claim、推导与预测三个字段的基准数值。")
    elif any(term in reasons for term in ("重复", "新研究结果", "旧提交", "无增量")):
        feedback = "对照旧实例，明确新前提、改变的结论及最小反例。只有分类勘误时返回 none。"
    adjustment = dict(last, quality=quality, previous_quality=last_quality, outcomes=counts,
                      truncated=truncated, unknown_finish=unknown, thinking_budget_hits=budget_hits,
                      diagnosis=diagnosis, feedback=feedback,
                      thinking=thinking, output=output)
    event(db, ticket, "tuning", dump(adjustment))
    return adjustment
