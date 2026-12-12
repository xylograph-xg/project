# OLED 公式图谱

[构建](build.py) · [查询](study.py) · [公式分组](families.py) · [推理图](inference_graph.py) · [证据过滤](trust.py)

辅助模块在 [atlas/](atlas/)，离线页面源码在 [web/](web/)。根目录的配置、理论模块链接和 [atlas.js](atlas.js) 仍供旧研究回执定位。

[激子平均能量持续探索与审批](../host/README.md) · [探索运行索引](../../process/host/reverse-index.json)。使用 `python3 study.py research` 查询独立的项目研究层。

公式收录、归并、学习路线和浏览由本项目维护。[理论推导与复算](../reasoning/README.md)由同级 reasoning 项目维护。

[相邻停留时间与三相位测量](../../process/reasoning/research/two-boundary-partitions/PAPER.md)给出一个整圈计时完全通过、但配对时长可排除可逆性的六态例，并用三个相位标签恢复胶体驱动方向。

[完整往返能排除哪些可逆输运模型](../../process/reasoning/research/two-boundary-paper/COMMUTE_PAPER.md)给出集合端点平稳入态的方差锐界、双时间权重的混合阈值与多圈主根，并以粒子轨迹检验随访和方向读数。[复算入口](../reasoning/transport_inference/README.md) · [证据索引](../../process/reasoning/research/two-boundary-paper/reverse-index.json)

[12 月 1 日午夜研究总结](../../process/reasoning/research/flux-calibration/report.md)整理此前 38 份报告，并用实测谱形、公开仪器校正曲线和薄膜光子计数检验跨材料通量、同光路排序、延迟发光份额与器件角分布；另比较 233 条铱谱与独立荧光染料的翼部预测及线型换轴。[线型与换轴](../../process/reasoning/research/flux-calibration/lineshape-report.md) · [历次研究目录](../../process/reasoning/research/flux-calibration/report-index.md) · [复算与数据索引](../../process/reasoning/research/flux-calibration/reverse-index.json)

[多态激发态转移综合报告 · 2026 年 12 月 2 日零点](../../process/reasoning/research/triplet-ptz-vibronics/midnight-20261202/report.md)给出共同交换尺度下的产率转折界、首次 RISC 的振动终态分布及消去高激发态的误差。[数学复算入口](../reasoning/theory_lab/transfer_bounds/README.md)

[多态激发态转移研究晨报 · 2026 年 12 月 1 日](../../process/reasoning/research/triplet-ptz-vibronics/morning-report.md)汇总 DiKTa 正反速率约束、多态振动谱的共同实现，以及三重态内部弛豫对有效 RISC 的影响。

[双向振电速率的热一致性](../../process/reasoning/research/triplet-vibronic-balance/report.md)从子能级表重算 Condon 密度，用两向绝对密度约束自由能，并用蒽的 66 模 Hessian 检查振动谱。另见[双向界的推导](../../process/reasoning/research/triplet-vibronic-balance/paired-density.md)。

[三态相干桥与经典驻留时间](../../process/reasoning/research/triplet-coherent-bridge/report.md)给出失谐判据、隐藏微态的适用限制和经典反例。[PTZ‑DBTO₂ 的三模转移](../../process/reasoning/research/triplet-ptz-vibronics/report.md)对照公开参数、早时布居和两种初始热制备。

[三重态交换的首次返回与速率闭环](../../process/reasoning/research/triplet-exchange-response/report.md)给出增强双向交换的条件定理、四种溶剂的首次 RISC 变化和四种材料的速率闭环核对。[研究状态](../../process/reasoning/research/triplet-exchange-response/questions.md) · [复算程序](../reasoning/theory_lab/triplet_exchange_response.py)

[氧猝灭能否分开早、晚三重态的交换速率](../../process/reasoning/research/triplet-quenching/report.md)从 OQAO(mes)₂ 的补表和八组瞬态吸收曲线检验受光学数据约束的速率组合、晚态发光产额及关闭通道后的预测，并比较相对截面和单线态氧读出两种补测。运行 `python3 study.py route triplet-quenching-scale` 查看七条关系。[复算源码](../reasoning/theory_lab/triplet_quenching.py) · [数据与回执](../../process/reasoning/research/triplet-quenching/reverse-index.json)

