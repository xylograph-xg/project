import json
from collections import Counter
from datetime import date
from pathlib import Path

from .queue import dump, today
from .sources import ROOT, save, sha


def register():
    entries = []
    for home in ("pilot", "live", "calibration"):
        folder = ROOT / home
        if not folder.exists():
            continue
        for path, source, reader in (
            ("benchmarks", "benchmark.py", "本地并发对比、温度与精确答案核查，隔离开发集"),
            ("queue.sqlite", "queue.py", "候选复算、队列、日报及 Host 任务面板只读计数" if home == "live" else "候选复算、队列和日报"),
            ("research.sqlite", "review.py", "study.py research 或隔离查询"),
            ("reviews.sqlite", "review.py", "可信导入与撤销"),
            ("review.key", "review.py", "本地回执校验，不分发"),
            ("review-locks", "review.py", "按候选互斥审核与重试，供 Host 查询在审状态"),
            ("copies", "sources.py", "隔离实验原式与课题基线"),
            ("reports", "report.py", "研究者"),
            ("source-view.json", "sources.py", "按图谱与查询源码指纹验签复用的原式摘录"),
            ("source-check.json", "sources.py", "原件与快照的限时签名校验"),
            ("host-error.log", "../host.py", "后台错误诊断"),
            ("host.lock", "../host.py", "定时审核与桌面发布互斥"),
            ("worker.lock", "rolling.py", "本地派发、回收和温控独占"),
            ("planner.lock", "../host.py", "独立补题进程互斥"),
            ("sleep.json", "../sleep_mode.py", "风扇设置恢复、Host 温控与面板睡眠状态"),
            ("sleep-start-day", "../sleep_mode.py", "上海日期，当日自动开启或手动关闭回执"),
            ("sleep.lock", "../sleep_mode.py", "睡眠模式切换互斥"),
            ("originals.lock", "../host.py", "桌面原件核对进程互斥及状态查询"),
            ("last-day", "cycle.py", "定时补发日报"),
            ("receipt.json", "calibration.py", "校准复核"),
        ):
            if (folder / path).exists():
                entries.append(
                    {
                        "path": home + "/" + path,
                        "producer": "../../project/host/discovery/" + source,
                        "consumer": reader,
                    }
                )
    path = ROOT / "reverse-index.json"
    raw = dump(
        {
            "parent": "../fomula/reverse-index.json",
            "entry": "../../project/host/README.md",
            "panel_reader": "../../project/tools/desktop_widget/desktop_widget/snapshot.py",
            "panel_config": "../../project/paper/infrastructure/config/task_panel_projects.json",
            "inputs": ["../fomula/research/exciton-energy-statistics/reverse-index.json"],
            "items": entries,
        }
    ).encode()
    if not path.exists() or path.read_bytes() != raw:
        save(path, raw)


