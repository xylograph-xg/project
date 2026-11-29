# OLED 理论图谱

[供体时间门与速率跨度](../../process/fomula/research/donor-five-gates/derivation.md)从式（17）、（19）推导读图误差下的速率跨度界。图谱入口为 `python3 study.py route donor-gate-span`；运行 `python3 donor_window/five_gates.py` 重算八种薄膜、取等例和失败反例。

[共掺 CBP 薄膜的供体衰减与受体敏化小试](../../process/fomula/research/donor-window/report.html)核对了图 31、有限时间窗内的参数相容区域和一次受体上升沿测量的光子预算。从项目根运行 `python3 donor_window/replay.py` 可重建数值与图。[源码入口](donor_window/replay.py) · [运行索引](../../process/fomula/research/donor-window/reverse-index.json)

[OLED 理论选题与可行性研究](../../process/fomula/research/2026-11-28/report.html)比较低偏压猝灭、TADF 速率反演与顶发射角谱三个课题，附论文先例、GitHub 版本和实测基线。运行 `python3 quenching_pilot.py`（NumPy 2.x）可重算六组泵浦剖面的奇异值及对应的发光预测。

打开[本地图谱](../../process/fomula/index.html)。首页打开可离线交互的三维图谱。点领域、知识点逐层展开，或搜索主题、公式、文献与 DOI 直接定位公式组。选择公式组可查看归属与已整理的推导，继续打开文献出处。选择学习路线时，箭头依次连接输入公式、推导步骤和目标公式。

拖动旋转，滚轮以指针为中心缩放，Shift 拖动平移。触屏可双指缩放及平移。“复位视角”恢复当前层级，“展开全库”显示当前快照的全部公式组，待定位记录另列。总览按研究领域显示，右侧列出每个领域的知识点数与公式组数，待定位公式有独立入口。悬停可突出相邻节点与关系，放大后显示更多标签，按 `/` 可直接搜索。

“公式组”展示全部上游公式及三个整理示例。搜索主题、文献、符号或 LaTeX，可筛选多版本或跨文献的组。点组名查看归并依据、每个原式和对应出处，也可将指定版本加入探索材料。下方的三个模型保留条件推导与滑块试算。

在“文献索引”按论文、DOI、主题、LaTeX 或变量查询已发布的条目。“查看跨文献关联”按完全相同的变量名查找其他文献，优先列出共有符号较多的六条。该关系用于发现线索，符号的定义、单位及适用对象需要独立核对。上游记录的转录与视觉复核状态随公式展示。

把多条公式加入“探索材料”，填写问题并复制整组上下文。材料包含来源页、文献指纹、变量、已知条件与推导归属。研究选区和问题在本次页面会话内有效，刷新前可复制保留。

## 面向发表的理论发掘

跨领域的完整研究用 `$scientific-inquiry`。它从已有证据与竞争解释开始，冻结预测，检验反例，给出裁决并把可迁移的操作写成经验。物理专项目录继续提供各阶段的深入方法。[通用技能](skills/scientific-inquiry/SKILL.md) · [个人调用入口](../../.codex/skills/scientific-inquiry/SKILL.md) · [跨域重放实例](skills/scientific-inquiry/references/rc-example.md)

[GitHub 项目经验与本地重放](theory_lab/README.md)记录了 AI-Newton 的定律覆盖范围、SciExplorer 的单轨迹反例和 ShinkaEvolve 的硬约束校验。

用 `$physics-theory-discovery` 从自己的公式谱系发掘理论命题。沿已有路线和公式组核对原式，尝试消元、求界、取极限或构造反例，再按库内新增结论和桥接假设比较候选。例如：“只从取向、出光与寿命三条关系出发，判断提高水平取向何时能提高外部效率。” [总流程](skills/physics-theory-discovery/SKILL.md) · [纯公式演练](skills/physics-theory-discovery/references/formula-lineage.md) · [后续实证演练](skills/physics-theory-discovery/references/oled-case.md)

