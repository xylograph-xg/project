# 整点探索与命题验收

批次 research-policy.json 的 scienceMode=freeze 表示继续收集实际交付并停止扩号、补位和旧任务续投。reviewed 表示逐题立项。历史无该字段的批次沿既有策略。审核期间在途任务按原约定自然交付。恢复只切换为 reviewed，并在独立裁决完成后领取。留空席位可正常出现。

## 独立裁决

工作者提供原题、反例或证明、可重放的验算。主控复核命题、量词和物理适用域。旧 acceptance 回执绑定执行身份、文件、数值脚本。主控在批次 science-reviews/任务-编号/ 新建 review.json、certificate.json。主控将物理假设与实际证书逐式对照，缩小命题直至证书覆盖全文。历史工作稿和 Gemini 回复仅可用于提出假设。独立从定义重推可令 imports 为空；引用的前序已准命题使用任务 ID 与 review.json 的 SHA-256，基础引理用编号与 Markdown 的 SHA-256。删除或更改被引用证书会使下游在重新校验时失效。当前实例见活动批次 science-reviews/任务-103/。

证书由 [science_gate.py](../scripts/science_gate.py) 重算。rational-witness 在同一组有理参数上验证所有等式、不等式、物理约束和两机制有差异的条件。orthant-polynomial 对非负正交域上的多项式验恒等或系数非负，正分母的符号及从物理域到证书变量的映射由主控审查并记录。超出这两个核的定理留待专门证明。网格或随机采样只支持所采样范围。reviewer 和物理字段记录本地主控判断，属于工作流程归属，无加密签名。物理实现未知的命题只允许 approve-model-claim，实测推广须另有实验依据。若批准范围明确到实有标定和有限个摄动方案，可用 approve-scoped-protocol；protocolSha256 绑定同目录 protocol.json。其 calibrations 逐项给 observable、units、source、sha256、calibratedRange、requiredRange。scenarios 逐项给 perturbation 和固定标签 design，并声明 maxFalsePositive、minPower。每个情景均要满足实有标定区间和计数功效。主控核对单位、标定原件、作用算子和情景覆盖；有限摄动样本不能给整个连续材料域授权。

每份裁决逐项记录材料的无量纲辐射率、迁移或光谱先验及其来源；独立自由参数与离散网格数分开；说明参数在物理约束流形上变化时的灵敏度、方向与测量误差；说明干预的串扰和可标定性。比较模型优先用留出预测，增加隐态须带来新的可复核约束。比较计数时给出原始率、背景、效率、制备数与有效标签、假阳性和统计功效；两个简单假设可直接检验似然比或计数尾概率，连续参数估计再评估 Fisher 信息。[计数预算复算器](../scripts/counting_budget.py)可重放固定标签二项设计（给定单侧判决的尺寸与功效），或给独立 Poisson 门、两简单假设等先验时的最小平均误判率下界。Poisson 输入为包含背景的每次制备已探测均值；误判下界超过可容许值时可排除当前预算，低于阈值时还需要验证可达检验。逐材料确定预算。数据不足记录未知。数学反例、标定范围内的可辨识性、器件观测独立维护。

## 新题

在 task-status.json 保留 depends_on 作为历史任务 ID，另列 lemma_refs、novelty_delta、question。reviewed 模式以独立裁决摘要建立上下文，inputs 置为空对象，证据指纹随 imports、父裁决和立项指纹检验。父项应早于子项，防止循环。主控搜索五篇基础引理以及历史结果；单纯增加层数或改换坐标存为已有结果的应用。若可新增材料约束、排除一种机制或提出可检验的新边界，写 science-admissions/任务-编号.json。decision=advance、nearestResult 为最接近先例、physicalDifference 为物理增量；fingerprint 由脚本 fingerprint([id, question, novelty_delta, {引理编号:文件哈希}, {父编号:reviewed 的返回值}]) 计算。依赖、问题或增量变化须重新立项。实际受准入条件限制；删除裁决后不能新派发依赖它的任务。每小时照常给 Gemini 做拓展，未决建议留在待选池。

## 五项基础引理

[空间逆问题 A1](Lemma-A1.md) · [动力学读出 B1](Lemma-B1.md) · [首达分解 C1](Lemma-C1.md) · [受控序列 D1](Lemma-D1.md) · [电荷与极化 E1](Lemma-E1.md)。各文含假设、证明与不可外推的条件。历史编号的主题归属用于检索，不能给原报告整篇授予证明。

整点先运行 [hourly_brief.py](../scripts/hourly_brief.py) 并传入上海 YYYYMMDD-HH。只打开本期到件、缺项、新裁决、未答提问、在途回复关联的材料。独立裁决发生变化或需要重建索引时，再按登记解释器运行 [science_inventory.py](../scripts/science_inventory.py)，传入当前批次与项目科研目录两项参数。它重建编号证据索引与获准命题目录；审核发现撤销时同步修订用户清单，保留之前版本的来源。
