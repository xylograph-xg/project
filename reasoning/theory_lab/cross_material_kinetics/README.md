# 多态删减与光学读出

[报告](../../../../process/reasoning/research/triplet-ptz-vibronics/cross-material-20261202/report.md)记录单位、制备、窗口与误差定义。[反向索引](../../../../process/reasoning/research/triplet-ptz-vibronics/cross-material-20261202/reverse-index.json)定位原表、原始频谱、留出和回执。源文件按其所在目录定位运行区，运行区的同名相对符号链接也可作为入口。

使用已有 fomula-spectra 环境，先运行 ptz_scan.py、oqao.py 和 kinluv.py，再运行 thresholds.py 和 figures.py。pentacene.py、ir_scan.py、holdout.py、missing_rates.py 和 shizu.py 分别复算独立检验。verify.py 交叉检查旧基准、原始印刷表、矩阵解与报告数值。

precision.py 使用已有 fomula-theory 环境的 mpmath 独立核验 S10 表中刚性矩阵的完整与降阶发光曲线。

cooling.py 在同一实绘仪器窗、周期脉冲和 S7 速率下检验每次 RISC 后的单指数冷却替代模型。