[12 月 1 日晚九点研究报告 · 从光谱变化到微观信息](../../process/reasoning/research/observable-consistency/evening-report.md)给出共同速率的跨门检验、BF₂ 薄膜的背景校准目标及已知配方样品的固定波段留出结果。[复算入口](../reasoning/theory_lab/observable_consistency/README.md) · [运行索引](../../process/reasoning/research/observable-consistency/reverse-index.json)

[12 月 1 日午间研究报告](../../process/reasoning/research/projective-gate-kinetics/noon/report.md)记录 4CzIPN 四门反证随基线、相关噪声和场带改变的翻转条件，以及 D2/D3 三个待校准的波段。[本轮回执](../../process/reasoning/research/projective-gate-kinetics/noon/reverse-index.json) · [复算程序](../reasoning/theory_lab/gate_sensitivity/)

[12 月 1 日早八点研究报告](../../process/reasoning/research/projective-gate-kinetics/morning-report.md)汇总室温器件谱、77 K 门控光谱和两种材料原始瞬态 EPR 的信息边界，以及最有区分力的新增测量。

[三个时间门与两个固定发光谱](../../process/reasoning/research/time-gate-spectral-cone/report.md)给出两种材料的读图误差门槛和复测光子预算。[四门带比的速率差反演](../../process/reasoning/research/projective-gate-kinetics/report.md)在两种材料的原始 TrESR 矩阵与已登记的瞬态吸收谱上检验。两个分支保留候选推导及反例。[三门索引](../../process/reasoning/research/time-gate-spectral-cone/reverse-index.json) · [四门索引](../../process/reasoning/research/projective-gate-kinetics/reverse-index.json)

[OLED 光谱能限定多少额外发光](../../process/reasoning/research/spectral-channel-bounds/report.md)比较了室温薄膜与器件以及 77 K 的两个时间门。图谱入口为 `python3 study.py route spectral-channel-identification`。有界光学响应、计数盲测和波段设计见[候选与运行索引](../../process/reasoning/research/spectral-channel-bounds/reverse-index.json)。[反演程序](../reasoning/theory_lab/spectral_channel_bounds.py) · [误差与观测设计](../reasoning/theory_lab/spectral_channel_design.py)

[铱材料的带宽排名与深蓝器件肩峰预测](../../process/reasoning/research/spectral-width-ranking/report.md)给出 1,028 个材料的排序敏感性、窗外通量约束下的名次范围，以及两个发射体的薄膜 PL 对器件 EL 红肩的预测。运行 `python3 study.py route emission-quantile-width` 可查看对数分位宽与缺失两翼的两条关系。[复算程序](../reasoning/theory_lab/spectral_width_ranking.py) · [数据与运行索引](../../process/reasoning/research/spectral-width-ranking/reverse-index.json)

[两个三重态的交换与回流何时可辨](../../process/reasoning/research/triplet-identifiability/report.md)从发光和瞬态吸收推导三种制备的速率反演，给出只需一种选择性三重态制备的交换检验，并用 OQAO(mes)₂ 四种溶剂的发表参数预测可测信号。运行 `python3 study.py route triplet-rate-identifiability` 查看六条关系。[可复算模型](../reasoning/theory_lab/triplet_identifiability.py) · [原始补表、程序和回执](../../process/reasoning/research/triplet-identifiability/reverse-index.json)

[OLED 发射谱换轴、线型与肩峰](../../process/reasoning/research/emission-lineshapes/report.md)对照深蓝器件实测 EL 的高斯、洛伦兹和不对称对数正态拟合，附 1,440 条铱配合物材料谱的数据入口和后续研究取舍。运行 `python3 study.py route emission-lineshapes` 查看五条关系与原式。[复算程序](../reasoning/theory_lab/emission_lineshapes.py) · [数据与结果索引](../../process/reasoning/research/emission-lineshapes/reverse-index.json)

