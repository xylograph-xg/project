# MDWorkbench

本机可从芳香分子混合物配置生成经检查的三维初态，也可用 216 个 SPC/E 水分子练习 GROMACS、轨迹分析和向量子化学导出。OLED 多层装箱及局部环境接口处于实验阶段。已完成的本机验证见 [验收报告](docs/实测.md)。

## 第一次运行

在本项目目录执行。首次安装需要 ARM64 Homebrew、网络及磁盘空间；Python 依赖按锁文件建立独立环境。

```sh
make bootstrap
make doctor
make test
make demo
```

`make ready` 连续运行环境盘点、测试与完整演示。演示打印一个独立结果目录，其中的 `report.md` 可进入装箱记录、SPC/E 阶段统计、氧氧 RDF 和构象包。每次运行使用新目录。单独运行 `./mdw water` 可获得包括结构、预处理拓扑、实际 MDP、检查点和 EDR 的完整算例。

## 从自己的问题选择入口

| 任务 | 命令或说明 |
|---|---|
| 比较分子数量与质量掺杂 | `./mdw compose examples/packing/mixture.json` |
| 生成三个不同种子的初态 | `./mdw pack examples/packing/mixture.json --count 3` |
| 导入自包含力场方法包并预处理 | `./mdw audit-bundle 路径` |
| 接续已有检查点并验证后续阶段 | `./mdw resume 运行目录`，生产任务另需原批准文件 |
| 计算氧氧 RDF | `./mdw analyze examples/water-rdf.json sample.tpr sample.xtc`，轨迹路径指向运行目录内的 execution |
| 提取完整水分子和邻域 | `./mdw extract examples/water-export.json sample.tpr sample.xtc` |
| 构建几何邻接图 | `./mdw network examples/water-network.json sample.tpr sample.xtc` |
| 读取已登记的构象 | `./mdw registry-geometry BPhen 5`，编号以本机登记为准 |
| 提交独立调度的最小化参考任务 | `./mdw chem-reference` |
| 导入有权使用的课程文件 | `./mdw import-course training/incoming/课例 --source '资料名称、版本及取得途径'` |

轨迹入口支持 `--start`、`--stop`、`--stride`（原文件帧序号，零起点，左闭右开）。无周期盒的结构可用 `--nonperiodic`。分析代码一次载入选定帧，适合教学和小体系。大规模生产轨迹需另行验证内存和采样方案。

## Python API

```python
from pathlib import Path
from mdworkbench.workflow import water
from mdworkbench.analysis import read, analyze

run = water()
top = run / "execution/sample.tpr"
frames = read(top, top.with_suffix(".xtc"), stride=2)
oxygen_msd = analyze(frames, {"analysis": "msd", "selection": "name OW"})
```

体系定义、算法和交接格式见 [体系配置](docs/体系配置.md)、[分析与 OLED 接口](docs/分析与交接.md)、[力场及方法审核](docs/方法审核.md) 和 [培训资料接入](training/README.md)。运行区由 [数据索引](../../process/MDWorkbench/reverse-index.json) 反向定位到本项目。

## 相邻项目

调度通过 ChemRuntime 的 `submit/work/show` 公共命令，独立的 `CHEM_DATA` 随回执存档。阶段化 MD 在本项目运行。MolRegistry 通过私有只读来源快照上的 `show` 取得身份和几何记录，解析对象前匹配 SHA256。导出的 XYZ、原子映射、电子态与采样信息可交给 QuantumLab。三个相邻项目均可缺席，核心装箱与教学流程仍可使用。[ChemRuntime](../ChemRuntime/chem) · [MolRegistry](../MolRegistry/pyproject.toml) · [QuantumLab](../QuantumLab/qlab)
