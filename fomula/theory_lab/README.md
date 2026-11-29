# 理论探索试验

[GitHub 项目学习报告](../../../process/fomula/research/theory-trial-01/T000_reuse_audit.md)给出 AI-Newton、SciExplorer 与 ShinkaEvolve 的固定版本、实际样例、失败记录和可迁移的方法。[结果与反向索引](../../../process/fomula/research/theory-trial-01/reverse-index.json)

从项目根目录运行。环境建立在 `~/venv/fomula-theory`，本轮使用 Python 3.13，依赖见 [requirements.txt](requirements.txt)。

```sh
~/venv/fomula-theory/bin/python theory_lab/github_examples.py
```

在 GitHub 学习之前已运行一组公开的双态模型开发样例。重放入口为 `theory_lab/kernel.py`、`theory_lab/trials.py`，测试为 `python -m pytest -p no:cacheprovider -q theory_lab`，均使用同一环境。[文献读书快照](../../../process/fomula/research/theory-trial-01/graph.json)由 [evidence.py](evidence.py) 从指定版本导出。[数学候选](public-trials.json)与[计算回执](../../../process/fomula/research/theory-trial-01/trials.json)供开发核对。
