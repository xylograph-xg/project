# 原生任务面板

从 [paper 工作台启动器](../../paper/workbench/commands/启动任务面板.command) 打开面板。首次构建需要 macOS 和 Swift 编译器。面板每 20 秒刷新，也支持立即刷新、置顶和菜单栏重开。

- P1 显示拉取服务、在途任务和最近结束回执，支持手动启停。
- P5 显示 Codex Web GPT 的原生窗口、App 活动任务数、任务页最近观测和公式队列回执。公式开关控制已登记的 App 队列。
- 手动导入与标记显示原文入库记录、当前阅读决定和种子标记。用户从工作台办理导入或修改标记。
- 顶栏提供 project 源码推送和目录大小。统计包含隐藏普通文件，跳过符号链接。明细按目录大小降序显示超过 3,000,000 字节的一级项目及 `tools/<工具名>`。同一工具内的子目录合并计入该工具。

从 paper 根目录获取 JSON 快照：

```sh
PYTHONPATH=infrastructure/bootstrap:. infrastructure/environments/web/bin/python -m desktop_widget.snapshot --panel
```

[工具源码与宿主接口](desktop_widget/README.md) · [构建启动器](desktop_widget/启动任务面板.command)

“手动导入与标记”列出可制卡的手选文献，按篇预览发送轮数、加入队列、查看刷新时间或打开[材料与回执](../../paper/manual_cards/README.md)。

关闭公式整理开关后，面板在收取剩余回执期间显示“正在排空”。

Codex Web GPT 启动后保留五个任务页，面板分别显示空闲页数和实际活动任务数。
