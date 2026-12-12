# OLED 材料入门实验：预测 TADF 分子的溶液发光峰位

给定热活化延迟荧光（TADF）分子的 SMILES 和溶剂，预测光致发光（PL）峰值能量与波长。先回答一个小问题：同样使用分子指纹，小型神经网络能否比岭回归更准确地预测未见分子？

## 在本机运行

在本目录执行。已有模型时可以直接预测。示例来自测试集第 831 号记录，甲苯中实测 556 nm，本机 MLP 预测 575.02 nm，岭回归预测 526.56 nm。

```sh
~/venv/nn/bin/python run.py predict 'CC1(C)c2ccccc2N(c2ccnc3cccnc23)c2ccccc21' --solvent toluene
```

重新训练并评估：

```sh
~/venv/nn/bin/python run.py train
```

新环境使用 Python 3.13。先执行 `python3.13 -m venv ~/venv/nn` 和 `~/venv/nn/bin/python -m pip install -r requirements.txt`，再训练一次。首次训练从 GitHub 下载四个 CSV 并校验 SHA-256，之后可离线运行。CPU 即可。

原始数据在 [raw](../../process/nn/raw/)，每次训练写入独立的[结果目录](../../process/nn/runs/)。`predict` 自动读取最近一次完整训练的 `model.npz`。同目录下 `test.csv` 逐条列出论文 DOI、输入、实测与预测，`test.png` 展示预测与实测的对应关系，`metrics.json` 记录指标、选定参数和排除项。[反向索引](../../process/nn/reverse-index.json)

## 2026-12-10 首轮结果

测试集含 78 个训练和验证阶段均未见的分子。MAE 越小越好。先对每条预测按 λ (nm) = 1239.842 / E (eV) 换算，再计算波长误差。

| 方法 | MAE (eV) | MAE (nm) | 能量 R² | 未见论文子集 MAE (nm) |
| --- | ---: | ---: | ---: | ---: |
| 训练集平均能量 | 0.3045 | 60.58 | −0.018 | 53.50 |
| 岭回归 | 0.1564 | 29.84 | 0.675 | **27.67** |
| 单隐层神经网络（MLP） | **0.1429** | **27.10** | **0.734** | 30.71 |

在作者划分上，MLP 的波长 MAE 比岭回归低 2.74 nm。但 63 条测试记录与训练集或验证集共享论文 DOI。其余 15 条来自 12 篇未见论文，MLP 的误差反而高 3.03 nm。这个子集很小，且没有按分子骨架隔离，跨论文优势仍待验证。两次固定种子重跑用于检查复现性，不能估计不同种子的统计波动。

## 数据与模型

- [数据处理](tadf.py) 按 `TadfPL.csv` 的 `mol_id` 与三个划分表的 `_id` 对齐。651 条划分记录中，训练表 6 条和测试表 2 条缺少汇总表对应项，按作者汇总表保留 643 条。三列逐条核对分子、溶剂和能量。RDKit 规范化后各集合无相同分子交叉。
- 训练 485 条、验证 80 条、测试 78 条，共 593 个分子。作者标记已核验的记录有 361 条，覆盖全部验证和测试记录。训练集中 282 条未标记核验。数据来自文献抽取，本项目沿用作者标注。
- [训练入口](run.py) 使用 2048 位 Morgan 指纹（半径 2）与 11 维溶剂独热编码。两种模型使用相同输入。岭回归在验证集选 α，MLP 用训练集均值和标准差标准化能量，64 个 ReLU 单元、Adam、批量 32、随机种子 42。以验证 MAE 在 80 轮中选权重，本次选中第 79 轮，岭回归 α 为 10。
- 甲苯占 452/643。甲基环己烷只出现在验证集和测试集，各一条，评估时溶剂向量全零。交互预测要求训练中出现过的溶剂，接受名称或对应的原始溶剂 SMILES，例如 `toluene`、`THF`、`DCM`。数据仅支持溶液 PL，薄膜、器件电致发光（EL）、效率和寿命需要相应标签。

## GitHub 与论文取舍

2026-12-10 查询 GitHub、Crossref、OpenAlex 和 Europe PMC。检索词包括 `OLED machine learning`、`OLED simulation`、`TADF`、`photoluminescence prediction`、`molecular fingerprint regression` 及论文题名。OpenAlex 后续引文查询受限，Europe PMC 引文接口超时，覆盖范围限于以下已核实的来源。

| 候选 | 核对位置 | 取舍 |
| --- | --- | --- |
| Huang 与 Cole，实验 PL 预测 | [论文全文，图 2、表 1 和溶剂讨论](https://pmc.ncbi.nlm.nih.gov/articles/PMC13213825/) · [DOI](https://doi.org/10.1021/acs.jcim.6c00425) · [GitHub，MIT，64e0149](https://github.com/Dingyun-Huang/tadf-photoluminescence-ml-prediction/tree/64e0149317411e22280daa84b0b4bbd70f883d8c) | 已读取 `src/gnn/data/loaders.py`、`src/data_processing/tadf_dataset.py` 和 `tadf_pl/raw` 四张表。作者报告岭回归 0.129 eV、HGNN 0.119 eV。这里复用数据与分组，自行训练轻量模型，指纹规模、溶剂输入和网络不同。原始 HGNN 入口为 `src/gnn/run_experiment.py`，本机未运行。 |
| Kim 等，分子表示比较 | [论文摘要](https://doi.org/10.1002/bkcs.12516) · [TADF-DL，6258f87](https://github.com/junhkim1226/TADF-DL/tree/6258f8798c8ec1265a964cb5bf3071bb774bcb07) | 核对了 `src/FP_MLP/script/model.py` 的指纹输入和全连接层。训练入口为同目录 `train.py`。原数据描述给出 HOMO、LUMO、S1、T1，缺少溶液 PL 标签。仓库未标明许可证，仅参考思路。 |
| 吉林大学 Zou 课题组，MR585 | [数据说明，6d3ab4d](https://github.com/zouly-group/MR585_Dataset/tree/6d3ab4de34597abac26814a19633db55c9221d00) | README 列出 585 个 MR-TADF 分子的单三态能隙和半峰宽，入口为 `MR585.zip`。仅核到说明与文件目录，许可、单位、标签来源和论文对应关系待核实，未使用该数据。 |

已有论文已展示指纹回归和图神经网络可预测这批溶液 PL 数据。本实验检验简单 MLP 在同一批观测上的表现。若继续研究泛化，应在新评估中按论文与分子同时分组，避免用本次测试误差挑选超参数。
