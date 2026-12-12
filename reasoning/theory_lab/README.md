# 理论探索试验

[GitHub 项目学习报告](../../../process/reasoning/research/theory-trial-01/T000_reuse_audit.md)给出 AI-Newton、SciExplorer 与 ShinkaEvolve 的固定版本、实际样例、失败记录和可迁移的方法。[结果与反向索引](../../../process/reasoning/research/theory-trial-01/reverse-index.json)

从项目根目录运行。环境建立在 `~/venv/fomula-theory`，本轮使用 Python 3.13，依赖见 [requirements.txt](requirements.txt)。

```sh
~/venv/fomula-theory/bin/python theory_lab/github_examples.py
```

在 GitHub 学习之前已运行一组公开的双态模型开发样例。重放入口为 `theory_lab/kernel.py`、`theory_lab/trials.py`，测试为 `python -m pytest -p no:cacheprovider -q -k 'test_kernel or test_research_record'`，均使用同一环境。[文献读书快照](../../../process/reasoning/research/theory-trial-01/graph.json)由 [evidence.py](evidence.py) 从指定版本导出。[数学候选](public-trials.json)与[计算回执](../../../process/reasoning/research/theory-trial-01/trials.json)供开发核对。

[自主研究状态与接续入口](../../../process/reasoning/research/RESEARCH_STATE.md)汇总当前问题池、候选推导及失败记录。低偏压 OLED 课题从同一收光、不同泵浦的读数反推猝灭位置，再引入位移电流给出的面电荷预算。从项目根目录用下列入口重算。[条件推导及文献比较](../../../process/reasoning/research/quench-pump-bounds/FINDINGS.md) · [原始输入与回执](../../../process/reasoning/research/quench-pump-bounds/reverse-index.json)

```sh
~/venv/fomula-theory/bin/python quenching_bounds.py
~/venv/fomula-theory/bin/python quenching_charge.py
```

研究环境另可运行 `python -m quenching_study.temperature_test` 重算跨剂量与共用分布检验，`python -m quenching_study.charge_sensitivity` 重算面电荷、发表参数差异与空间下界。图 4B、5E 的矢量读数入口为 [figure_read.py](../quenching_study/figure_read.py)，使用已有 PyMuPDF 环境。[其它局部复算](../quenching_study) · [完整运行索引](../../../process/reasoning/research/quench-pump-bounds/reverse-index.json)

电压扫描将发光读数与位移电流逐窗配对，[推导与原图](../../../process/reasoning/research/quench-voltage/FINDINGS.md)可从[电压索引](../../../process/reasoning/research/quench-voltage/reverse-index.json)重放。独立器件的间隔层研究用预留的两个距离检验指数与平面距离律，[实测比较](../../../process/reasoning/research/quench-spacer/FINDINGS.md)附[来源与读点](../../../process/reasoning/research/quench-spacer/reverse-index.json)。 从项目根目录运行 `~/venv/paper/infrastructure/web/bin/python -m quenching_study.spacer_replay` 一次重放三个阶段，加 `--verify` 校验[当前重放清单](../../../process/reasoning/research/quench-spacer/replays/current/manifest.json)中的输入、代码与产物。

三维课题给出固定探测的稳态等价、时间矩检验、连续深度界及未知纵向扩散的一维反例。[推导与验证](../../../process/reasoning/research/quench-lateral/FINDINGS.md) · [原始输入、随机种子和重放入口](../../../process/reasoning/research/quench-lateral/reverse-index.json)。电极权重势课题核对同一图的正扫和回扫，并量化两个光学等价模型的电荷差异。[电学判据](../../../process/reasoning/research/quench-electrode/FINDINGS.md) · [计算及原图索引](../../../process/reasoning/research/quench-electrode/reverse-index.json)。

参考膜厚度分支用 5、10 nm 约束纵向扩散和界面速度，再预测 15 nm 的光损失。用研究环境运行 `python -m quenching_study.thickness_optics` 可重算厚度误差、速度重复性及两倍扩散的判别门槛。[留出结果](../../../process/reasoning/research/quench-lateral/thickness-optics/FINDINGS.md) · [候选推导](../../../process/reasoning/research/quench-lateral/thickness-optics/FORMULA_CANDIDATES.md) · [输入与回执](../../../process/reasoning/research/quench-lateral/thickness-optics/reverse-index.json)

三厚度界面重复性由 [连续误差盒](../quenching_study/thickness_certificate.py) 和 [全扩散系数范围](../quenching_study/diffusion_certificate.py) 复核。第二泵浦和远程猝灭的 [跨模型复核](../quenching_study/sheet_inverse.py) 使用独立粒子排布。[最终研究报告](../../../process/reasoning/research/NOON_2026-12-01.md) · [复算与来源索引](../../../process/reasoning/research/quench-lateral/same-film/reverse-index.json)

双端输运分支从局部吸收和完整往返时长恢复可观察的传播概率，给出可逆网络的方差、双权重锐界及分层扩散的反例。[源码与重放](../transport_inference/README.md) · [推导与实测索引](../../../process/reasoning/research/two-boundary-transport/reverse-index.json)
