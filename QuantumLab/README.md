# QuantumLab

从带电荷、自旋和三维几何的分子出发，在本机 CPU 上批量计算气相基态和垂直激发性质。计算结果、原始证据和验证记录可以从[本机交付报告](../../process/QuantumLab/验收.md)进入。

## 在这台 Mac 上运行

在本目录执行以下命令。run 打印批次目录，全部步骤成功时退出码为 0。

```sh
./qlab doctor
./qlab estimate examples/demo.json
./qlab run examples/demo.json
./qlab test
```

本机复用 ChemRuntime 的 ARM64 环境。恢复相同软件构建可使用[锁文件](../ChemRuntime/locks/osx-arm64.txt)和[安装入口](../ChemRuntime/Makefile)。独立部署可用 conda-forge 兼容的包管理器按 [environment.yml](environment.yml) 在 `~/venv/QuantumLab` 创建前缀，设置 `QUANTUMLAB_ENV="$HOME/venv/QuantumLab"`。独立环境配置未在新机器复建。相邻 ChemRuntime CLI 存在时，GFN2 优化通过其 submit、work、show 执行，使用各任务自己的队列、预算和原始回执；没有该入口时直接调用 xTB。PySCF 任务使用独立子进程。本机实际版本见[探测结果](../../process/QuantumLab/doctor-final.json)。

## 从输入到性质

复制[甲醛模板](examples/demo.json)。每个 inputs 元素指定相对配置文件的 file、整数 charge、multiplicity。读入多记录 SDF 和多帧 XYZ，每帧独立执行 steps。坐标一律 Å。SDF 需要显式氢原子坐标和三维标记。XYZ 没有键级或形式电荷，须由提供方核实身份、质子化与原子映射。geometry_label 可标明实验、MD 帧或前序计算的来源。

MolRegistry 输入可写成 `{"registry_conformer":5,"charge":0,"multiplicity":1}`，编号按当前登记库选取。通过公开 job 导出读取分子 ID、几何 ID、电荷、多重度和 XYZ，在批次中保留导出原件。registry_root 可指定相对配置文件的另一登记库。其他几何来源可直接导出为 SDF 或 XYZ。[MolRegistry 接口](../MolRegistry/molregistry/cli.py)

| kind | 计算与结果 |
|---|---|
| xtb_opt | GFN2-xTB 基态预优化，检查收敛消息、元素顺序和输出坐标 |
| ground | HF 或 DFT 单点，SCF 能量、轨道、偶极、Mulliken 电荷、⟨S²⟩ |
| ground_opt | ASE BFGS 调用 PySCF 解析梯度，记录轨迹，最大原子受力阈值 0.02 eV/Å；未做 Hessian 极小点鉴别 |
| tda、tddft | 闭壳层受限参考，各自求 singlet/triplet 根；长度规范电偶极跃迁报告针对 singlet。TDA 单重激发另存 NTO 权重和 AO 系数 |
| delta_scf | 中性参考和显式指定多重度的正负离子，各自在相同核坐标重新收敛。报告垂直电子 IP = E(N−1) − E(N) 和 EA = E(N) − E(N+1) |

steps 中 id 唯一。geometry_from 指向前面的优化步骤，省略时使用原始几何。单点步骤不改变后续几何。profile 可选 gfn2、hf 或 pbe0。override 可设方法允许的 basis_set、functional、integration_grid、number_of_roots，实际合并结果存入任务。profile 适用范围与证据见[版本化方法表](profiles/methods.json)。超出本地验证组合的覆盖参数需要单独基准核验。

每个批次保留 config、原始结构、环境构建清单和 manifest。按 manifest 的 result（相对批次目录）进入任务尝试目录。其中 input.json 记录实际方法与全部坐标，stdout.log 记录 PySCF 原生日志，raw.json 记录工作进程直接取得的 API 字段；xTB 有 xtb.log、xtbopt.xyz 和 ChemRuntime 原始回执。report.json 的每项带单位、原始文件定位和解析操作，parser_version 标明解析器版本。可用 `./qlab parse 尝试目录` 重新生成 JSON 到标准输出。缓存核对输入、方法版本、代码、环境、计算条件与成功产物摘要。同分子不同构象和条件各自保留。中断后用相同配置重新运行，成功步骤可复用；失败尝试和日志保留。需要改变科学设置时创建独立配置并用 reason 写明理由，原批次继续保留。

每批次按序执行。limits 的 threads、memory_mb（MiB）、timeout_s、max_atoms、max_ao 控制单任务线程、采样进程树 RSS、墙钟超时、原子数与基函数数。estimate 提供规模与一个稠密 AO 矩阵的字节数；实际峰值取决于积分策略、格点、迭代和响应空间。多个独立批次的总资源由启动者安排。ChemRuntime 队列另有单队列预算。任务失败时检查 manifest 及尝试目录下的 failure.json 和原始日志。

## 构象分析与方法比较

以下命令在运行目录准备四个可重复生成的丁烷构象。从干净目录复现时执行 embed；已有同名 SDF 时沿用原始文件。

```sh
study="$HOME/process/QuantumLab/ensemble"
mkdir -p "$study"
cp examples/ensemble.json "$study/"
test -f "$study/butane.sdf" || ./qlab embed CCCC "$study/butane.sdf" --count 4 --seed 42
batch=$(./qlab run "$study/ensemble.json")
./qlab analyze "$batch" orbitals HOMO
```

dihedral 使用从 1 起算的四个原子编号。analyze 对指定 step 和标量性质检查元素顺序、推断的连接关系、电荷、自旋、方法及集合标签。跨文件合并需给相同 ensemble，并由用户确认同一立体异构体和原子映射。Kabsch 全原子对齐，RMSD 小于 0.1 Å 时列出疑似重复帧；当前比较固定原子对应关系。所有帧保留，报告均值、中位数、样本标准差、分位数、直方图及二面角散点图。角度相关性计算使用 cos(二面角)，须结合分布和角度对称性解释。只有显式声明同分布独立抽样时使用 --independent 请求均值的近似 t 区间。相关 MD 帧应先评估相关时间及有效样本数。构象搜索计数按帧等权，未建立 Host 中的热力学权重。

```sh
batch=$(./qlab run examples/demo.json)
./qlab compare "$batch" S1 pbe0 response
./qlab convert 1 eV nm
```

compare 只对相同帧、相同几何和单位计算后一个方法减前一个方法的数值差。S₁/T₁ 各自按本次求解的同自旋能量排序。跨构象或方法的态指认均标为不确定。convert 提供 Eh、eV、kJ/mol、kcal/mol、cm^-1、正光子能量与 nm，以及 e a0 和 Debye 之间的换算，输出保留输入、常数或乘数。

## 科学范围

方法分级、适用性和扩展项见[能力矩阵](CAPABILITIES.md)。运行数据与源码的双向入口见[依赖登记](DEPENDENCIES.md)。
