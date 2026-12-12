# OLED 理论推导与专题验证

从[公式图谱](../fomula/README.md)选择原式，在本项目保存推导、反例、模型和复算程序。[研究运行索引](../../process/reasoning/reverse-index.json)登记输入来源和各专题产物。

| 专题 | 源码 |
|---|---|
| 激子、光谱、速率与可辨识性 | [理论研究](theory_lab/README.md) |
| 可逆输运与首达时间 | [输运反演](transport_inference/README.md) |
| 猝灭与界面 | [专题模型](quenching_study/) |
| 供体衰减与距离尺度 | [供体时间窗](donor_window/) |

在本目录运行 `python3 ../fomula/study.py route donor-distance-scale` 查询图谱里的原式和教学路线，运行 `python3 -m donor_window.distance_scale` 复算有理数算例。[专题证明](../../process/reasoning/research/donor-distance-scale/derivation.md) · [研究状态](../../process/reasoning/research/RESEARCH_STATE.md)

源码拆分前的提交历史保存在相邻 fomula 仓库。旧报告、暂停任务和历史回执使用的旧路径通过相对链接解析到本项目。

## 独立回归与数据目录

在项目根目录用 Python 3.13 环境安装[研究与测试依赖](theory_lab/requirements.txt)，运行与 [CI](.github/workflows/scientific-regression.yml) 相同的测试。首次使用可用 `python3.13 -m venv ~/venv/reasoning` 建环境，再执行 `source ~/venv/reasoning/bin/activate`。

```sh
python -m pip install -r theory_lab/requirements.txt
python -m pytest -q
```

使用 `python -m 包名.模块名` 运行专题，旧的脚本入口也能直接启动。科学校验依赖断言，禁止用 `-O`、`-OO` 或非零 `PYTHONOPTIMIZE` 运行。回归测试随 Git 的 `tests/` 目录提交，文件用 `test_*.py` 命名。普通检出和 CI 直接读取该目录。本机精简检出通过同名文件的相对链接读取[外置测试](../../process/reasoning/tests/)，使用相同的 pytest 命令。

测试在当前解释器中运行，不需要本地实验数据或相邻图谱。只复核供体、输运、三重态和猝灭基线时可用 `python -m pytest -q -k test_research_baseline`。重算带原始数据的温度实验请单独运行 `python -m quenching_study.temperature_test`，会更新该专题的 `temperature_test.json`。

