# MolRegistry

在本机按分子图登记 OLED 材料，追溯结构、实验性质与构象的来源。核心工具是 Python CLI、SQLite 和 SHA-256 文件对象库。公共结构参考随安装包提供，日常使用可离线运行。

## 从本机开始

在本目录运行以下命令。查询返回 JSON，名称有歧义时请使用返回的 molecule_id。

```sh
./molreg stats
./molreg search CBP
./molreg show 4CzIPN
./molreg queue
./molreg verify
```

本机环境在 `~/venv/MolRegistry`。查询、导入、构象与恢复入口见 `./molreg --help`。数据在 [运行目录](../../process/MolRegistry/)，[反向索引](../../process/MolRegistry/reverse-index.json) 记录产生方与使用方。当前可查 4CzIPN 在脱气甲苯中的 PLQY 与两个衰减寿命。寿命的激发、检测条件与页码随数值保存。[原文](https://doi.org/10.1002/advs.202505338)

## 新安装与迁移

需要 Python 3.11 或更新版本、带 InChI 的 RDKit 和 cclib。在 macOS/Linux 中从源码目录执行以下命令。

```sh
python3 -m venv ~/venv/MolRegistry
~/venv/MolRegistry/bin/python -m pip install .
~/venv/MolRegistry/bin/molregistry seed
```

Windows PowerShell 可执行 `py -3.13 -m venv "$HOME/venv/MolRegistry"`，再运行 `& "$HOME/venv/MolRegistry/Scripts/python.exe" -m pip install .` 和 `& "$HOME/venv/MolRegistry/Scripts/molregistry.exe" seed`。跨机复制现有研究数据请使用下文的快照流程，可保留 molecule_id。新库独立分配内部 ID。全局选项 `--root DIR` 或环境变量 `MOLREGISTRY_DATA` 指定数据根。macOS ARM64 已实测，其他平台需在当地验证依赖轮子与外部引擎。

## 登记与审核

```sh
./molreg import materials.smi --source '课题组结构清单 v1'
./molreg import structures.sdf --source '合作方 SDF 批次'
./molreg import samples.csv --source '实验室清单'
./molreg import run.log --format log --source 'Gaussian 作业 172'
./molreg review 12 accept --by '审核人姓名' --reason '逐项比对的证据与位置'
```

- SMILES 文件每行写一个结构，可在空格后附名称。CSV、JSON 数组、JSONL 支持 `name,smiles,external_id,aliases,role,basis` 等字段，可附 `formula,inchikey,inchi,formal_charge` 校验声明。CSV 的 aliases 用竖线分隔，JSON 可用字符串数组。JSON 还支持 PubChem PUG PropertyTable，结构应包含带立体信息的 SMILES。
- SDF 逐条处理。MOL、MOL2 保存原文件、解析版本与规范异构 SMILES。PDB 关闭距离连键，以待核验坐标导入。XYZ 支持多帧；Gaussian、ORCA 等日志通过 cclib 提取最后可读坐标，计算成功或几何收敛需要另外核验。
- 同一来源、文件哈希、记录位置重复导入可复用回执。规范异构分子图相同才复用内部身份。重名、外部 ID 对应新图、来源声明冲突、工具无法表达的结构均保留记录。名称待定项可用 `relate 旧ID 已核验ID resolved_as --source 依据` 追溯。库中计数包含这些待定项。
- 规范化步骤包括 RDKit 化学检查、芳香性处理、可折叠氢的移除和规范排序。原始字节和记录位置始终可查。分子图保留片段、立体、同位素、电荷和自由基。局域电荷或连接变化会送审。InChIKey 用于查询与来源核对，互变异构体可共享标准 InChIKey。
- 质子化、氧化还原、互变和立体异构关系用 `relate` 显式提交。电子态用 `state 分子 标签 --charge Q --multiplicity M --source 依据` 登记，电荷变化应先登记相应分子图。状态标签由来源定义。
- `CHECKED` 对结构表示已与参考核对，或由具名审核人确认。材料角色另附分类依据。初始库中部分用途沿用项目清单；PubChem 的结构核验覆盖身份。结构核验、性质审核与计算收敛分别记录。

## 实验或计算性质

用 `./molreg property 分子 observations.json --source DOI或原始文件标识 --evidence 原始证据文件` 导入，支持单条或数组。以下为已发表的记录格式。

```json
{"name":"PLQY","value":94.0,"unit":"%","kind":"experimental","conditions":{"solvent":"toluene","atmosphere":"degassed"},"locator":"PDF p.3, Table 1 row 1"}
```

条件对象可记录温度、溶剂、主体、掺杂率、设备与方法，未知条件可填 unknown。计算值使用 calculated，可用 state 指定电子态。同条件不同值进入审核。原始 JSON、证据文件和审核决定可以追溯。复用本机文献卡的入口见 [表 1 导入器](tools/load_table1.py)，其核对原文哈希、行、单位与样品。

## 构象与计算回执

```sh
./molreg conform BPhen --charge 0 --multiplicity 1 --count 8 --seed 42 --rms 0.5 --torsion-tolerance 0.15
./molreg show BPhen
```

用户提供基态电荷和自旋多重度。程序检查分子状态、电子数、未指定立体中心、片段和参数覆盖。当前力场适用域为闭壳层、单片段、MMFF94s 参数齐全的有机分子，硼及金属配合物单独处理。缺失电子态会暂停；超出支持范围返回 UNSUPPORTED。

每个集合保存 ETKDGv3 种子、RDKit 版本、迭代上限、初始构象与预优化几何。仅在同一集合内按 MMFF94s 能量处理收敛候选，单位 kcal/mol。去重使用保持手性的重原子自同构映射与最佳刚体对齐。存在可比较的非环扭转时，同时检查无权重扭转指纹差异。映射数超过 4096 时标为 MAPPING_LIMIT 并保留候选。RMSD 和扭转阈值、随机种子及采样规模均会影响保留结果。这是有限采样。

`show` 的 conformers 中可选择状态为 KEPT 的构象编号。下例的 5 是本机 BPhen 的一个预优化构象。

```sh
./molreg job 5 xtb
./molreg refine 5 xtb --chem ../ChemRuntime/chem --timeout 600
./molreg refine 5 crest --chem ../ChemRuntime/chem --timeout 600
```

外部优化为可选依赖。refine 调用 ChemRuntime 的公开提交与执行命令，任务队列位于 MolRegistry 数据根内。每个输入指纹保留作业号；同一请求可读取已保存的终态。也可将 job 输出交给科研服务器的 ChemRuntime，传回作业目录后执行 `./molreg receive 作业目录`。接收时核对输入、几何编号、原子顺序、状态及文件清单哈希。GFN2-xTB 的能量单位为 Eh，与 MMFF94s 分开存储。CREST 使用 ChemRuntime 的 GFN2/quick 参数与该引擎的默认随机设置，回执可追溯，逐帧几何待审。程序没有跨方法能量排序入口。

带拓扑的三维 SDF 采样可用 `./molreg md 分子 frames.sdf --source 轨迹与帧段 --method 方法 --version 软件版本` 导入，逐帧检查登记的分子图，标记 md_sampled。MD 轨迹本体可保留在原研究数据目录。格式与失败诊断详见 [本机验收](../../process/MolRegistry/acceptance/report.md)。

## 存储、导出与恢复

数据库表定义与版本升级脚本在 [migrations](molregistry/migrations/)。打开旧库会在同一事务中顺序迁移。文件表保存相对路径、长度与 SHA-256。structures 关联原始与规范化对象，geometries 和 conformers 关联计算集合与父构象。sources、dataset_files 与 imports 提供证据及导入定位。大文件逐块写入对象库。审核保留说明、审核人和 UTC 时间。CLI 返回 JSON，可直接重定向；job 可导出带原子顺序的 XYZ 及计算条件。

```sh
./molreg backup ~/process/MolRegistry/backups/run-01
./molreg --root ~/process/MolRegistry/backups/run-01 restore ~/process/MolRegistry/backups/restored-01
./molreg --root ~/process/MolRegistry/backups/restored-01 verify
```

备份使用 SQLite 在线快照，再复制该快照登记的对象，核对外键、数据库完整性和每个文件的哈希后发布。目标必须为新目录。可携带快照到新机器，在新环境恢复后用 --root 选取。备份覆盖注册库及已接收计算的归档对象；进行中的后台队列、诊断临时目录及解释器由各自环境维护。

## 相邻项目与测试

- [paper 工作区接口](../paper/workspace.json) 提供文献与审核卡。[公式知识图谱](../fomula/README.md) 提供公式与条件说明。MolRegistry 导入有证据定位的结构或数值。
- [ChemRuntime](../ChemRuntime/README.md) 提供 xTB 与 CREST 执行。已发现的下游包括通过 job 读取几何的 [QuantumLab](../QuantumLab/quantumlab/registry.py) 和通过 show 读取已登记 MOL 对象的 [MDWorkbench](../MDWorkbench/mdworkbench/integrations.py)。
- 在已安装的环境执行 `python -m unittest discover -s tests -v`。测试覆盖相同图、质子化、自由基、互变异构、立体与同位素区别，多格式输入、未知坐标、电子态门槛、条件化性质、构象与快照损坏检测。

[QuantumLab 的接口使用登记](docs/consumers/QuantumLab.md)

接口的提供方登记见 [ChemRuntime 消费方索引](../ChemRuntime/docs/consumers/MolRegistry.md) 和 [paper 数据卡消费方索引](../paper/infrastructure/docs/consumers/MolRegistry.md)。QuantumLab 的反向入口在[本项目消费方索引](docs/consumers/QuantumLab.md)。
