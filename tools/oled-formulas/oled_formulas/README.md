# OLED 行间公式整理

本项目处理已准入 OLED 文献的完整 PDF 页面。它把多篇论文的页图与文字坐标打成 ZIP，当前通过 Codex Web GPT 临时聊天转录行间公式，默认 GPT-6.2 Sol Extra High，额度不足时仅回退到 Sol High，按篇保存公式、代码与可回查的原文路径。单篇论文可以跨多个批次，覆盖范围见结果的 `pages_checked`。

## 在哪里查看结果

在任务面板的“公式整理”行查看 Codex Web GPT 的活动回合、批次进度和结果目录。数据根目录由 `infrastructure/data/formula-only-control.json` 的 `folder` 指定。以下路径相对于该数据根目录。

| 文件 | 用途 |
| --- | --- |
| `display-equations/by-paper/<paper_id>.json` | 按篇查看原文路径、原文哈希、已检查页、公式和待复核项 |
| `display-equations/batches/<六位批次号>/batch.zip` | 重看实际发送的页图、布局与清单 |
| 同批次的 `attempt.json`、`response.txt` | 核对实际模型、提交回执与网页原回答 |
| 同批次的 `formulas.jsonl`、`equations/` | 逐行读取公式记录，对照原图裁切。Python 表达式仅在可转写时提供 |
| `display-equations/queue.sqlite3`、同目录的 `status.json` 和 `window-observation.json` | 持久队列、后台状态与最近一次网页观测 |

## 运行入口

使用 [公式命令](../../../paper/infrastructure/oled-formulas.command) 的 `status`、`start`、`pause`。独立 LaunchAgent `local.paper.oled-formulas` 运行 `serve`，用 `formula-app-owner.lock` 和 `formula-app-owner-status.json` 表示所有权与当前状态。控制文件保留四份旧暂停哈希，专属意图记在 `app_enabled`。面板可用 `oled_formulas.api.owner_status(config)` 或只读 CLI 状态。首次接管及回滚按[切换手册](../CUTOVER.md)操作。

## 当前源码

App 派发与回执收取见 [app_queue.py](app_queue.py)。[formula_queue.py](formula_queue.py) 负责排队和发布，[formula_only.py](formula_only.py) 维护启停、范围和原文校验。[display_equations.py](display_equations.py)、[formula_pilot.py](formula_pilot.py) 和 [formula_results.py](formula_results.py) 处理页图、原回答和按篇结果。[legacy_receipts.py](legacy_receipts.py) 只读取历史上传及释放记录，供 App 判断批次是否曾发送。

旧 Chrome 派发、收取和故障恢复的处理方法见[历史归档](../旧网页分支处理方法.md)。

受保护的并行请求遇到明确的 HTTP 400 会话检查占用，且没有任务执行进展时，原批按已确认失败进入队尾。本位置冷却 30 秒，累计三次升至 300 秒，本位置成功后清零。账户额度和其他不确定失败继续使用共享退避。

暂停时停止派发；已发批次继续收取和保存回执，最后一个批次收尾后进入已暂停状态。

网页明确返回对话次数上限时，OLED 队列共享 30 分钟冷却，到期放行一次探测。再次受限则重新计时。明确未发送的冻结任务自动排队，面板手动启动或显式执行 start 时，若无在途请求，立即放行一次对话限额探测。自动调度仍按 30 分钟冷却，探测成功后恢复并发。

[重试队列](retry_queue.py)将可重投的失败批次追加到现有队尾，最多 5 并行。再次失败至少等 60 秒并重新排到末尾，重启保留顺序。沿用原批号、输入指纹和对话额度冷却。已发布、超时未确认、范围排除或证据冲突的记录单列。原回答和回执归入批次的 prior-results/retry-序号。状态字段 retry_waiting 和 retry_blocked 分别统计等待重试和暂不派发的批次。
