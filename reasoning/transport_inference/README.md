# 可逆输运的往返时标与端点观测

从项目根目录运行，使用已有 fomula-theory 环境。计算结果写入[研究目录](../../../process/reasoning/research/two-boundary-transport/reverse-index.json)。[总报告](../../../process/reasoning/research/MIDNIGHT_2026-12-02.md)承接[此前报告目录](../../../process/reasoning/research/flux-calibration/report-index.md)。

|问题|运行模块（接在 python -m 后）|证明与回执|
|---|---|---|
|单节点局域损失、主子式和端口互易性|transport_inference.interventions、transport_inference.dose_checks、transport_inference.reciprocity、transport_inference.photon_bound|[候选式](../../../process/reasoning/research/two-boundary-transport/FORMULA_CANDIDATES.md)|
|可逆网络的平均与方差、固定图最优占据|transport_inference.commute、transport_inference.clock_optimum|[推导与极值](../../../process/reasoning/research/two-boundary-transport/COMMUTE.md)|
|任意正权重及两时间窗的界|transport_inference.laplace_bound、transport_inference.frequency_ratio、transport_inference.drift_clock、transport_inference.finite_test|[时间权重与检验](../../../process/reasoning/research/two-boundary-transport/LAPLACE.md)|
|均匀膜、分层、边界等价介质|transport_inference.slabs|[有限区间推论](../../../process/reasoning/research/two-boundary-transport/SLABS.md)|
|两个光学设计的计数|依次运行 transport_inference.dose_checks、transport_inference.endpoint_photons、transport_inference.photon_replay|[逐次光子复算](../../../process/reasoning/research/two-boundary-transport/photon-replay.json)|
|实测微珠、射频、量子点和周期光势|transport_inference.tracks、transport_inference.censoring、transport_inference.rf_ports、transport_inference.archive_cycles、transport_inference.periodic|[实验输入和物理边界](../../../process/reasoning/research/two-boundary-transport/FINDINGS.md)|
|冻结预测与新文件复核|transport_inference.replicates freeze、transport_inference.replicate_download、transport_inference.replicates score|[预测输入](../../../process/reasoning/research/two-boundary-transport/replicate-forecast.json)|
|集合端点方差、制备反例、逐圈记忆|transport_inference.entrance_cycles、transport_inference.entrance_proof、transport_inference.entrance_memory|[平稳入态证明与精确反例](../../../process/reasoning/research/two-boundary-transport/entrance-cycles/FINDINGS.md)|
|集合单圈的两个时间权重|transport_inference.entrance_weights、transport_inference.entrance_elasticity、transport_inference.entrance_certificate|[正系数证书与混合阈值](../../../process/reasoning/research/two-boundary-transport/entrance-cycles/path-certificate.json)|
|方向对照、随访功效与新实测|transport_inference.exposure_power、transport_inference.exposure_data fetch、transport_inference.exposure_data score|[公开文件冻结协议](../../../process/reasoning/research/two-boundary-transport/entrance-cycles/exposure/protocol.json)|
|固定图质量搜索的原基线|transport_inference.endpoint_sets|[原探索与局限](../../../process/reasoning/research/two-boundary-transport/FAILED_ATTEMPTS.md)|

例如用 `~/venv/fomula-theory/bin/python -m transport_inference.frequency_ratio` 重放双权重检验。成图使用项目已有的绘图库环境，以 `~/venv/paper/infrastructure/web/bin/python -m transport_inference.figure` 运行。运行档案包含已固定版本的实验输入或指向原项目输入的相对路径。Laplace 积分权重、光子计数与档案筛选口径保存在各实验协议中。

留出评分后进行的时间分段诊断可由 `python -m transport_inference.replicate_diagnostic` 重放。[完整时间段与替换参数](../../../process/reasoning/research/two-boundary-transport/replicate-diagnostic.json)

`python -m transport_inference.rational_checks` 对四态锐界及五态不等导通网络做精确有理函数检验。[分数与系数](../../../process/reasoning/research/two-boundary-transport/rational-checks.json)

[完整往返理论研究稿](../../../process/reasoning/research/two-boundary-paper/COMMUTE_PAPER.md)汇集单态、集合与真实方向对照。[来源、原始文件和回执](../../../process/reasoning/research/two-boundary-paper/reverse-index.json)登记两份研究协议及各计算的入口。图用已有绘图环境运行 `python -m transport_inference.entrance_figure`。

对固定有理网络，`python -m transport_inference.entrance_all_weights` 从首达有理函数判定全部正权重。[消元证书](../../../process/reasoning/research/two-boundary-transport/entrance-cycles/all-weights.json)另含恒等、相容与违规对照。指定微态制备的任意分布逼近由 `transport_inference.entrance_preparation` 复算。[生成元验证](../../../process/reasoning/research/two-boundary-transport/entrance-cycles/preparation-density.json)

`transport_inference.entrance_blocks` 从短圈记录独立恢复主根，并复核单入口对端的两圈/一圈比。`transport_inference.entrance_masses` 从节点占时的协方差求固定导通下的唯一最优质量，再从分腿首达变换求导核对。[短圈记录](../../../process/reasoning/research/two-boundary-transport/entrance-cycles/short-blocks.json) · [质量设计](../../../process/reasoning/research/two-boundary-transport/entrance-cycles/optimal-masses.json)

`transport_inference.entrance_block_data` 在 421、463a 的已见数据上，按粒子保留同一次启动的单圈和连续双圈，给出单入口条件下的[删失比值回看](../../../process/reasoning/research/two-boundary-transport/entrance-cycles/block-data.json)。

二分区相邻停留时间的[边际协方差锐界、六态反例与三标签方向](../../../process/reasoning/research/two-boundary-partitions/PAPER.md)由 `transport_inference.partition_clock` 和 `transport_inference.partition_data` 重放。前者保留完整配对和生成元，后者使用已见 421/463a 的逐帧标签与粒子重抽样。[原始输入及回执](../../../process/reasoning/research/two-boundary-partitions/reverse-index.json)
