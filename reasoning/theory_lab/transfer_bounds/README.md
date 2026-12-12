# 多态转移响应的数学复核

[综合报告](../../../../process/reasoning/research/triplet-ptz-vibronics/midnight-20261202/report.md) 给出假设、端点定义和材料例子。[运行索引](../../../../process/reasoning/research/triplet-ptz-vibronics/midnight-20261202/reverse-index.json) 登记输入、生成物和数值动力学脚本。

使用现有的 fomula-theory Python 环境，直接运行以下各文件。参数写在构造中，有理函数和数值对照写回对应研究目录。

- [可逆链的转折锐界](turnover_proof.py) 生成三至七态的有理例，检查正半轴上导数的全部根。
- [有向网络的推广](directed_turnovers.py) 检查非负速率、行列式次数和 Wronskian 恒等式。
- [相干三中心与二聚体](coherent_exact.py) 从密度矩阵元重建积分主方程，给出两个转折与一对复极点的精确证书。
- [真实高态与平均首达时间](orbach_check.py) 检查 Orbach 原式、三态误差锐界以及任意可逆图的首达容量恒等式。
