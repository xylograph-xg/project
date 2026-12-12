# 参考算例与运行核验

[登记 Schema](../schemas/benchmark-1.0.json) 和[初始算例](../seed/benchmark-aizawa.json)分别定义数据结构与可实际查询的目标。基准按 analytical、official_test、literature、experiment 区分来源。解释比较结果时应考虑这些参考的误差和物理意义。

HzTFEX2 的目标是文献中 UMP2/cc-pVDZ 优化的 T1 几何上的 ADC(2)/cc-pVDZ 垂直单三态能隙。SI 表 1 列出 2.199 和 2.233 eV，差为 −34 meV。登记容差为 0.5 meV，依据是能隙列末位为 1 meV，用来检验该舍入值。两项能量本身也经过舍入。实验误差、理论系统误差及作者可复现误差均未知。当前没有绑定该几何的输入结构文件，算例保持 REGISTERED。

1. 用 benchmark 命令冻结版本、体系、性质、单位、输入哈希、参考值、容差、依据、软件和输出清单。同一编号后续提交必须完全一致。新条件使用新的算例编号与相应方法修订。
2. 对结构、原始引擎日志和结构化输出运行 asset。结果文件的 method_id、method_revision、system、structure_hash、software、property、unit、value、outputs 必须与计算对应。software、outputs 为数组。
3. 在上述结果字段外，加 engine_log_hash、output_hash、physical_check、physical_basis、reviewer，作为 result 命令的输入。实体文件须按哈希可读；结构、软件、单位和输出列表须对齐。运行者负责从引擎原文件解析数值，审核者核对日志、物理解释和适用范围；当前程序验证结构化结果的一致性。
4. runs 命令列出实际结果及绝对误差。通过要求在预登记容差内且有署名、有依据的 passed 物理检查。所有已登记算例的最新结果均匹配、卡片条件齐备后才标记 REPRODUCED。新增运行会使已有批准返回待复核。最后的 approved 决定必须附理由，限定于本方法版本及已登记用途。

测试使用隔离夹具验证完整的批准路径、容差冻结和失败后的发布阻断。五篇文献的结果均保留在作者报告层级。