def report(db, home, day=None, deliver=False):
    day = date.fromisoformat(day or today()).isoformat()
    rows = db.execute("SELECT * FROM events WHERE day=? ORDER BY rowid", (day,)).fetchall()
    counts = Counter(r["event"] for r in rows)
    lines = [
        f"# 激子平均能量探索日报 · {day} · {home.name}",
        "",
        "上海时间。按当天发生的事件计数，模拟审批不计入正式库。",
        "",
        "| 项目 | 次数 |",
        "| --- | ---: |",
    ]
    for label, k in (
        ("待派队列清零", "queue_empty"),
        ("中控选题", "planner_decision"),
        ("中控补题批次", "queue_refill"),
        ("自动调试", "tuning"),
        ("请求尝试", "sent"),
        ("已收回", "received"),
        ("资源保护中止", "resource_stopped"),
        ("送交 Codex", "codex_sent"),
        ("无发现", "none"),
        ("无效", "invalid"),
        ("重复", "duplicate"),
        ("待验证", "pending"),
        ("模型内证明", "proved"),
        ("被推翻", "refuted"),
        ("缺材料证据", "unsupported"),
        ("批准", "approve"),
        ("驳回", "reject"),
        ("修订", "revise"),
        ("挂起", "cannot_evaluate"),
        ("过期", "expired"),
        ("入库", "imported"),
        ("撤销", "rolled_back"),
        ("未确认", "uncertain"),
        ("等待本地依赖核对", "waiting_local"),
        ("核对后无回执结案", "no_receipt"),
        ("依赖失效", "blocked_dependency"),
        ("版本待复核", "version_hold"),
    ):
        lines.append(f"| {label} | {counts[k]} |")
    lines.extend(
        ["", "## 问题覆盖与裁决", "", "检验和去重分开计数。同一份回答可能同时计入被推翻和重复。", ""]
    )
    for r in rows:
        if r["event"] in ("load_sample", "tuning", "planner_decision", "no_new_conditions"):
            lines.append("    " + r["event"] + " " + " ".join(r["detail"].split())[:800])
        if r["event"] == "resource_step":
            lines.append(f"- 逐路停止请求 `{r['id']}`，触发读数 {r['detail']}")
        if r["event"] == "queue_refill":
            entry = json.loads(r["detail"])
            lines.append(f"- 待派 {entry['before']} 项，补入 {entry['added']} 项，补后 {entry['after']} 项，另有储备 {entry['reserve']} 项。")
        if r["event"] in ("imported", "rolled_back"):
            node = json.loads(r["detail"])
            action = "已入库" if r["event"] == "imported" else "已撤销"
            lines.append(
                f"- {action} `{node['id']}`，层级 `{node['layer']}`，来源 {len(node['sources'])} 条"
            )
        if r["event"] == "expanded" and r["detail"] != "0":
            lines.append(f"- 从 `{r['id']}` 新增 {r['detail']} 个单因素对照任务。")
    grouped = {}
    for r in rows:
        if r["event"] not in ("queued", "leased"):
            grouped.setdefault(r["id"], []).append(r)
    jobs = {r["id"]: r for r in db.execute(
        "SELECT id,branch,revision,answer FROM jobs WHERE id IN (SELECT id FROM events WHERE day=?)", (day,)
    )}
    for key, events in grouped.items():
        row = jobs.get(key)
        if not row:
            continue
        lines.append(f"- {key} · {row['branch']} v{row['revision']}")
        ans = row["answer"]
        if ans and any(r["event"] == "received" for r in events):
            try:
                answer = json.loads(ans)
            except (ValueError, TypeError, RecursionError):
                answer = None
            if not isinstance(answer, dict):
                lines.append("  * 回执格式异常，需核对原始记录")
                answer = {}
            usage = answer.get("usage")
            if not isinstance(usage, dict):
                usage = {}
            details = usage.get("completion_tokens_details")
            if not isinstance(details, dict):
                details = {}
            if answer.get("reasoning_effort"):
                lines.append(f"  * 档位 {answer['reasoning_effort']}，思考预算 {answer.get('thinking_budget', '未知')}，总输出上限 {answer.get('max_tokens', '未知')} token")
            lines.append(
                f"  * oMLX 请求 {answer.get('request')}，共 {usage.get('total_tokens')} token，思考 {details.get('reasoning_tokens', '未知')} token，耗时 {usage.get('total_time')} 秒"
            )
        for r in events:
            if r["event"] in (
                "invalid",
                "none",
                "refuted",
                "proved",
                "reject",
                "revise",
                "approve",
                "open_question",
                "cannot_evaluate",
                "uncertain",
                "waiting_local",
                "no_receipt",
                "blocked_dependency",
                "version_hold",
                "duplicate",
                "stopped",
            ):
                # Untrusted text is quoted as a code block, never active Markdown.
                lines.append(
                    "\n        "
                    + r["event"]
                    + " "
                    + " ".join(r["detail"].split())[:320].split("。{")[0]
                    + "\n"
                )
    if not counts["received"]:
        lines.append("当天没有模型回执。")
    if not counts["imported"]:
        lines.append("当天没有新增入库。")
    raw = ("\n".join(lines) + "\n").encode()
    name = f"fomula-{home.name}-{day}.md"
    target = home / "reports" / name
    if not target.exists() or target.read_bytes() != raw:
        save(target, raw)
    if deliver:
        dest = Path.home() / "ai" / name
        if dest.exists() and dest.read_bytes() != raw:
            dest = dest.with_name(dest.stem + "-" + sha(raw)[:12] + ".md")
        if not dest.exists():
            save(dest, raw)
        if dest.read_bytes() != raw:
            raise ValueError("日报目标冲突")
    return {"day": day, "file": "reports/" + name, "events": dict(counts), "sha256": sha(raw)}