本机精简检出按[测试维护说明](../README.md#外置测试)切换到编辑模式后再改用例。普通检出直接编辑。

[路径配置](research_paths.py)默认读取 `~/process` 下的研究数据。迁移时可用以下环境变量指定已有目录。相对路径以本项目根目录为基准，`FOMULA_OUT` 依图谱约定以图谱源码目录为基准。

| 环境变量 | 默认位置与用途 |
|---|---|
| `PROCESS_ROOT` | `~/process`，包含 reasoning、paper、fomula 的数据根目录 |
| `REASONING_OUT` | `$PROCESS_ROOT/reasoning`，专题数据在其 `research/` 下 |
| `QUENCHING_INPUTS` | 光学常数 nk_library.csv 的独立输入目录，未设置时兼容原 quench-pump-bounds 目录 |
| `FOMULA_ROOT` | [图谱源码](../fomula/)，提供 study.py、build.py、引理卡与推论回执 |
| `FOMULA_OUT` | `$PROCESS_ROOT/fomula`，存放图谱发布索引和快照 |

为兼容直接执行脚本，以下目录的 `research_paths.py` 都是指向根目录同名模块的相对符号链接，移动时应一起保留。
[猝灭](quenching_study/research_paths.py) · [输运](transport_inference/research_paths.py) · [供体](donor_window/research_paths.py) · [理论](theory_lab/research_paths.py) · [跨材料](theory_lab/cross_material_kinetics/research_paths.py) · [时间门](theory_lab/gate_sensitivity/research_paths.py) · [观测一致性](theory_lab/observable_consistency/research_paths.py) · [传输界](theory_lab/transfer_bounds/research_paths.py) · [删窗](theory_lab/window_deletion/research_paths.py)

### 复算与回执判读

- 用 `python -m donor_window.replay` 在新目录重放供体实验。默认使用当前解释器，指定旧环境可设置 `DONOR_PDF_PYTHON` 和 `DONOR_NUM_PYTHON`。回执保留所有字节差异，单列仅版本字段不同的文件，任何差异都会返回非零状态。
- 运行 `python -m theory_lab.window_deletion.subdivide --max-nodes 10000` 时，每种样品分别计数。若仍有未决节点且未找到见证，程序返回非零状态。相同输入和源码用同一命令续算。检查 [细分入口](theory_lab/window_deletion/subdivide.py) 的样品状态，区分可行见证、全部排除与预算耗尽。Radau 数值包络只用于比较，不能替代区间证书。
- [六项 NPB 搜索](theory_lab/box_search.py)按新评估的子盒计费，只有剩余预算能容纳两个子盒时才继续。以 `done`、`stop_reason` 和实际区间宽度核对是否达到目标。并发搜索用不同的 `--tag`，独立复算用不同的 `REASONING_OUT`，先在相应目录准备输入。
- [历史回执核对](../../process/reasoning/research/exciton-return-disorder/receipt-status.json)列出旧版提前结束但标为完成的记录。按 SHA256 核对对应版本，原始上下界和见证保留。运行 [核对程序](theory_lab/receipt_status.py) `python -m theory_lab.receipt_status` 可根据专题索引重新生成。

归档供体实验的数值阶段使用 Python 3.12.14 和 [原数值依赖](donor_window/requirements-numeric.txt)。本机以下命令可逐字节重放。PDF 阶段使用 Python 3.13.16、NumPy 2.5.3 和 PyMuPDF 1.28.2。

```sh
DONOR_PDF_PYTHON="$HOME/venv/bin/python" \
DONOR_NUM_PYTHON="$HOME/venv/reasoning-donor-312/bin/python" \
"$HOME/venv/reasoning/bin/python" -m donor_window.replay
```

## 面向发表的理论发掘

跨领域的完整研究用 `$scientific-inquiry`。它从已有证据与竞争解释开始，冻结预测，检验反例，给出裁决并把可迁移的操作写成经验。物理专项目录继续提供各阶段的深入方法。[通用技能](skills/scientific-inquiry/SKILL.md) · [个人调用入口](../../.codex/skills/scientific-inquiry/SKILL.md) · [跨域重放实例](skills/scientific-inquiry/references/rc-example.md)

[GitHub 项目经验与本地重放](theory_lab/README.md)记录了 AI-Newton 的定律覆盖范围、SciExplorer 的单轨迹反例和 ShinkaEvolve 的硬约束校验。

用 `$physics-theory-discovery` 从自己的公式谱系发掘理论命题。沿已有路线和公式组核对原式，尝试消元、求界、取极限或构造反例，再按库内新增结论和桥接假设比较候选。例如：“只从取向、出光与寿命三条关系出发，判断提高水平取向何时能提高外部效率。” [总流程](skills/physics-theory-discovery/SKILL.md) · [纯公式演练](skills/physics-theory-discovery/references/formula-lineage.md) · [后续实证演练](skills/physics-theory-discovery/references/oled-case.md)

收到 Gemini 科研回复后，按[科研续派技能](skills/gemini-research-dispatch/SKILL.md)核对咨询、去重并派发；[个人调用入口](../../.codex/skills/gemini-research-dispatch/SKILL.md)使用同一源码。[面板批次配置](../paper/infrastructure/config/task_panel_projects.json)登记当前批次和交接目录。

已有具体课题时可直接进入[先例、代码与数据检索](skills/physics-evidence-search/SKILL.md)、[最小理论验证](skills/physics-model-pilot/SKILL.md)或[论文可行性判断](skills/physics-paper-assessment/SKILL.md)。四个技能的权威版本在本项目的 `skills/`。本机个人技能目录通过同名相对符号链接引用，入口为[总流程](../../.codex/skills/physics-theory-discovery/SKILL.md)、[检索](../../.codex/skills/physics-evidence-search/SKILL.md)、[验证](../../.codex/skills/physics-model-pilot/SKILL.md)和[评估](../../.codex/skills/physics-paper-assessment/SKILL.md)。

## 从图谱表达式探索

从本项目根目录运行：

```sh
~/venv/fomula-theory/bin/python explore.py polar-degree polar-ratio --target rho --control ratio --right-limit-at 1 --scale channel_a channel_b
```

`explore.py` 和 `eqe_gain.py` 通过[查询入口](atlas_client.py)调用 [study.py](../fomula/study.py)，固定使用 `--trust execute`。旧选项 `--include-unverified` 已弃用，传入时提示移除，校验标准保持不变。登记前对照发布索引，快照有变化时重新查询前提，重建后重新查询确认回执已收录。

签名和量纲取自图谱的 `study.py physics`。引擎支持四则运算的显式定义、向前代入、对一个共享变量的一次消元、局部偏导、雅可比一般秩及指定边界的右极限。控制参数的驻点属于数学候选，物理可达性需按原页条件核对。用 `--snapshot` 指定冻结输入，用 `--register` 将结果和前提指纹写入 [fomula 的推论目录](../fomula/derived-claims/)，随后重建并核对发布快照。相同前提和引擎版本的同一计算复用首次回执。用 `explore.py --replay <回执SHA256>` 在冻结输入上比较完整计算结果。引擎源码、SymPy 或 Pint 版本变化时，旧回执标为 stale。返回条件中的非零约束属于对应消元路径。模型适用性和先例审查另据独立证据判断。

两次 EQE 的单点试验运行 `python3 eqe_gain.py 1/10 1/5 1 3`。四个数依次表示两个 EQE 和出光比的上下限。程序从当前快照取回[引理卡](../fomula/lemma-cards/eqe-gain-identifiability.json)和原式，对增加、持平、下降逐支给出见证或排除原因。该原式已有本地原页核对，尚无上游批准。

### 取向标定与压力测试

从本目录用研究环境运行以下入口。端点总速率和收集速率按同一单位输入。独立标定给出单种群辐射分支概率的闭区间，漂移上限的单位是每单位取向比例的速率变化。三点见证依次对应取向 0、标定点和 1。[引理与反例](../fomula/lemma-cards/orientation-calibration-drift.json)

```sh
~/venv/fomula-theory/bin/python orientation_calibration.py --rates 2 4 --collected 1/2 6/5 --h 0 --yield-interval 3/4 3/4 --drift 1/5 --compare 0 1 --design 0 1/8 2 --design 1 1/8 1
~/venv/fomula-theory/bin/python orientation_pilot.py
~/venv/fomula-theory/bin/python orientation_pilot.py --rate-support-mean 1 3 2
```

成本与误差由调用方给出。design 比较指定两种恒定暗率假设，漂移下的端点排序另由标定可行域计算。对抗检验先运行端点见证，再用独立单种群 ODE 合成的辐射读数做带噪判别。多种群入口给出已知速率范围和均值下的**种群积分寿命**紧界；用光子加权测得的寿命需要单独的权重模型。[运行回执](../../process/reasoning/research/orientation-design/pilot.json)
