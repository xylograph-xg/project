# 本机方法与能力矩阵

本表限定在 Apple M5 Max、64 GiB 统一内存、原生 arm64 CPU 环境。程序版本与动态库构建见[机器探测](../../process/QuantumLab/doctor-final.json)。算例的科学适用范围小于软件的理论能力范围。

| 软件和版本 | 当前方法与验证 |
|---|---|
| xTB 6.8.0 | 实跑 GFN2-xTB 气相几何优化。读取终止状态、优化后 XYZ、总能所在行。甲醛、丁烷收敛；BPhen 指定构象的失败记录保留 |
| CREST 3.0.2 | 检测原生可执行文件和版本；QuantumLab 支持其多帧 XYZ 作为输入。搜索由 ChemRuntime 提供，当前项目未独立验收搜索完整性 |
| PySCF 2.15.1 | 已实跑 RHF/STO-3G、RKS/PBE0/def2-SVP、UKS 离子、PBE0/def2-SVPD 垂直 ΔSCF、TDA、TDDFT、解析核梯度和 TDA 单重态 NTO |
| ASE 3.30.0、RDKit 2026.09.3 | 已实跑 BFGS、ETKDGv3、SDF 多构象读写、连接关系检查与二面角分析 |
| NumPy 2.4.6、SciPy 1.17.1、Matplotlib 3.11.2 | 单位换算、刚体对齐、分位数、直方图和二面角散点图 |
| libcint 6.2.1、Libxc 7.2.0、OpenBLAS 0.3.34、LAPACK 3.11.0 | 安装构建记录可查，PySCF 算例完成。各底层库未分别做精度基准 |
| cclib 1.8.1、h5py 3.16.0 | 实测导入。PySCF 结果从本地 API 归档读取；xTB 使用原生输出解析器 |
| ORCA、Gaussian（g16/g09）、Multiwfn | 在检查的 PATH、常见安装目录中未定位到可用程序，未启用适配器 |
| geomeTRIC、PyBerny | 当前解释器无法导入。基态几何优化已由 ASE + PySCF 解析梯度验证 |

## 方法等级与态指认

EDUCATIONAL 用于教学复算，SCREENING 用于快速初筛，REFERENCE 需要说明参考体系、可比量、来源与误差，EXPERIMENTAL 记录待进一步基准的组合。APPROVED 需要科学审核与适用范围批准。当前发行版仅预置 EDUCATIONAL 与 SCREENING，无已批准的 OLED 生产方法。

GFN2 几何只是该近似势能面上的局部优化结果。HOMO/LUMO 来自选定参考态的轨道本征值，orbital_gap 由同一自旋通道的轨道差给出。垂直激发能取线性响应本征值。垂直 ΔE_ST 定义为同一基态坐标、同一方法下最低返回单重与三重激发能之差，报告同时给出几何、方法和两条原始字段。光谱中最强吸收可来自更高的根。各根保留占据与虚轨道编号和最大 |X| 对应的带符号振幅，TDDFT 还含 Y 分量，单个 X 振幅不能解释为态组态概率。三重态的自旋禁阻跃迁没有在此加入 SOC 强度。单重 TDA 的 NTO 权重与系数取自 PySCF，AO 顺序同时归档。[PySCF 响应理论与 NTO](https://pyscf.org/user/tddft.html)

- D–A 电荷转移态应检查轨道空间分离、长程交换及弥散基组敏感性，在输入 risk_tags 中标为 CT。PBE0 示例没有接受这类体系的普适标定。
- MR-TADF 的多重激发与短程关联可影响 S₁/T₁ 排序。diradical 与近简并体系需要自然占据数、主动空间和自旋态稳定性等额外证据。分别标为 MR-TADF、diradical。小轨道隙仅触发复核提示，单参考计算本身不能排除强静态关联。
- 开壳层基态使用 UHF/UKS，核查 ⟨S²⟩ 与 S(S+1)。不同自旋解、破缺对称性和金属中心的 ECP、相对论效应与 SOC 需要单独设计。可标为 metal；程序也识别常见过渡金属。自旋分辨响应入口仅支持闭壳层。
- 负垂直 EA 的有限基组阴离子解需要核验束缚性。Mulliken 电荷依赖基组与分区。实验 IP/EA 应另外记录实验条件。单分子气相吸收或能隙不能给出薄膜 PLQY、寿命、ISC、RISC 或器件效率。

## 高阶任务状态

| 扩展 | 本次状态与后续输入要求 |
|---|---|
| NTO | 已验证闭壳层单重 TDA，输出权重、AO 系数、AO 标签；跨几何态跟踪未实现 |
| 激发态优化、发射与绝热能级差 | 未实现。需要带态特征的梯度跟踪、初末态各自的优化结构、明确的参考能与零点能约定 |
| 频率、热修正 | 未实现。需要 Hessian、质量、频率单位、虚频检查以及温度、压力、标准态 |
| 重组能 | 未实现。需要明确电荷/自旋与两个已优化结构的四点能量及内外层定义 |
| SOC 与动力学 | 未实现。需明确算符、态基、单位、SOC 矩阵元及振动耦合模型。当前报告不生成速率 |
| 溶剂、点电荷或 Host 嵌入 | 未实现。需给出介质与响应条件、嵌入几何、环境电荷单位、边界与采样来源 |
| 多参考方法 | 未实现。需要主动空间、态平均权重、轨道选择、收敛与空间敏感性核验 |

PySCF 文档可作为后续实现的接口依据。[梯度与几何优化](https://pyscf.org/user/geomopt.html) · [多组态自洽场](https://pyscf.org/user/mcscf.html) · [溶剂](https://pyscf.org/user/solvent.html)
