"""Hold a research seat across sequential Codex turns; publish only verified output."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import UUID

from interruption import snapshot
from research_control import (
    atomic,
    control_dir,
    deliver_once,
    digest,
    evidence,
    first_due,
    physical_checks,
    read,
    save,
)

GATE = """先按当前主控裁决处理问题。实际运行 verify.py，用物理推导和独立方法交叉验证；
脚本 stdout 最后一行输出 OLED_GATE: 后接一行 JSON，dimensions 为非空数组，每项 name、lhs、rhs
（按 kg,m,s,A,K,mol,cd 的七个 SI 指数从物理公式两侧分别计算）；limits 非空，每项 name、regime、
actual、expected、atol，实际值由模型计算，预期值独立推导，报告解释容差依据和适用域。
阶段报告须说明最强反例和推导边界。阶段未满35分钟继续作有判别力的检验，不可用等待凑时间。
真正提前止步时写 disposition.json，含 kind（BLOCKED 或 REFUTED）、reason、evidence（工作区内
含实际反证或缺量分析的文件名，可为多个文件名的数组）。重大证伪和新竞争机制写 kind=REFUTED 或 NEW_MECHANISM，并写
baseline_summary.md，保留命题、已验算结果、反例、父来源及未知量。交接建议写 next-question.md。
只写本工作区。任务书指定的最终报告及明确引用文件名的回执仍须交付。"""


def replay(cwd, python, logfile):
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp).resolve()
        home = Path.home()
        allow = [cwd.resolve(), home / "venv", scratch]
        exceptions = ["(require-not (subpath " + json.dumps(str(p)) + "))" for p in allow]
        for p in cwd.resolve().parents:
            exceptions.append("(require-not (literal " + json.dumps(str(p)) + "))")
        exceptions.append("(require-not (literal " + json.dumps(str(home)) + "))")
        profile = (
            "(version 1)(allow default)(deny network*)(deny process-fork)"
            "(deny file-write* (require-not (subpath " + json.dumps(str(scratch)) + ")))"
            "(deny file-read-data (require-all (subpath "
            + json.dumps(str(home))
            + ") "
            + " ".join(exceptions)
            + "))"
        )
        cmd = ["/usr/bin/sandbox-exec", "-p", profile, python, "-I", "-B", str(cwd / "verify.py")]
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(scratch),
            "TMPDIR": str(scratch),
            "OPENBLAS_NUM_THREADS": "1",
            "MPLCONFIGDIR": str(scratch),
        }
        with logfile.open("wb") as out:
            res = subprocess.run(
                cmd,
                check=False,
                cwd=cwd,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=150,
            )
        if res.returncode:
            raise ValueError(f"verify.py 退出 {res.returncode}，见 {logfile.name}")
        return physical_checks(logfile.read_text())


def disposition(cwd):
    cwd = cwd.resolve()
    path = cwd / "disposition.json"
    if not path.is_file():
        return {}
    data = read(path)
    names = data.get("evidence")
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
        raise ValueError("evidence 需给出工作区内的文件名或非空文件名数组")
    if data["kind"] not in ("BLOCKED", "REFUTED", "NEW_MECHANISM") or not data["reason"].strip():
        raise ValueError("提前交接缺少物理依据")
    for name in names:
        source = (cwd / name).resolve()
        if not source.is_relative_to(cwd) or not source.is_file() or not source.stat().st_size:
            raise ValueError(f"提前交接证据无效：{name}")
    if data["kind"] in ("REFUTED", "NEW_MECHANISM") and not (cwd / "baseline_summary.md").is_file():
        raise ValueError("转向需 baseline_summary.md")
    return data


def run(batch, spec, codex):
    job = read(spec)
    cwd = (batch / job["workdir"]).resolve()
    control = control_dir(batch, job) / "direction.md"
    target = (batch / job["result"]).resolve()
    receipt = batch / job["receipt"]
    report = cwd / target.name
    accepted_file = evidence(batch, job)
    history = spec.parent
    initial = (batch / job["dispatch"]).read_text()
    session = job.get("resumeSession")
    if job.get("repairLegacy"):
        session = job["session"]
    cutoff = first_due(job["dispatchTime"]).strftime("%Y-%m-%d %H:%M")
    if job.get("contextMode") == "clean":
        initial = job["question"] + "\n共同基线材料：\n" + (cwd / "baseline_summary.md").read_text()
    elif job.get("repairLegacy"):
        initial = (
            job["question"] + "\n复核此前阶段草稿，从物理定义独立重建所用上游假设。"
            "旧报告和 verify.py 已由主控留档。新结果写入本轮指定文件，原先公开的报告只读。"
        )
    prompt = initial
    for attempt in range(1, 9):
        round_dir = history / f"turn-{attempt:02d}"
        round_dir.mkdir()
        local_receipt = round_dir / "final.txt"
        instruction = control.read_text() if control.is_file() else ""
        project_rules = Path(__file__).resolve().parents[3] / "AGENTS.md"
        gate = f"项目约定（只读）　{project_rules}。如本轮未查新，标明优先权未知。\n{GATE}" if attempt == 1 else f"沿用首次验收约定，完整任务书在 {history / 'turn-01/prompt.txt'}。"
        if attempt == 1 and job.get("contextMode") == "clean" and instruction.strip() == job["question"].strip():
            prompt = initial[len(job["question"]):].lstrip()
        body = (
            f"主控当前最高优先科研方向（覆盖旧任务书与自拟续题）：{instruction or '继续已登记方向'}\n"
            f"稳定方向文件 {control}，自然检查点重读。实际工作区 {cwd}。首报上海时间 {cutoff}，"
            f"之后逐小时写 hourly-YYYYMMDD-HH.md 总结并继续。\n{prompt}\n{gate}\n"
            f"本阶段报告 {report}，脚本 {cwd / 'verify.py'}。"
        )
        atomic(round_dir / "prompt.txt", body.encode())
        cmd = [codex, "-a", "never", "-s", "workspace-write", "exec", "-C", str(cwd)]
        if session:
            cmd.append("resume")
        cmd += [
            "--skip-git-repo-check",
            "--json",
            "-m",
            "gpt-6.2-astra",
            "-c",
            'model_reasoning_effort="' + job["effort"] + '"',
            "-o",
            str(local_receipt),
        ]
        if session:
            cmd.append(session)
        cmd.append("-")
        events = round_dir / "events.jsonl"
        # A live canonical event file lets the existing panel and controller learn the UUID.
        canonical = batch / job["events"]
        if not canonical.exists():
            events.touch()
            os.link(events, canonical)
        with events.open("wb") as out, (round_dir / "cli.log").open("wb") as err:
            result = subprocess.run(
                cmd, check=False, cwd=cwd, input=body.encode(), stdout=out, stderr=err
            )
        if result.returncode:
            note = snapshot(batch, job, round_dir, "cli_error")
            save(round_dir / "handoff-unverified.json", note)
            raise ValueError(f"CLI 中断（{note['cause']}），见 {round_dir / 'handoff-unverified.json'}")
        try:
            with events.open() as stream:
                first = json.loads(stream.readline())
                actual = str(UUID(first["thread_id"]))
                completed = any(
                    json.loads(line).get("type") == "turn.completed" for line in stream if line.strip()
                )
            if first.get("type") != "thread.started" or (session and actual != session) or not completed:
                raise ValueError("启动 UUID 或回合完成事件未验证")
        except (ValueError, KeyError, TypeError, AttributeError):
            save(round_dir / "handoff-unverified.json", snapshot(batch, job, round_dir, "unconfirmed_turn"))
            raise
        session = actual
        try:
            decision = disposition(cwd)
            if (
                not report.is_file()
                or not report.stat().st_size
                or report.name not in local_receipt.read_text()
            ):
                raise ValueError("报告或回执不匹配")
            checks = replay(cwd, job["verifyPython"], round_dir / "verify.log")
            if time.time() - job["dispatchTime"] < 35 * 60 and decision.get("kind") not in (
                "BLOCKED",
                "REFUTED",
            ):
                raise ValueError("阶段未满35分钟，继续比较竞争模型、反例或探测边界")
            if (control.read_text() if control.is_file() else "") != instruction:
                raise ValueError("运行期间主控更新方向，核对新裁决后再交付")
        except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
            prompt = (
                f"在同一工作区继续，从已确认结果推进。验收反馈：{exc}。最新复算日志见 {round_dir}。"
            )
            save(round_dir / "gate.json", {"accepted": False, "reason": str(exc)})
            continue
        atomic(receipt, local_receipt.read_bytes())
        files = {
            job["result"]: digest(report),
            job["receipt"]: digest(receipt),
            str(Path(job["workdir"]) / "verify.py"): digest(cwd / "verify.py"),
        }
        if target.exists() and digest(target) != files[job["result"]]:
            raise ValueError("交付目标已有不同版本")
        save(
            accepted_file,
            {
                "id": job["id"],
                "session": session,
                "status": "accepted",
                "checks": checks,
                "disposition": decision,
                "files": files,
                "turn": attempt,
                "log": os.path.relpath(round_dir / "verify.log", batch),
            },
        )
        deliver_once(report, target)
        return
    raise ValueError("同阶段连续八次未通过，保留席位待主控查证")


if __name__ == "__main__":
    batch, spec = map(Path, sys.argv[1:3])
    j = read(spec)
    import drain

    save(spec.parent / "owner.json", {"pid": os.getpid(), "identity": drain.identity(os.getpid())})
    try:
        run(batch, spec, sys.argv[3])
    except Exception as exc:
        save(spec.parent / "issue.json", {"issue": str(exc)})
        atomic(batch / j["workdir"] / "exit-code.txt", b"1\n")
        raise
    atomic(batch / j["workdir"] / "exit-code.txt", b"0\n")