[TMCz-BO 瞬态吸收的四波段检验](../../process/reasoning/research/triplet-ta-spectra/report.md)给出甲苯 250 K 的复测波段与误差阈值，记录二氯甲烷两种温度配对的交叉核对。运行 `python3 study.py route ta-spectral-discrimination` 查看三条推导及其原式。[原图读数程序](../reasoning/theory_lab/triplet_ta_extract.py) · [模型复算](../reasoning/theory_lab/triplet_ta_models.py) · [数据和图](../../process/reasoning/research/triplet-ta-spectra/reverse-index.json)

[TMCz-BO 冷却趋势的误差阈值与三重态交换判别](../../process/reasoning/research/triplet-risc-discrimination/report.md)比较五种溶剂，并检验敏化剂注入延迟与分子内等待过程的混淆。可用 `python3 study.py route risc-temperature-robustness` 和 `python3 study.py route triplet-preparation-test` 查询四条新增关系。[复算程序](../reasoning/theory_lab/triplet_discrimination.py) · [结果与图](../../process/reasoning/research/triplet-risc-discrimination/reverse-index.json)

[OLED 多三重态转移速率研究记录](../../process/reasoning/research/triplet-transfer-rates/report.md)核对了自旋–振动耦合、合并三重态后的返回速率和温度斜率。运行 `python3 study.py route spin-vibronic-channels`、`python3 study.py route triplet-effective-risc` 或 `python3 study.py route risc-pl-bounds` 查看原式和适用条件。运行 `python3 ../reasoning/theory_lab/triplet_rates.py` 重算 TMCz-BO 在五种溶剂、六个温度下与荧光数据相容的速率区间。[补充材料与结果索引](../../process/reasoning/research/triplet-transfer-rates/reverse-index.json)

[12 月 12 日午间吸收回执](../../process/fomula/research/review-20261212-124050/report.md)核对磷光寿命与总非辐射损失的可辨识范围。

[12 月 11 日晚间吸收回执](../../process/fomula/research/review-20261211-204035/report.md)新增 275 条出处，核对余辉指数符号与迁移率漏收。

[12 月 11 日午间吸收回执](../../process/fomula/research/review-20261211-124215/report.md)核对场效应迁移率的斜率平方与等量吸附热的量纲。

[12 月 11 日早间吸收回执](../../process/fomula/research/review-20261211-044509/report.md)新增 265 条出处，核对注入效率与内量子效率的分母。

[12 月 10 日晚间复核回执](../../process/fomula/research/review-20261210-184934/report.md)核对多目标优化两式与第 751 批回收情况。

[12 月 10 日早间复核回执](../../process/fomula/research/review-20261210-064907/report.md)核对颜色偏好评分及对象功耗四式。

[12 月 9 日晚间复核回执](../../process/fomula/research/review-20261209-224703/report.md)核对自旋轨道混合前后的辐射速率两式。

[12 月 9 日下午吸收回执](../../process/fomula/research/review-20261209-144529/report.md)收录 121 条出处记录，核对磷光产率的三重态形成与辐射分支。

[12 月 9 日早间吸收回执](../../process/fomula/research/review-20261209-064352/report.md)收录 709 条出处记录，核对 TADF 单重态与三重态猝灭和扩散公式。

[12 月 8 日晚间吸收回执](../../process/fomula/research/review-20261208-224519/report.md)收录 280 条出处记录，核对蓝光器件半寿命外推及激发态衰减原式。

[12 月 8 日下午吸收回执](../../process/fomula/research/review-20261208-143842/report.md)收录 422 条出处记录，核对半寿命缩放与拉伸指数衰减。

[12 月 8 日早间吸收回执](../../process/fomula/research/review-20261208-064307/report.md)收录 346 条出处记录，核查亮度加速寿命式并记录同页缺收。

[12 月 7 日晚间吸收回执](../../process/fomula/research/review-20261207-224233/report.md)收录 290 条出处记录，核查双指数原式括号与速率分母。

[12 月 7 日下午吸收回执](../../process/fomula/research/review-20261207-144128/report.md)收录 440 条出处记录，核对供体寿命与能量转移效率。

[12 月 7 日凌晨吸收回执](../../process/fomula/research/review-20261207-010336/report.md)收录 255 条出处记录，核查辐射速率反演及多指数贡献分母的原文下标。

