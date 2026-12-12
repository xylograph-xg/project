# 首批来源与复核范围

每篇选取一项可明确定位的已执行流程。正文和配套 SI 的文件身份、相对文献库路径和完整 SHA-256 见[机器清单](../seed/sources.json)。下表页码均为登记 PDF 的物理页。原件留在本机，代码库只包含方法卡和支持该方法的引文。

| 方法卡 | 核对位置 | 方法与复现边界 | 出处 |
| --- | --- | --- | --- |
| [cho-md](../seed/cho-md.json) | SI P025–P026，Sample Preparation | 324 个 MADN 与 6 个 TTM-TPA，3.1% m/m。GAFF、ESP 电荷、NAMD、1 fs，末段 298 K、1 atm。末帧用于后续分析；拓扑、软件版本和独立重复未绑定 | [Cho 等](https://doi.org/10.1038/s41566-024-01458-3) |
| [aizawa-adc](../seed/aizawa-adc.json) | 正文 P006；SI P007 表 1 和脚注 c | HzTFEX2，UMP2 的 T1 几何，ADC(2)/cc-pVDZ，Q-Chem 5.3.0。表中 −34 meV 可由两项激发能核对；原计算输入与日志缺失 | [Aizawa 等](https://doi.org/10.1038/s41586-022-05132-y) |
| [ehrmaier-adc](../seed/ehrmaier-adc.json) | 正文 P002 §2.1、P003 §3.1 | 母体七嗪，MP2 的基态几何，ADC(2)/cc-pVDZ，文献垂直能隙 −0.28 eV。软件为 TURBOMOLE，版本未绑定 | [Ehrmaier 等](https://doi.org/10.1021/acs.jpca.9b06215) |
| [kim-tddft](../seed/kim-tddft.json) | 正文 P002，训练性质计算段 | ETKDG、UFF、GFN2-xTB 后进行 B3LYP/6-31G(d) 优化和 TD-DFT。1182 个分子中有 64 个计算失败，卡片保留此选择效应 | [Kim 等](https://doi.org/10.1039/d5dd00463b) |
| [murto-radical](../seed/murto-radical.json) | 正文 P007，DFT calculations | 自由基 D0 结构用 UB3LYP/def2-SVP 优化，垂直激发用 UCAM-B3LYP/def2-TZVP。区分闭壳层前体以及另行执行的 D1 优化 | [Murto 等](https://doi.org/10.1038/s41467-023-39834-2) |

Kim、Murto 和 Ehrmaier 的上述关键方法字段由正文支持，配套 SI 另外登记。Aizawa 的表格经过原页渲染核对。作者报告的参数、完整输入的可获得性和本地复现状态分别记录。
