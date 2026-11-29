# 文献目录和拉取运行时

[公开接口](interface.json)包含 Catalog、原文身份及存储检查、拉取暂停与并发设置、手选种子准入，以及 P5 使用的原文记录和控制文件读写。

现有 LaunchAgent 从 `fetch.fetch_service` 启动监督进程 `core.runtime --fetch-only`，由 `core.cli worker --loop --lane fetch` 领取发现、获取、回退和原文导入任务。等待存储和失败重试沿用原任务。Catalog 打开既有数据库时保留文献、人工决定、阅读状态、历史任务和回执。读取旧绝对路径的适配器见 [paths.py](paths.py)。

在 paper 目录下使用项目解释器运行 `python -m core.cli --config <配置文件> fetch-status` 可读取现有所有者状态。拉取控制和发现接口见 [fetch](../../fetch/README.md)。