[12 月 6 日下午吸收回执](../../process/fomula/research/review-20261206-170001/report.md)收录 389 条出处记录，核对偏振度与强度比的换算。

[12 月 6 日上午吸收回执](../../process/fomula/research/review-20261206-085457/report.md)收录 570 条出处记录，核对氧猝灭的强度和寿命读数。

[12 月 6 日凌晨吸收回执](../../process/fomula/research/review-20261206-005450/report.md)收录 234 条出处记录，核对双态产率及系间窜越速率原式的分母问题。

[12 月 5 日下午吸收回执](../../process/fomula/research/review-20261205-165917/report.md)收录 504 条出处记录，核对环形传感器的面积、耦合比例与寿命关系。

[12 月 5 日上午吸收回执](../../process/fomula/research/review-20261205-085356/report.md)收录 314 条出处记录，核对面积加权寿命及热激活公式的能隙定义。

[12 月 5 日凌晨吸收回执](../../process/fomula/research/review-20261205-005220/report.md)收录 475 条出处记录，核对延迟荧光循环及逆系间窜越的指数符号。

[12 月 4 日下午吸收回执](../../process/fomula/research/review-20261204-165045/report.md)收录 510 条出处记录，核对外量子效率分解中 γ 的不同含义。

[12 月 4 日上午吸收回执](../../process/fomula/research/review-20261204-085040/report.md)收录 104 条出处记录，核对外量子效率分解中 γ 的不同含义。

[12 月 4 日凌晨复核回执](../../process/fomula/research/review-20261204-005440/report.md)核对累计渗透量级数及其记号。

[12 月 3 日下午复核回执](../../process/fomula/research/review-20261203-165100/report.md)核对压痕蠕变指数的对数导数方向与硬度符号。

[12 月 3 日上午复核回执](../../process/fomula/research/review-20261203-085237/report.md)核对薄膜残余应力的曲率公式与小挠度近似。

[12 月 3 日凌晨复核回执](../../process/fomula/research/review-20261203-005101/report.md)核对七条压痕公式，记录原文复刚度相位因子疑漏虚数单位的问题。

[12 月 2 日下午复核回执](../../process/fomula/research/review-20261202-165558/report.md)核对压痕接触深度及面积函数，累计复核见同目录 review.json。

[12 月 2 日上午复核回执](../../process/fomula/research/intake-a41fde2a/report.md)核对复合材料剪切模量关系及两个参数，并补记同页的 ψ 定义。

[12 月 2 日凌晨复核回执](../../process/fomula/research/intake-f4568f60/report.md)核完同页五条溶胶凝胶反应式，本轮无新增出处记录。

[12 月 1 日下午吸收回执](../../process/fomula/research/intake-186c3928/report.md)收录 188 条文献记录，核对分子取向与表面电势斜率的同一物理关系。

[12 月 1 日上午公式回执](../../process/fomula/research/intake-33fe9466/report.md)收录 490 条增量，核对三刺激值归一化及剪切模量换算的符号问题。

[12 月 1 日凌晨公式回执](../../process/fomula/research/intake-27fbb3a5/report.md)收录 269 条增量，核对了朗伯光源的收光比例和一处同名文献 DOI 误配。

[11 月 30 日下午公式回执](../../process/fomula/research/intake-e535684f/report.md)收录 191 条增量，并把已对照原页的荧光寿命与产率式接入“寿命与速率反演”。

[电致与光致发光产率比](../../process/fomula/research/intake-6346388a/derivation.md)从 TADF 原文式（37）至（39）读出三重态返回概率。运行 `python3 study.py route tadf-el-pl-return` 查询三条原式和算例。[本轮 855 条 Web GPT 来源及知识点归属](../../process/fomula/research/intake-6346388a/intake.json)

[链间电荷转移形成比例与发光产率](../../process/fomula/research/ct-branch-yields/derivation.md)从新增式（6.1）、（6.2）推出单次发光测量的形成比例区间，以及两次测量能分别确定两通道产率的条件。用 `python3 study.py route ct-branch-yields` 查询原式与算例。[本轮 25 条增量及 Web GPT 回执](../../process/fomula/research/ct-branch-yields/intake.json)

