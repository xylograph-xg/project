# 多门光谱的一致性与校准

[21 时研究报告](../../../../process/reasoning/research/observable-consistency/evening-report.md) · [运行数据与候选索引](../../../../process/reasoning/research/observable-consistency/reverse-index.json)

从本目录运行以下入口。已有材料按开发数据复算。数值复核使用 Python 3.13、NumPy 2.5、SciPy 1.18。项目既有 fomula-spectra 环境含绘图和矢量谱读取依赖。程序按自身位置解析到相邻的项目和运行目录。

|输入或目的|入口及次序|
|---|---|
|EPR、TA 的全门误差和连续相容速率集合|各自运行 [gates.py](gates.py)、[subsets.py](subsets.py)、[gap_set.py](gap_set.py)|
|端点与增益的标定|[endpoints.py](endpoints.py) 与 [modes.py](modes.py) 可分别运行|
|合窗与两门相对增益|[union_gate.py](union_gate.py) 检查合窗线性叠加，[union_design.py](union_design.py) 核对门宽与空白处理|
|多波段 EPR 背景检验|[background.py](background.py)。[rank_bounds.py](rank_bounds.py) 使用 [modes.py](modes.py) 产出的门矩阵复核零背景情景|
|器件谱与响应|分别运行 [spectra.py](spectra.py)、[covariance.py](covariance.py)、[reference.py](reference.py) 和 [orientation.py](orientation.py)|
|真实配方样品|先运行下面两条冻结评分命令，再运行 [holdout_summary.py](holdout_summary.py)、[composition.py](composition.py)、 [transfer_margin.py](transfer_margin.py) 与 [mixture_addition.py](mixture_addition.py)|
|另一篇 BF₂ 实验|先用带 openpyxl、NumPy 的解释器运行 [extract_bf2.py](extract_bf2.py)，随后在数值环境运行 [bf2.py](bf2.py) 和 [bias_budget.py](bias_budget.py)。动力学页由 [bf2_time.py](bf2_time.py) 与 [shared_bands.py](shared_bands.py) 分别检验单独及共同带读出|
|回代与数据归一化|[verify.py](verify.py) 独立核对全部四门曲线、原始波段积分和背景示例|
|报告配图|有 BF₂ 结果及 Dorrit 留出评分后运行 [figure.py](figure.py)|

```sh
python dorrit.py pilot
python dorrit.py evaluate --pilot-sha 86edc4f7782877c3fcf5f6276fde61f074d94c6e3670e1a2b50427ecb4f44ec6
```

BF₂ 表只读，要求原文件的 SHA-256 一致。Dorrit 两步分别核对原数据及冻结的先导评分，已有冻结评分若不一致即停止写入。数据源与分母见[研究附录](../../../../process/reasoning/research/observable-consistency/calibration.md)。
