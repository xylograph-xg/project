# 复用审计与接口兼容性

审计对象为相邻源码目录和本机已授权的论文、SI 及计算回执。调查采用只读方式；新项目在工具箱追加 read 的调用方登记。已有论文库、公式和图谱的生产内容保留原状。

| 对象 | 已有能力及契约 | 本次决策和验证 |
| --- | --- | --- |
| [doi](../../oled_doi_downloader/README.md) 与 [fetchpdf](../../tools/fetchpdf/README.md) | DOI/OA 获取；无可用全文进入队列；paper 有既成下载适配器 | 直接接收 PDF 和元数据。本批次材料均来自本机，无下载任务 |
| [read](../../tools/read/README.md) | parser__parse_pdf 返回 page_count 和 page_texts，正文、SI 各自从 1 编页 | 独立复核命令调用公开 API 读 10 份原件。日常校验只用 PyMuPDF 检查指定原页，不建 OCR 或全文解析服务 |
| [paper 工作台](../../tools/paper_workbench/README.md) 与[手选卡](../../paper/manual_cards/README.md) | 原文、精读稿及补件配对，有阅读索引 | 使用文献库中同名原件和补件子目录。跳过生成的精读稿；Aizawa 的 SI 明确使用本机 DOCX 的 PDF 转换件 |
| [文献质量评分](../../paper/infrastructure/docs/authorizations/20261009-paper-quality-rubric.md) | 论文质量分、证据核验分和人工决定 | 分值针对论文与制卡。方法复现使用独立的输入完整性、运行回执和算例误差检查 |
| [公式提取](../../tools/oled-formulas/README.md) 与[fomula](../../fomula/trust.py) | 公式库有审核、页码冲突和可见性过滤；符号推导已有独立校验 | 方法端只保存明确的公式 ID、物理量定义、适用条件。本批次无经核对的公式 ID，关系数组为空 |
| [ChemRuntime](../../ChemRuntime/chemruntime/model.py) | 按 engine/task 校验 Job；部分引擎仅支持固定参数 | 已实测参考结果 JSON 的导入和无损导出；支持的教学模板不能替代论文中的 ADC(2)、Gaussian 或 NAMD 工作流 |
| [MolRegistry](../../MolRegistry/molregistry/ingest.py) | SDF、XYZ 等结构、分子与构象标识及哈希 | 已核对种子回执往返。未知的论文几何保留为缺失，未将同名分子的任意构象绑定到卡片 |
| [QuantumLab](../../QuantumLab/quantumlab/workflow.py) | inputs、steps、profile、override；PySCF/xTB 方法模板，原生报告列明方法、来源和单位 | 实测导入报告并重导；量化候选包保留论文引擎。运行机型、基组、激发态算法和优化几何需逐项映射 |
| [MDWorkbench](../../MDWorkbench/mdworkbench/workflow.py) | 原生 bundle 需要 start.gro、拓扑、力场、阶段 MDP 和 protocol；生产有独立批准入口 | 实测模拟回执往返。MADN 薄膜论文使用 NAMD/GAFF，现有水教学方案的电荷、混合规则和拓扑不适用 |
| [模型派发](../../tools/codex_web_client/README.md) | 已有队列、限额和外发恢复机制 | 本批走本地读取及结构化导入，付费派发 0 次。远程模型提取、预算扣减与断点派发尚未联调 |

本项目新增的职责限于方法卡、证据绑定、条件比较、预登记算例、版本审核与交换。下载、OCR、通用文献评分、结构注册、轨迹求解、量化求解及正式图谱发布均有既有责任方。Schema 使用已核对的[JSON Schema Draft 2020-12](https://json-schema.org/draft/2020-12/schema)。