[供体时间门与速率跨度](../../process/reasoning/research/donor-five-gates/derivation.md)从式（17）、（19）推导读图误差下的速率跨度界。图谱入口为 `python3 study.py route donor-gate-span`；运行 `python3 donor_window/five_gates.py` 重算八种薄膜、取等例和失败反例。

[共掺 CBP 薄膜的供体衰减与受体敏化小试](../../process/reasoning/research/donor-window/report.html)核对了图 31、有限时间窗内的参数相容区域和一次受体上升沿测量的光子预算。从项目根运行 `python3 donor_window/replay.py` 可重建数值与图。[源码入口](../reasoning/donor_window/replay.py) · [运行索引](../../process/reasoning/research/donor-window/reverse-index.json)

[OLED 理论选题与可行性研究](../../process/reasoning/research/2026-11-28/report.html)比较低偏压猝灭、TADF 速率反演与顶发射角谱三个课题，附论文先例、GitHub 版本和实测基线。运行 `python3 ../reasoning/quenching_pilot.py`（NumPy 2.x）可重算六组泵浦剖面的奇异值及对应的发光预测。

打开[本地图谱](../../process/fomula/index.html)。首页打开可离线交互的三维图谱。点领域、知识点逐层展开，或搜索主题、公式、文献与 DOI 直接定位公式组。选择公式组可查看归属与已整理的推导，继续打开文献出处。选择学习路线时，箭头依次连接输入公式、推导步骤和目标公式。

拖动旋转，滚轮以指针为中心缩放，Shift 拖动平移。触屏可双指缩放及平移。“复位视角”恢复当前层级，“展开全库”显示当前快照的全部公式组，待定位记录另列。总览按研究领域显示，右侧列出每个领域的知识点数与公式组数，待定位公式有独立入口。悬停可突出相邻节点与关系，放大后显示更多标签，按 `/` 可直接搜索。

“公式组”展示全部上游公式及三个整理示例。搜索主题、文献、符号或 LaTeX，可筛选多版本或跨文献的组。点组名查看归并依据、每个原式和对应出处，也可将指定版本加入探索材料。下方的三个模型保留条件推导与滑块试算。

在“文献索引”按论文、DOI、主题、LaTeX 或变量查询已发布的条目。“查看跨文献关联”按完全相同的变量名查找其他文献，优先列出共有符号较多的六条。该关系用于发现线索，符号的定义、单位及适用对象需要独立核对。上游记录的转录与视觉复核状态随公式展示。

把多条公式加入“探索材料”，填写问题并复制整组上下文。材料包含来源页、文献指纹、变量、已知条件与推导归属。研究选区和问题在本次页面会话内有效，刷新前可复制保留。

运行 `python3 study.py new-count` 可查看相对最近图谱快照新增的去重式形数。[任务面板配置](../paper/infrastructure/config/task_panel_projects.json)在总览刷新时读取这个数值。

[激子能量分布与非平衡统计研究](../../process/reasoning/research/exciton-energy-statistics/report.md)给出有限寿命的热化误差界、选择性损失的最大均值红移、NPB 两温峰序及能量分箱的反例。用 `python3 study.py route exciton-energy-statistics` 回查六条库内原式。[研究问题池](../../process/reasoning/research/exciton-energy-statistics/questions.md) · [模型复算](../reasoning/theory_lab/exciton_energy_statistics.py) · [NPB 原图读数](../reasoning/theory_lab/npb_peak_order.py) · [运行索引](../../process/reasoning/research/exciton-energy-statistics/reverse-index.json)

[无序激子布居的能量响应与 NPB 延迟谱](../../process/reasoning/research/exciton-return-disorder/iterations.md)接续第 0 轮，保留每轮推导、反例、先例及实测图符。包括局域能量扰动的稳态布居界、相遇删除的谱移代价，以及 13 nm 裸膜与盖层薄膜在有限时间窗中的温序预测。[解析复算](../reasoning/theory_lab/exciton_return.py) · [原图读数](../reasoning/theory_lab/npb_optical_data.py) · [数据、取样及复算入口](../../process/reasoning/research/exciton-return-disorder/reverse-index.json)

