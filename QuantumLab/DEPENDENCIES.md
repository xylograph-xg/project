# 本地接口与运行数据

| 提供方 | 消费方与用途 | 反向记录 |
|---|---|---|
| [ChemRuntime CLI](../ChemRuntime/chem)、[ARM64 软件锁](../ChemRuntime/locks/osx-arm64.txt) | [执行适配](quantumlab/runtime.py)、[解释器入口](qlab)。队列执行、资源监控与 xTB 原始回执 | [ChemRuntime 消费方登记](../ChemRuntime/docs/consumers/QuantumLab.md) |
| [MolRegistry 分子与几何导出](../MolRegistry/molregistry/cli.py) | [登记库适配](quantumlab/registry.py)读取保留的预优化构象 | [MolRegistry 消费方登记](../MolRegistry/docs/consumers/QuantumLab.md) |
| [运行数据目录](../../process/QuantumLab/) | [工作流](quantumlab/workflow.py)产生批次、任务尝试及缓存回执，[解析](quantumlab/report.py)与[构象分析](quantumlab/analysis.py)消费 | [数据反向索引](../../process/QuantumLab/reverse-index.json) |
