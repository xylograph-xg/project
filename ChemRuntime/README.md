# ChemRuntime

在 Apple Silicon Mac 本地提交小分子计算，按任务编号追溯输入、软件构建、原始结果和科学判据。首次进入项目运行 `make ready`。已有环境日常使用 `./chem submit` 与 `./chem work` 即可。

|入口|用途|
|---|---|
|[快速开始](docs/快速开始.md)|安装、提交第一项计算、查看或取消|
|[软件能力](docs/软件能力.md)|已实现的方法、算例来源、可选软件与后端|
|[数据接口](docs/数据接口.md)|任务契约、资源、缓存和远程执行器协议|
|[故障处理](docs/故障处理.md)|日志、资源超限、环境修复和重试|
|[本机环境审计](../../process/ChemRuntime/环境审计.md) · [机器清单](../../process/ChemRuntime/machine_inventory.json)|实际采集的软件路径、版本、架构、依赖和系统能力|
|[最近测试回执](../../process/ChemRuntime/tests/junit.xml)|实际 CLI、并发、资源预算、缓存和检查点测试|
|[本机参考计算](../../process/ChemRuntime/验收.md) · [数值与判据](../../process/ChemRuntime/reference-results.json)|最近一次 demo 的耗时、内存与逐任务证据|
|[运行数据反向索引](../../process/ChemRuntime/reverse-index.json)|默认数据位置、产生方和使用方|

默认环境位于 `~/venv/ChemRuntime`，数据位于 `~/process/ChemRuntime`。表中的运行报告链接对应默认目录。指定其他位置时，CLI 输出实际数据目录。Git 只收录源码、测试、输入样本与精确的软件包锁。

## 使用范围

目前提供气相小分子参考计算、装箱和两个 GROMACS 基准。OLED 材料的力场、电荷拟合、激发态、形貌平衡与统计采样需要各自设计和验证。Windows 节点处于协议设计阶段。

[QuantumLab 的接口使用登记](docs/consumers/QuantumLab.md)
