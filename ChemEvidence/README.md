# ChemEvidence

本地 OLED 方法证据库。当前收录 5 篇论文、10 份正文与 SI、5 张方法卡和 1 个冻结的文献参考算例。查询结果保留方法定义、输入条件、原文位置和缺失项。四张量化卡面向 QuantumLab，一张主客体薄膜 MD 卡面向 MDWorkbench。

## 从真实文献开始

在项目目录执行以下命令。已安装的本机实例可从第三行开始。

```sh
make bootstrap
make seed-library
./ce query
./ce assess cho-md
./ce compare aizawa-adc ehrmaier-adc ΔEST
./ce benchmarks
./ce export aizawa-adc
```

两篇七嗪论文都报告负的单三态能隙。一篇取 HzTFEX2 在 UMP2 优化的 T1 几何上的垂直差值，另一篇取母体七嗪在 MP2 优化的基态几何上的垂直差值。比较命令同时列出分子、几何、定义和单位差异。缺失值按未知处理。

| 入口 | 用途 |
| --- | --- |
| [文献来源和卡片](docs/sources.md) | 按 DOI 查找研究对象、方法证据和复现边界 |
| [方法卡规范](docs/methods.md) | 量化与 MD 字段、引用关系、比较和审核 |
| [验证基准规范](docs/benchmarks.md) | 参考值、冻结容差、运行材料与审核 |
| [接口文档](docs/interfaces.md) | CLI、外部回执、候选包和运行目录 |
| [复用审计](docs/reuse.md) | 既有项目接口、重复功能和实际验证范围 |
| [交付报告](docs/delivery.md) | 测试结果、文献复核和未验证项 |
| [初始库评估结果](../../process/ChemEvidence/demo/report.json) | 逐卡缺失项、风险与执行条件 |

## 安装与验收

Python 3.11 以上，使用 SQLite JSON 函数。依赖安装到 `~/venv/ChemEvidence`。首次从 [sources.json](seed/sources.json) 登记的本机文献库读取 PDF；其他机器可设置 `CHEMEVIDENCE_LIBRARY`，保持清单中的相对路径。文件需与登记的 SHA-256 一致。已有材料副本可离线重跑。

```sh
make doctor
make test
make demo
make ready
make source-check platform-check
```

`seed-library` 建立可持续修订的工作库。重复执行会保留已有的后续版本。`demo` 在运行目录的 demo 子库重建演示结果。使用 `CHEMEVIDENCE_DATA` 或 CLI 全局选项 `--data DIR` 可换库。独立安装可导入自有资料并运行单元测试；原库复核还需相邻 paper 的阅读环境。项目数据归属见[运行索引](../../process/ChemEvidence/reverse-index.json)。