NPB 在 85 K、1–2 ms 的两通道衰减允许恒产额加串入与零串入变产额产生相同读数。第 33–70 轮给出逐门反例、首门红侧光子数和验证每反应碰撞产额的三门判据。[统一研究结果](../../process/reasoning/research/exciton-return-disorder/结果总览.md)

第 71–92 轮综合前序报告，给出固定可逆跃迁下激子均能低于热值的尖锐界、已知能量直方图时的二次规划，以及三时间门检验能量分箱闭合的方法。空间计算分别改变 DOS 深尾、形貌和跳距。[最终总结报告](../../process/reasoning/research/exciton-loss-clock/report.html) · [可编辑原稿](../../process/reasoning/research/exciton-loss-clock/report.md) · [输入、程序与复算数据](../../process/reasoning/research/exciton-loss-clock/reverse-index.json)

[激子均能的材料检出检验](../../process/reasoning/research/exciton-loss-clock/material-checkpoint.md)记录 270 K 留出、DMAC–TRZ 两泵的损失事件误差预算，以及 PM6:Y6 双泵三门差吸收所需的门增益标定。[逐项验收](../../process/reasoning/research/exciton-loss-clock/material-verification.json)

[统一距离缩放下的供体面积界](../../process/reasoning/research/donor-distance-scale/derivation.md)给出两点参与权重下界及三点曲率判据。用 `python3 study.py route donor-distance-scale` 核对成立条件、五个原式端点及[核验记录](../../process/reasoning/research/donor-distance-scale/reverse-index.json)。

理论发掘的方法、科研技能和复算入口见 [reasoning 项目说明](../reasoning/README.md)。

## 学习地图与开发查询

本次吸收的新增公式形成三条学习路线。在“沿公式推导”中选“**TADF 循环与速率边界**”可核对延迟与瞬时面积限定的分支概率乘积；“**陷阱占据与频率反演**”给出捕获与释放速率的分离条件；“**供体衰减与转移效率**”说明哪一类寿命缩短受到初始发光振幅加权。命令行分别查询 `study.py route tadf-cycle-product`、`study.py route trap-rate-identification`、`study.py route donor-area-transfer`（用 Python 3 运行）。[本批逐条来源与归属](../../process/fomula/research/formula-intake-1846aaed/delta.json) · [数值与页面核查](../../process/fomula/research/formula-intake-1846aaed/checks.json)

学习地图按物质与激发态、电荷与器件、电磁场与出光、光学计量与性能、材料实验与数学方法组织知识点。点击“建议先学”或“接下来可学”沿知识点双向浏览。点击某个知识点可检索其全部公式。在公式组内还可按数学结构查找其他领域的原式。

学习路线给出一个研究问题、一组输入公式、连接操作、假设、输出关系式、合成数值例和下一步检验。连接是本项目对文献材料的整理。每个端点都能跳到对应的上游转录、原文页与裁图。“将推导和出处加入探索材料”保留使用者已有的选项和问题，同时加入该路线的准确原式。数值例用于教学自检。

### 本地 JSON 接口

在项目目录运行以下查询。命令读取当前发布的快照并验证 SHA-256。输出中的原文、裁图相对路径沿用页面所在的结果目录。可加 `--snapshot ../../process/fomula/snapshots/<指纹>.json.gz` 重放带学习地图的指定版本。

```sh
python3 study.py list
python3 study.py topic kinetics
python3 study.py route rate-identification
python3 study.py family eqe-four
python3 study.py method integration
python3 study.py pending
```

路线返回有序的关系、端点绑定、原始记录、论文元数据及带单位的输入与预期值。一个关系可能需要多个输入，字段 `inputs` 保留它们。公式组查询同时返回其知识点、数学结构和双向可达的关系。字段 `notation_leads` 从全库定义和使用位置生成同记号候选；用 `python3 study.py symbol J` 直接查询两侧记录。它供发现可能的依赖，每条线索可回溯两条转录。科学状态沿用上游。机器查询默认隔离页冲突、未核的视觉复核项和 needs_review；普通 unverified 可用于检索。显式加入 `--include-unverified` 可查看待核记录。符号推导仅从绑定原式和原页证据的物理签名取前提，页冲突阻断签名。

