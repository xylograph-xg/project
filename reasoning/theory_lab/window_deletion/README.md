# OLED 指定发光窗口的删态判据

[研究回执](../../../../process/reasoning/research/triplet-ptz-vibronics/morning-20261203/findings.md) · [逐项索引](../../../../process/reasoning/research/triplet-ptz-vibronics/morning-20261203/reverse-index.json) · [冻结规则](../../../../process/reasoning/research/triplet-ptz-vibronics/morning-20261203/protocol.md)。

在此目录以已有的 fomula-spectra 虚拟环境运行。文件按照自身位置解析项目和运行目录，无须复制出版者原始文件。各脚本的输入说明见运行索引。

1. 运行 channel_audit.py 核对 S10 通道，holdout_predictions.py 只读理论表给出冻结预测。
2. hu_observations.py、hua_trace.py、zou_trace.py 分别读工作簿、矢量和重叠位图。background.py 复算常数本底与三门强度比。
3. window_bounds.py、reversible_example.py 复算单暗态占据时间界与详细平衡反例。preparation.py 计算初态灵敏度。
4. rate_intervals.py 用后向方程传播 OQAO 边缘速率范围，uniformized.py 经系统 C 编译器在临时目录调用泊松统一化复核。二者均先计算完整箱通量，再约束对数斜率。

程序面向一次光激发最多一个被选光子、时齐线性竞争速率（区间后向包络另外允许时变边）。删态是否适用于实物还依赖独立标定、背景、读出和制备。研究记录的程序复算不会下载新数据。

subdivide.py 使用本地持久化队列逐盒推断常数速率是否可在实绘区间附近；同一输入指纹可安全接续。ta_shape.py、main_figure.py、figure_consistency.py 分别检查作者 TA 拟合、正文蓝色发光墨迹和补图。window_sensitivity.py 回放子窗，late_channel.py 检验晚态的两种替代去路。selective_quench.py 与 quench_certificate.py 给出积分产率补测和误差预算。precision_check.py 用已有 fomula-theory 的 mpmath 复核刚性模型。catalog.py 登记双向运行关系，verify.py 验证锁、外部记录与数值回执。

[晨报](../../../../process/reasoning/research/triplet-ptz-vibronics/morning-20261203/report.md)附两批薄膜的留出结果、适用域和仪器需求。从项目根运行 `~/venv/fomula-spectra/bin/python theory_lab/window_deletion/replay.py` 复算全套结果；程序在内存中重算两份已冻结 JSON，与原件对照。first_hit.py 使用首次进入高态的累积光子预算检验硬删，two_mode_bounds.py 和 tolerance.py 复算甲苯参数范围，ta_compatibility.py 核验跨周期的 PL/TA 约束。

rounding_check.py 读取甲苯连续域的分盒轨迹，用 mpmath.iv 独立复核所有叶盒及相容点；输入、源码及库版本指纹一致时复用回执，命令行加 `--fresh` 会重新执行区间运算。逐项源码指纹随本次运行一起登记。