已有具体课题时可直接进入[先例、代码与数据检索](skills/physics-evidence-search/SKILL.md)、[最小理论验证](skills/physics-model-pilot/SKILL.md)或[论文可行性判断](skills/physics-paper-assessment/SKILL.md)。四个技能的权威版本在本项目的 `skills/`。本机个人技能目录通过同名相对符号链接引用，入口为[总流程](../../.codex/skills/physics-theory-discovery/SKILL.md)、[检索](../../.codex/skills/physics-evidence-search/SKILL.md)、[验证](../../.codex/skills/physics-model-pilot/SKILL.md)和[评估](../../.codex/skills/physics-paper-assessment/SKILL.md)。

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

路线返回有序的关系、端点绑定、原始记录、论文元数据及带单位的输入与预期值。一个关系可能需要多个输入，字段 `inputs` 保留它们。公式组查询同时返回其知识点、数学结构和双向可达的关系。字段 `notation_leads` 只记录同篇邻页中“左端定义量出现在另一式右端”的带下标符号。它供发现可能的依赖，每条线索可回溯两条转录。科学状态沿用上游。

### 扩充体系

- [知识点](topics.json)维护领域、学习目标与先修关系。[定位清单](topic-members.json)以公式组 ID 指向知识点。新增组先进入“待定位”，开发者可通过 `pending` 查询逐项核对。
- [学习路线](learning-routes.json)按关系指定输入、目标、条件、结果与算例。来源绑定论文、PDF 页、PDF 指纹和 LaTeX 指纹。端点缺失或命中多条时保留缺口，暂停该路线的一键导入。
- [数学结构](methods.json)按原式的排版词元生成检索索引；每次命中保留具体原式。当前识别显式算符，其他等价记法可能尚未命中。
- [关系构建](knowledge.py)检查先修环、悬空配置和重复定位。[快照查询](study.py)为后续开发提供与网页相同的数据。运行 `python3 -m unittest discover` 检查归并和学习图谱的回归用例。

## 公式归并

[归并算法](families.py)按数学词元处理排版差异，对可辨认的索引采用一一对应的重命名，保留重复位置、系数、正负号和运算顺序。同一文献可据此自动归组。跨文献自动匹配另核对主题及变量表。带义的下标、数值、复杂求和作用域和向量标记默认保留。

[有依据的映射](family-rules.json)记录分量特例、变量换名和条件等价变形，绑定论文 ID、PDF 指纹和原式指纹。例如层号、偏振方向可作为同一关系的不同实例；取逆、归一化等变形的前提写在组说明中。原式改变后旧规则不会仅凭页码或行号套用。每条记录恰属一组，单条组表示尚无已识别的对应版本。组数随新证据和映射更新，组内各式的取值、适用对象和复核状态分别保留。

## 数据与更新

双击[更新图谱.command](更新图谱.command)使用当前结果重建并打开页面。命令行使用 Python 3.9+ 标准库，在项目目录运行：

```sh
python3 build.py
```

输入是 [oled-formulas 的 v3 单篇导出](../tools/oled-formulas/oled_formulas/README.md) 和同批文献库的 SQLite 元数据，默认经[已登记文献盘](../../process/paper/archive-volume/paper-library/oled-formulas-20261125)只读访问。迁移相同结构的文献库时使用 `--corpus` 指向含 `formulas.sqlite3` 的目录。上游记录中的原件和裁图需位于其登记位置。图谱从[已有示例清单](../../process/paper/reports/evidence/20261125-oled-corpus/examples/formulas.json)取得三条转录，从 [models.json](models.json) 取得模型解释、适用域和数学推论。三个分支各有独立证据。新增分支需同步模型的试算实现。

构建期间按文件读取上游的已发布版本，每篇导出均记录独立指纹。快照覆盖本次实际读取的材料。无公式的导出仍在“全部单篇导出”中可查。一个模型示例与同篇候选属于不同来源层，面板分别计数。文献的解释及本项目推论可随证据修订，上游核验结论沿用其发布状态。

[结果索引](../../process/fomula/reverse-index.json)登记页面、按内容指纹保存的数据快照和产生方。排版依赖本机已有的 [KaTeX](vendor/katex/KATEX-LICENSE)。首次打开和后续浏览均可离线进行。