### 扩充体系

- [知识点](topics.json)维护领域、学习目标与先修关系。[定位清单](topic-members.json)以公式组 ID 指向知识点。新增组先进入“待定位”，开发者可通过 `pending` 列出全部，或用 `pending <公式组ID>` 取一组。知识点查询的 `unavailable_routes` 标明相关路线中暂不可导入的部分。
- [学习路线](learning-routes.json)按关系指定输入、目标、条件、结果与算例。来源绑定论文、PDF 页、PDF 指纹和 LaTeX 指纹。端点缺失或命中多条时保留缺口，暂停该路线的一键导入。
- [数学结构](methods.json)按原式的排版词元生成检索索引；每次命中保留具体原式。当前识别显式算符，其他等价记法可能尚未命中。
- [关系构建](atlas/knowledge.py)检查先修环、悬空配置和重复定位。[快照查询](study.py)为后续开发提供与网页相同的数据。归并和学习图谱的回归命令见下文。

## 公式归并

[归并算法](families.py)按数学词元处理排版差异，对可辨认的索引采用一一对应的重命名，保留重复位置、系数、正负号和运算顺序。同一文献可据此自动归组。跨文献自动匹配另核对主题及变量表。带义的下标、数值、复杂求和作用域和向量标记默认保留。

[有依据的映射](family-rules.json)记录分量特例、变量换名和条件等价变形，绑定论文 ID、PDF 指纹和原式指纹。例如层号、偏振方向可作为同一关系的不同实例；取逆、归一化等变形的前提写在组说明中。原式改变后旧规则不会仅凭页码或行号套用。每条记录恰属一组，单条组表示尚无已识别的对应版本。组数随新证据和映射更新，组内各式的取值、适用对象和复核状态分别保留。

## 数据与更新

本机的 [Git 外置对象与缓存登记](../../process/fomula/source-storage-20261128.json) 记录共享历史对象和字节码的位置。迁移本机工作区时要保留登记中的 Git 对象目录，或先用 `git repack -a` 将历史对象复制回仓库，并检查 `git fsck --full`。

双击[更新图谱.command](更新图谱.command)使用当前结果重建并打开页面。命令行使用 Python 3.9+ 标准库，在项目目录运行：

```sh
python3 build.py
```

输入是 [oled-formulas 的 v3 单篇导出](../tools/oled-formulas/oled_formulas/README.md) 和同批文献库的 SQLite 元数据，默认从[上游公式控制配置](../paper/infrastructure/data/formula-only-control.json)解析当前语料目录并只读访问。迁移相同结构的文献库时使用 `--corpus` 指向含 `formulas.sqlite3` 的目录。上游记录中的原件和裁图需位于其登记位置。图谱从[已有示例清单](../../process/paper/reports/evidence/20261125-oled-corpus/examples/formulas.json)取得三条转录，从 [models.json](models.json) 取得模型解释、适用域和数学推论。三个分支各有独立证据。新增分支需同步模型的试算实现。

构建期间按文件读取上游的已发布版本，每篇导出均记录独立指纹。快照覆盖本次实际读取的材料。无公式的导出仍在“全部单篇导出”中可查。一个模型示例与同篇候选属于不同来源层，面板分别计数。文献的解释及本项目推论可随证据修订，上游核验结论沿用其发布状态。

[结果索引](../../process/fomula/reverse-index.json)登记页面、按内容指纹保存的数据快照和产生方。课题条目中的 `missing` 列出构建时缺失的登记项；带快照与页面指纹的路线回执用 `page_verification_current` 标记是否对应本次发布。排版依赖本机已有的 [KaTeX](vendor/katex/KATEX-LICENSE)。首次打开和后续浏览均可离线进行。

