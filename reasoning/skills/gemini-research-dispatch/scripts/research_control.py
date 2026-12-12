"""Durable, line-scoped research decisions and evidence for the local OLED campaign."""

import hashlib
import json
import math
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

SHANGHAI = timezone(timedelta(hours=8))


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


def save(path, obj):
    atomic(path, (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode())


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_due(start):
    start = datetime.fromtimestamp(start, SHANGHAI)
    due = start.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    if due - start < timedelta(minutes=20):
        due += timedelta(hours=1)
    return due


def control_dir(batch, job):
    return batch / "control" / job.get("controlKey", job["researchLine"].replace(" ", "-"))


def evidence(batch, job):
    return batch / "acceptance" / (job["id"].replace(" ", "-") + ".json")


def accepted(batch, job):
    path = evidence(batch, job)
    if not path.exists():
        return False
    try:
        record = read(path)
        return (
            record["status"] == "accepted"
            and record["id"] == job["id"]
            and record["session"] == job.get("session")
            and all(
                digest(batch / name) == fingerprint for name, fingerprint in record["files"].items()
            )
            and str(job["result"]) in record["files"]
            and job["receipt"] in record["files"]
            and str(Path(job["workdir"]) / "verify.py") in record["files"]
        )
    except (ValueError, KeyError, OSError):
        return False


def physical_checks(output):
    lines = [line[11:] for line in output.splitlines() if line.startswith("OLED_GATE: ")]
    if len(lines) != 1:
        raise ValueError("需输出唯一 OLED_GATE 数值证据")
    checks = json.loads(lines[0])
    if not checks["dimensions"] or not checks["limits"]:
        raise ValueError("量纲与极限检查均须非空")
    for test in checks["dimensions"]:
        left, right = test["lhs"], test["rhs"]
        if (
            not test["name"]
            or len(left) != 7
            or len(right) != 7
            or not all(type(x) in (int, float) and math.isfinite(x) for x in left + right)
            or left != right
        ):
            raise ValueError("量纲指数不匹配")
    for test in checks["limits"]:
        actual, expected, tol = (test[k] for k in ("actual", "expected", "atol"))
        if (
            not test["name"]
            or not test.get("regime")
            or not all(
                type(x) in (int, float) and math.isfinite(x) for x in (actual, expected, tol)
            )
            or tol < 0
            or abs(actual - expected) > tol
        ):
            raise ValueError("极限数值超差")
    return checks


def snapshot(batch, job, now):
    """Capture actual progress once, independently of a chat or model turn."""
    if now.minute < 55 or not job.get("dispatchTime"):
        return
    due = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    if due < first_due(job["dispatchTime"]):
        return
    snap = batch / "hourly-snapshots" / due.strftime("%Y%m%d-%H") / (job["id"] + ".md")
    if snap.exists():
        return
    progress = batch / job["progress"]
    content = progress.read_text() if progress.exists() else "当前工作区尚无 progress.md。"
    atomic(
        snap,
        (
            f"# {job['id']} 本地进展快照\n\n取证 {now.isoformat()}，报告截止 {due.isoformat()}。\n"
            f"来源 {progress}。此件仅记录已有进展。\n\n{content}\n"
        ).encode(),
    )


def collect_hourly(batch, job, now):
    """Mirror completed, due worker reports without overwriting a different delivery."""
    if not job.get("dispatchTime"):
        return
    work = batch / job["workdir"]
    initial = first_due(job["dispatchTime"])
    for path in work.glob("hourly-????????-??.md"):
        try:
            due = datetime.strptime(path.name, "hourly-%Y%m%d-%H.md").replace(tzinfo=SHANGHAI)
        except ValueError:
            continue
        if due < initial or due > now:
            continue
        record = batch / "hourly-deliveries" / job["id"] / (path.stem + ".json")
        dest = Path.home() / "ai" / f"OLED-{job['id']}-{path.name}"
        if record.exists() and dest.exists() and digest(dest) == digest(path):
            continue
        content = path.read_bytes()
        if not content.strip():
            continue
        if dest.exists() and dest.read_bytes() != content:
            job["hourlyIssue"] = f"{due.isoformat()} 交付版本冲突，保留两端"
            continue
        try:
            deliver_once(path, dest)
        except ValueError as exc:
            job["hourlyIssue"] = str(exc)
            continue
        save(
            record,
            {
                "source": str(path),
                "delivery": str(dest),
                "sha256": digest(dest),
                "due": due.isoformat(),
            },
        )


def deliver_once(source, target):
    """Publish a complete independent copy; detect concurrent or later differences."""
    content = source.read_bytes()
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        try:
            try:
                os.link(out.name, target)
            except FileExistsError:
                pass
        finally:
            os.unlink(out.name)
    if target.read_bytes() != content:
        raise ValueError(f"交付指纹冲突，保留原件与当前版本：{target}")
