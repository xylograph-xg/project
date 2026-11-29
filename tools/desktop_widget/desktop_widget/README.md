# desktop_widget 接口

[原生面板](TaskPanel.swift) 使用 [JSON 快照](snapshot.py)。默认 CLI 与 `--panel` 返回同一结构，包含 `updated`、`rows`、`ended`、`commands`、`warnings`、`app`。Python 调用沿用 `from desktop_widget.api import snapshot` 后调用 `snapshot.snapshot()`。通用项目读取各自的 task-status.json，研究项目沿用 studies 下的任务登记。

| 入口 | 宿主提供的数据或动作 |
| --- | --- |
| P1 状态 | 优先读取 fetch.api.fetch_service__panel_status(config) 的 state 和可选 log。现有宿主从 fetch.api.fetch_service__paused(config) 和 keeper 心跳读取状态。拉取进度和最近结束时间来自同一 catalog 的任务与尝试记录。 |
| P1 控制 | python -m desktop_widget.control start 或 pause 调用 fetch.api.fetch_service__control(config, paused=bool)，由 fetch 持久化选择并控制原 keeper。已有宿主由 core 的控制回执持久化选择，调用 fetch.api.fetch_service__start 或 fetch_service__request_stop。 |
| P5 状态 | App 的 /healthz、启动器登记、任务页事件和 macOS 原生窗口。oled_formulas.api.owner_status(config) 返回 adopted、requested、state、pid、folder、last_observation、last_queue_observation。待处理、归档和待核对批数来自 display-equations/queue.sqlite3。 |
| P5 控制 | python -m oled_formulas start 或 pause，由公式组件处理登记、互斥、恢复和调度。 |
| 手动导入与标记 | 只读 catalog 的 manual_literature_items、工作台发起的 import 任务、记载当前 decision 和 seed 的 papers。每类展示至多 100 条，实际操作使用工作台。 |
| 工作台 | paper/workbench/commands/启动文献工作台.command 启动宿主，打开工作台按钮访问本机 8767 端口。 |
| 发布与大小 | 推送调用相邻 tools/public_export/publish_project.py 的 --push 入口。大小在后台统计宿主上一级 project。 |

宿主使用 PAPER_WORKSPACE_ROOT 指定 paper 根目录，使用 workspace.json 和配置解析实际目录。[构建启动器](启动任务面板.command) 将解释器与宿主路径写入 App 的 Info.plist。App 状态观测与队列登记独立，缺少证据的读数显示为待观测。

[公开接口清单](interface.json) · [Python 导出](api.py) · [包声明](pyproject.toml) · [App 任务页观测](app_windows.py) · [P1 控制](control.py) · [宿主配置](panel_config.py) · [回归测试](tests)

公开 Python 调用为 `desktop_widget.api.snapshot.snapshot(root=ROOT, question_root=None, *, panel=False)` 和 `desktop_widget.api.control.control_fetch(config, paused)`，后者接收布尔暂停意图并返回宿主回执。