[路径配置](atlas_common.py)默认沿用相邻目录。迁移时可用 `PROCESS_ROOT`、`FOMULA_OUT`、`FOMULA_CONTROL`、`FOMULA_EXAMPLES` 指定运行根目录、图谱输出、语料控制文件和示例目录。用 `REASONING_ROOT`、`HOST_ROOT` 指定推导与研究查询源码目录，`REASONING_PYTHON` 指定装有 SymPy 和 Pint 的解释器。相对路径以图谱项目目录为基准。旧研究模块的导入仍使用相邻目录的相对链接，包括 [research_paths.py](research_paths.py)。这些链接与 `study.py` 的常规快照查询相互独立。

构建会重新核对每份导出指纹。上次快照校验通过、转换逻辑和导出均未变化且来源链接仍有效时，可复用对应记录。每次都刷新 DOI、原页核对、分组与推论。构建前后核对输入源码和配置的文件标识、长度、纳秒级修改与状态变更时间，以及 Git 版本。单条推论回执或引理卡失效会记入 `unavailable`。外部检查器异常写入标准错误。数学绑定每条限时 3 秒，超限、恒零输出或奇异分母均不进入可执行层。

[查询索引](atlas/index.py)随页面同时切换。`lookup.json.gz` 服务于 `list`、`route`、`physics`、`failures` 和 `research`，`expressions.json.gz` 用于 `new-count`。查询核对发布版本、压缩快照和索引指纹，索引不可用时回退至完整快照。`--snapshot` 始终校验原始数据并重放。可能使用条件推论的查询仍需核对当前引擎锁。

离线页面内嵌 gzip 数据，需支持 `DecompressionStream` 的浏览器。文献详情每批显示 12 条公式。安装好 Node、Playwright 和 Chrome 后，在完整语料构建完成后运行 `node tests/test_atlas.cjs` 验证分批浏览、来源往返、学习路线和探索材料。

从项目根目录运行 `python3 -m unittest discover -s tests`，只收集[本仓测试](tests/)。数学绑定测试通过 `REASONING_PYTHON` 指定的研究环境运行。

### 按物理量探索推导

`python3 study.py physics` 导出当前快照的物理量、来源绑定的有向表达式、条件推论及失效条目。物理量的 dimension 字段指定代入单位，entity_level 标识作用对象。新增签名时在[物理签名表](physical-signatures.json)登记原式、PDF、页码、式号和原页证据指纹。只将已经核对的等式写入可计算层，证据不匹配时暂停其依赖推论。

`python3 study.py search --include-unverified --input ratio --output rho` 查询从强度比到偏振度的条件推论。重复使用 `--input` 给定多个可用物理量，`--domain` 指定适用域。返回的 steps 可在同快照的 physics 结果中定位；推论步骤为回执指纹及候选序号。对同域跨文献关系须按返回条件确认测量口径。使用 `--term` 查询题名、原式或符号字典，词面查询覆盖待分类公式；lexical_count 是匹配的来源记录数。

[符号探索器](../reasoning/explore.py)将选定输入做单位检查和代数核验。其[使用入口](../reasoning/README.md)说明推论回写、重放和适用边界。

单点探索使用 `study.py search`。默认 `discovery` 检索全库，逐项给出原页及数学绑定的阻塞原因。`--trust candidate` 限定有本地原页核对证据的记录，`--trust execute` 进一步要求物理签名的表达式与原式核对通过。`--trust approved` 限定上游逐式批准。返回包包含原式、原页证据、变量、上游 Python 映射、签名条件和已登记反例。上游的 scalar_syntax_checked 只表示语法检查；推导时使用签名中的已绑定表达式。带歧义的物理量可按 `别名@entity_level` 限定。`--context-pages 0|1|2` 控制邻页范围。`--lemma eqe-gain-identifiability` 回查引理的原式。

`python3 study.py physics --trust execute` 在通过原式绑定的签名下提供 diagnostics。pi_basis 的顺序定义 Pi1、Pi2 等无量纲群，pi_equation 给出用这些群改写的方程。参考尺度取正且非零；归一化按原签名单位进行。log_elasticity 是固定其余独立输入的偏弹性，需遵守签名条件。通过 `python3 study.py failures` 查看有活跃前提的反例，追加引理 ID、原式记录 ID 或签名名可缩小范围。旧快照可用原有字段查询。
