# 从项目实例提炼方法

| 固定版本及证据 | 实际发生的事 | 可迁移的操作 | 失效条件 |
|---|---|---|---|
| [SciExplorer 的 DrivenOsci 运行档案](https://github.com/MaxNaeg/SciExplorerResults/tree/508a9bd4d9f815b52a70f5c5ce1a46de4bdacbe9/mechanics_ablations/results/DrivenOsci) | 有一次从单轨迹得出自激机制，对真实受迫振子的位置变化率得分近 1，加速度 R² 只有 0.689。单轨迹组也有接近满分的运行。 | 查总分里哪个分量对竞争机制敏感；改变同一系统的可控初态或外部驱动，优先测两种解释预言不同的分量。 | 干预同时改变待估参数，或预测间距落在系统误差内，实验就失去判别力。局部动力学的得分也不能代替长时间预测。 |
| [AI-Newton 的人工引导演练](https://github.com/Science-Discovery/AI-Newton/blob/c143e865be42e067faf64cd8117cbeffd0fccfb6/aiphy/test_human_operating-benchmark.ipynb) | 守恒式 R_07 留下父命题 R_05、21 个列为有效的实验及 25 个列为无效的实验。实验几何先验由研究者显式登记。 | 维护“命题 × 条件”的证据，每次推广注明放宽了哪个假设，并保留旧条件下的判定。一次失败需追到具体方程或可比观测。 | 工具的无效标签可能来自对象映射或测量缺失，只有满足命题前提的例子才构成反例。 |
| [ShinkaEvolve 的装箱评价器](https://github.com/SakanaAI/ShinkaEvolve/blob/91b6e8c7ee4a773c84710a197abf873056396e45/examples/circle_packing/evaluate.py) | 本机重放时，合法初始解通过，虚报半径和以及重叠布局均被拒绝。 | 在候选搜索前固定可行性检查、独立重算和负对照。保留用过的评价次数与失败原因，再比较搜索带来的增益。 | 若评价器只检验内部一致性，候选仍可通过错误的观测模型；需要外部基准或新条件。 |

学习另一个仓库时，固定论文和提交，区分作者声称、静态阅读、重放作者回执、本机重新运行。按同一任务的全部符合条件的运行比较成功与失败，写清纳入规则与缺失项。从中挑一个足以改变本项目决定的办法，先用便宜的正反例检验，再考虑引入框架。已有固定版本材料见[完整学习记录](../../../../../process/reasoning/research/theory-trial-01/T000_reuse_audit.md)。
