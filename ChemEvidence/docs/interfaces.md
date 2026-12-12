# 本地接口

所有命令通过 `./ce` 运行。成功输出 JSON，失败返回非零退出码。可用 `./ce --help` 查看命令参数。未设置数据根时使用 `~/process/ChemEvidence`。工作库和演示库互相独立。

| 操作 | 参数 | 约束 |
| --- | --- | --- |
| source | metadata.json original.pdf | 按 [source Schema](../schemas/source-1.0.json) 登记正文或 SI，校验 SHA-256 |
| asset | file | 保存结构、输出或引擎日志的字节，返回哈希 |
| validate | card/source/benchmark/package file.json | 卡片还会解析来源、页码与所有证据引用 |
| import-card | card.json [--base N] | 新卡从 1 开始，修订绑定基准版本，同内容可重试 |
| show / history | method_id | 原始卡支持 --revision N；history 返回版本与审核事件 |
| diff | method_id old new | 查看两个版本的字段及引文变化 |
| query / queue / report | query 可用 --category 或 --text | 检索最新版本、待办审核或生成逐卡评估报告 |
| assess / compare | method_id 或 left right property | 缺失清单、复现计划或条件对齐 |
| review | method_id revision decision reviewer reason | 决定为 checked、rejected 或 approved |
| benchmark / benchmarks | 单个 JSON 文件 / 无参数 | 冻结登记与读取基准 |
| result / runs | benchmark_id result.json / benchmark_id | 追加运行或读取之前的比较及物理检查 |
| export | method_id [--production] | 输出带修订号及审批状态的[交换包](../schemas/package-1.0.json) |
| receive / export-record | platform file / sha256 new-file | 导入现有计算平台回执，按哈希导出原始字节；目标须为新文件 |

[来源清单](../seed/sources.json) 的每条 metadata 可直接用于 source。示范导入、修订与导出如下，目录应为本次操作选定的工作目录。

```sh
./ce show cho-md > "$HOME/process/ChemEvidence/cho-edit.json"
# 编辑依据、缺失项或证据后，基于读取时的版本提交
./ce import-card "$HOME/process/ChemEvidence/cho-edit.json" --base 1
./ce history cho-md
./ce export cho-md
```

[平台复核脚本](../scripts/check_platforms.py)展示四种实际输入。QuantumLab 报告包含 method、parser_version、properties；MDWorkbench 模拟记录包含 status 与 stages；ChemRuntime 参考结果以任务名为键；MolRegistry 种子回执保存 molecule_id 列表。receive 保留上游标记和原始文件，返回字段摘要。外部回执单独入库，将运行归于某个文献方法仍需绑定相同结构、条件和物性定义。

方法包使用中立 JSON 交换格式。QuantumLab 和 MDWorkbench 可先读取 consumer、release、engine、理论方法、步骤和缺失清单，再按各自支持的任务和输入格式映射。版本约束保留作者报告的软件版本，缺失时为 null。当前平台没有声明原生导入本项目 1.0 包的入口，五张卡的配置只用于检查和后续适配。项目无自动投产操作。

SQLite 使用事务追加修订。相同输入重试返回原版本，过期基准拒绝写入。正文和运行材料以 SHA-256 寻址。程序面向本机可信研究者，署名由操作人输入。现有材料可由人工或外部提取工具生成标准卡后导入，服务端不接收密钥；可选的桌面提取入口见下节。

## 可选的本地桌面模型接口

`./ce extract cho-md-si` 只生成含来源和指纹的调用预览。只有显式加入 `--dispatch --max-turns N` 才经现有 codex_web_client 的 document_turn 将该单份 PDF 提交给本机已配置的桌面服务。N 限制当前库累计预留的请求数，每次命令最多申请一轮。只在已授权该附件外发和账户使用时执行。

批次指纹绑定材料身份、内容、提示词和档位，SQLite 在发送前原子预留额度。已收回的同指纹请求从原回执重新校验；状态不明、未获得答复及校验失败均保留记录，重跑不会另起一轮。模型输出先按字段、来源类型和页码 Schema 校验，再与原页核对，作为候选返回。回执保存模型、响应 ID 和原始回答；费用以预留轮数记录，桌面接口未报告的金额保持未知。本次只验证本机客户端导入和隔离夹具，实际外发为零。
