# 工具目录

每个一级目录对应一个工具。打开对应的 README 即可查看运行条件、调用命令和输入输出。说明中的相对路径以该说明所在目录为起点。

| 工具 | 用途 |
| --- | --- |
| [literature_explorer](literature_explorer/README.md) | 按主题发现文献，筛选候选并扩展引文。支持 Python 和 CLI。 |
| [paper_workbench](paper_workbench/README.md) | 导入手选文献，生成原文与精读对照索引、全屏阅读、改名、首页小结编辑及版本刷新。 支持出版商题名与手选补件识别。 |
| [codex_web_client](codex_web_client/README.md) | 通过持久队列向 Codex Web GPT 提交任务，按批号收取回答并核对结果，支持 OLED 重试指令留档、受保护的失败重试、并行位置独立退避和对话恢复探测。 |
| [desktop_widget](desktop_widget/README.md) | 提交研究问题并查看结果清单、打开科研咨询与结论目录、查看科研 CLI 及原桌面会话的运行与交付数、Host 睡眠与风扇读数、窗口顶部与菜单栏的正常网页数和 Host 在途请求数、精读与公式运行数、新增公式数、Web 阶段和队尾重试数量、project 总大小及超过 3 MB 的项目和工具，读取 JSON 快照，或发布 project 公开源码。 |
| [read](read/README.md) | 从 PDF 解析分页文本、图式证据和逐字引文。 |
| [visual_panel](visual_panel/README.md) | [Plot](../plot/README.md) 与 [Beamer](../beamer/README.md) 共用的工作区、画布缩放及自动适配。 |
| [fetchpdf](fetchpdf/README.md) | 按 DOI 下载公开原文，保存固定上游版本及许可证。 |
| [tool_registry](tool_registry/README.md) | 登记使用方，写入前检查双向链接，按源码指纹核对实现和外置测试，生成快照并记录审查回执。 |

上表的业务工具均在各自目录维护源码。跨项目依赖可查[工具登记表](registry.json)和[使用项目索引](projects.json)。
