# desktop_widget 接口

[原生面板](TaskPanel.swift) 使用 [JSON 快照](snapshot.py)。默认 CLI 与 `--panel` 返回同一结构，包含 `updated`、`rows`、`ended`、`commands`、`warnings`、`app`。Python 调用沿用 `from desktop_widget.api import snapshot` 后调用 `snapshot.snapshot()`。通用项目读取各自的 task-status.json，研究项目沿用 studies 下的任务登记。

| 入口 | 宿主提供的数据或动作 |
| --- | --- |
| P1 状态 | 优先读取 fetch.api.fetch_service__panel_status(config) 的 state 和可选 log。现有宿主从 fetch.api.fetch_service__paused(config) 和 keeper 心跳读取状态。拉取进度和最近结束时间来自同一 catalog 的任务与尝试记录。 |
| P1 控制 | python -m desktop_widget.control start 或 pause 调用 fetch.api.fetch_service__control(config, paused=bool)，由 fetch 持久化选择并控制原 keeper。已有宿主由 core 的控制回执持久化选择，调用 fetch.api.fetch_service__start 或 fetch_service__request_stop。 |
| P5 状态 | App 的 /healthz、启动器登记及任务页事件。readingTurns 与 formulaTurns 读取手选精读队列和已登记公式客户端的 sending 数，与 active_browser_turns 核对。合计不符或缺少证据时两项为 null；已知无活动回合时两项为零。oled_formulas.api.owner_status(config) 返回 adopted、requested、state、pid、folder、last_observation、last_queue_observation。待处理、归档和待核对批数来自 display-equations/queue.sqlite3。 |
| P5 控制 | python -m oled_formulas start 或 pause，由公式组件处理登记、互斥、恢复和调度。 |
| 手动导入与标记 | 只读 catalog 的 manual_literature_items、工作台发起的 import 任务、记载当前 decision 和 seed 的 papers。每类展示至多 100 条，实际操作使用工作台。 |
| 工作台 | paper/workbench/commands/启动文献工作台.command 启动宿主，打开工作台按钮访问本机 8767 端口。 |
| 发布与大小 | 推送调用相邻 tools/public_export/publish_project.py 的 --push 入口。大小在后台统计宿主上一级 project。 |

宿主使用 PAPER_WORKSPACE_ROOT 指定 paper 根目录，使用 workspace.json 和配置解析实际目录。[构建启动器](启动任务面板.command) 将解释器与宿主路径写入 App 的 Info.plist。App 状态观测与队列登记独立，缺少证据的读数显示为待观测。

[公开接口清单](interface.json) · [Python 导出](api.py) · [包声明](pyproject.toml) · [App 任务页观测](app_windows.py) · [P1 控制](control.py) · [宿主配置](panel_config.py) · [回归测试](tests)

公开 Python 调用为 `desktop_widget.api.snapshot.snapshot(root=ROOT, question_root=None, *, panel=False)` 和 `desktop_widget.api.control.control_fetch(config, paused)`，后者接收布尔暂停意图并返回宿主回执。

Web 栏只汇总活动任务，网页出现回答时显示“提取结果”。快照保留任务页的详细事件供程序查询。总览每 20 秒刷新；活动页超过 60 秒没有新事件时显示“待观测”。公式调度在有任务时等待完成通知，最多等 2 秒即复查；有空位时优先取已备料批次，取到排队批次后再准备材料。派发前复核原件与页图，网页接收附件需要额外时间。

Web 面板可见时，独立的[只读监视器](web_watch.py)每秒查看启动器日志增量。读取到上传开始、附件就绪、发送确认或完成事件就提前核对任务页。上传期间例行检查间隔为 1 秒。从同一回合确认发送到提取最终回答的 160 对历史事件估算，P10、P50、P90 约为 78、200、499 秒。由此选定 80、200、500 秒三个固定分界，四档检查间隔分别为 12、4、6、15 秒；临近分界会提前复查。并行页取最短间隔。切换栏目或窗口不可见时退出额外观测进程；全局查询、目录大小和公式调度沿用原入口。

宿主在[面板配置](../../../paper/infrastructure/config/task_panel_projects.json)的 paper 条目用相对路径 `formula_study` 指定[图谱查询](../../../fomula/study.py)。总览调用 `new-count`，将结果写入可选字段 `app.formulaNewCount`。统计不可用时返回 null。公式队列行的 `queuedBatches` 为仍在排队的批数。

宿主项目条目可用 `codex_cli` 适配器，从项目根的 task-status.json 读取 tasks。每项含 id、title、result 和 receipt，后两项相对于登记目录解析。运行观测使用 pid 和 processIdentity（C 语言环境下 ps 的 lstart、comm，空白归一化）。桌面续派记录使用 executionMode=desktop-thread、session 和 desktopTurn。按当前持有写锁的会话及其最新回合的 inProgress 状态计数。queued 为 true 表示已登记待办。非空报告和提及报告文件名的最终回执用于判定交付；缺少依据时显示待核对。

科研 CLI 项目可在面板配置的 `folders` 中按按钮标签登记目录，相对路径以配置文件所在目录为基准。快照的 `folders` 返回分组、标签和已解析目录。桌面页显示当前任务并可在 Finder 打开登记目录。历史回执仍可从快照的 `ended` 查询。

窗口顶部与菜单栏统一显示“网页 n，Host m”，详情显示“本地模型 m”。网页取更新的 healthy 观测。可选配置 hostQueue 按配置文件所在目录解析为 Host 的 live 目录。快照通过只读 SQLite 事务读取 queue.sqlite，结合 worker.lock 核对 sending 数，返回 Host 行的 hostParallel。无在途请求为 0，缺库、读取失败或在途记录丢失工作锁时为 null。review.lock 和审核事件只用于显示审批状态。面板不派发或审核研究任务。宿主配置指向本机 Host 队列时，Host 分组通过相邻项目的[睡眠控制入口](../../../host/sleep_mode.py)读取状态，用户点击时传入 on 或 off。面板每 5 秒刷新风扇读数，切换会短暂重启 Stats。CLI 批次总览行保留 cliRunning 和 cliQueued。

顶部「你想了解什么？」支持回车或点击「提交问题」。面板按宿主配置 `researchQuestions.inbox` 原子保存每条提问，整点主控答复后可点「查看结果」打开 `researchQuestions.results`。两个路径均相对面板配置文件解析。

公式 queuedBatches 包含等待重试的批次。详情单列队尾重试和暂不派发数量，旧队列仍按原字段显示。
