# 工作流与验收

- [文献拉取](fetch/README.md)负责来源发现和下载。已获得的 PDF、DOI、来源和失败回执属于持久文献库。
- [文献工作台](../tools/paper_workbench/README.md)读取文献库。手选入口只做导入、标记和查询。验收使用临时数据库和本地 PDF，重复导入后重新打开核对。
- [OLED 公式整理](../tools/oled-formulas/oled_formulas/README.md)通过[桌面客户端](../tools/codex_web_client/README.md)处理已有授权的公式批次。离线验收覆盖队列与旧回执。运行状态以实际 App 的批次号、暂停和接收记录为准。
- [菜单栏任务面板](../tools/desktop_widget/README.md)提供任务状态与控制、项目大小和推送入口。Web 栏按阶段汇总运行数，并通过[面板配置](infrastructure/config/task_panel_projects.json)调用[图谱查询](../fomula/study.py)读取相对最近快照新增的式形数。
- 在 paper 下执行 `make check` 检查组件边界，执行 `make test` 运行回归测试。两者均可用 `PYTHON` 指定已登记的解释器。

[手选文献制卡](manual_cards/README.md)从文献库自动登记正文、匹配补件并按篇排队，生成以图表、公式和实验条件为核心的阅读材料。
