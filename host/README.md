# Host · OLED 理论探索与审核

第一阶段只处理低密度脉冲后，存活布居平均能量与瞬时光子重心的初始斜率。已知材料性质、文献首创性、真实跳跃机制均不在自动证明范围内。

[运行索引](../../process/host/reverse-index.json) · [既有问题池](../../process/fomula/research/exciton-energy-statistics/questions.md) · [课题结论](../../process/fomula/research/exciton-energy-statistics/report.md) · [命令入口](discovery/__main__.py)

## 已启用的正式流程

Host 与 [fomula](../fomula/README.md) 并列。项目代码和测试由 Host 维护，数据与密钥存放在[运行目录](../../process/host/)。原命令通过相对链接兼容，两个固定 Codex 窗口从原工作区进入本项目。角色约定见 [AGENTS.md](AGENTS.md) 和[自动复盘技能](skills/host-research-control/SKILL.md)。

### 启动、查看、暂停和退出

从本目录运行。派发、补题、审核三个登录项分别每 30 秒检查一次。派发服务有请求在途时持续监控，任一题完成就检查空位并派发。每道回答单独缓存和验算，审核服务定时处理待审候选。桌面中控和补题登录项共用 planner.lock，派发独占 worker.lock，定时审核与桌面发布共用 host.lock。系统睡眠时暂停，登录并唤醒后接续。两个 Codex 窗口每两小时分别运行审核与中控，兼做原件复核。需要 macOS 用户登录、本机 Codex CLI、oMLX 和已加载模型，原件核对需要文献盘。升级后用原登录项相同的 Python 执行 install 补装 reviewer。

```sh
python3 host.py install
python3 host.py status
python3 -m discovery pause --live
python3 -m discovery resume --live
python3 -m discovery stop --live
python3 host.py uninstall
```

pause 和 stop 持久停止派发、外送和入库，已发请求允许收回。resume 恢复队列。完整撤除时先停队列，待在途任务结束再卸载登录项并在桌面暂停两个定时窗口。日常诊断可用以下命令。

```sh
python3 -m discovery inbox --live
python3 -m discovery status --live
python3 -m discovery replay 13e32ad16ab059a4c91e --live
python3 ../fomula/study.py research
python3 -m unittest discover
```

### 任务面板

[原生面板](../tools/desktop_widget/README.md)通过 [paper 配置](../paper/infrastructure/config/task_panel_projects.json)只读查询 live/queue.sqlite。顶部和菜单栏显示“网页 n，Host m”。m 只计持有 worker.lock 时的本地模型在途请求，审核、排队及已入库数量见 Host 分组。

### 调度和自调试

[本机入口](host.py) 的 audit 和 controller 对应两个固定窗口。controller 与 refill 共用补题入口，桌面 controller 另行实读原件。已安装派发登录项时，audit 完成审核后由滚动进程签领，不再争抢 worker.lock 另签手工交接。reviewer 定时审核，每轮最多两条新候选。tick 使用[滚动派发](discovery/rolling.py)，在同一事务内核对已签名依据、父任务、快照证据、任务版本和推理参数，生成并验签一次性交接后领取任务。待审、待入库或云审核缺回执只阻塞依赖它的任务。暂停时停止新派发、外送和入库。无效证据禁止用于派发。保留手工单批交接入口，手工维护时仍需等待在途和待审结清。

本地发送超时或崩溃后无法确认结果时，将该题记为 uncertain，每条预留一个通道，直到有依据完成核对。依赖题记为 waiting_local，不占待派目标。host.py status 的 local_in_flight 只计正在发送的任务，reserved_lanes 单列未知请求预留数。滚动派发和手工派发都从实时上限扣除预留数。所有通道被占用时暂停新增本地请求，无关审核和入库继续。未知请求不重复扣减启动名额，不计入质量分母，也不自动重发。核对入口见下文 pending_local。

[中控选题](discovery/planner.py)以 20 项待派任务为目标。host.py status 的 queue_target 和 queue_gap 表示目标和缺口，reserve_count 是最近一次登记的储备数量。队列目标和缺口，仅统计 queued。在本地推理、审核和入库期间均可复核储备中的题目，按缺口补到 20。储备用尽且待派不超过 18 项时，由只读 Codex 中控对新问题按价值和分支多样性排序，每次最多选 40 项。超出缺口的部分保留为储备，不计入排队，不提前派发。队列清零仅记事件，补题由定时入口执行。已签名储备保留条件和锚点，复用时重新验签。研究轴变化或旧储备缺少输入时重新筛选。同一轮只选一次。修订和反例跟进优先保留，可能短时超过目标。不因补题改变派发间隔、签名要求和热限制。

选题只复用同一证据下已验签的基准输入，驳回的主张不作为结论。从已签名的初始案例还可生成每个因素最近的变号对照，在这些新条件下扫描其他因素。仅初始案例可做这一步扩展。候选不足时，固定已验签三态输入的两端能量，在预设的内部位置改变中间能级，仅保留异号区间相对基准发生变化、且布居对照能改变判定的条件。研究结论只限给定假设。对总损失率、布居、产率或探测效率逐一考察，筛去严格异号关系不变和已覆盖的整数域。没有有价值的新条件时允许不足 20 项。问题标识、调试建议及补题前后数量写入队列事件，证据变化后旧储备失效。中控选题与独立审核按需调用，Host 不设每日调用次数上限。每次发送仍记入事件。已有储备补题不消耗新调用。两个桌面窗口的唤醒独立计费。

[整数区间推导](discovery/depth.py)要求在原组和预先指定的布居对照组中分别扫描同一变量。对照选最高能态的布居加一，若该布居是扫描变量则选次高能态，原值已达 100 时改为减一。各组内固定其余条件。输出两条精确基准斜率、两组严格异号区间、区间交集和首个判定不同的合法整数。不存在差异时返回 null 并论证。成对展开与矩公式分别逐点复核，独立审核检查推导和反例。只有两组给定条件内的判断可据此成立。旧回执按原有条件重放，调参样本归入开发集。

[容量控制](discovery/capacity.py) 对正式任务取 oMLX 配置与 4 路的较小值。Stats 的 Tg、Tp 和 TC 取最高读数。系统内存余量优先读 kern.memorystatus_level，不可用时回退 memory_pressure -Q。批前达到 100°C、系统内存余量不足 12% 或读数缺失时暂缓派发。批内约每秒检查，触发上述任一条件时只断开本批最后一路仍在等待响应的连接。复测仍触发才继续逐路减，直至零路。读数恢复就保留剩余请求，发生资源减路后等剩余请求结束并冷却再接新题。100°C 是采样触发线，瞬时读数可能越过。系统温控保持原样。

host.py status 的 limits 给出当前策略，sensors 列出实时读数、采样时间和缺测原因。capacity_blocked、capacity_restored 标记停派与恢复。resource_step 记录触发原因、读数和从发送开始经过的秒数，收到完整回执仍正常验证。被主动中断且未收到完整响应的任务记作 resource_stopped，保留输入，不自动重发，排除在质量分母之外。其他通信中断仍需核对。每个通道两次启动至少相隔 30 秒，正常长题返回即可补位。next_local_time 表示全局退避的最早结束时间。通道限速、原件复核和实时资源条件仍需单独检查。上批有资源保护中止时，收齐后至少休息 60 秒且温度低于 90°C 才能重新派发，下一批上限比上批少一路，最低一路。内存余量不足 20% 时最多两路。上一批出现明确未受理的错误或质量低于 50% 时下一批上限再按上批宽度减一，最低一路。上批正常完成且质量允许时，温度低于 90°C 可直接恢复 4 路，仍达 90°C 时每批最多恢复一路。

### 睡眠

在[任务面板](../tools/desktop_widget/desktop_widget/TaskPanel.swift)选择 Host → 睡眠。仅切换散热设置，保留任务和签名流程。两台风扇的默认睡眠目标为 1700 转/分，为 2000 转/分上限留出波动余量，原本更低的手动目标保持不变。切换会短暂重启 Stats，仅读写风扇模式、转速及保存转速开关。实际转速稳定两次后确认。系统保护、启停瞬态和用户另行修改可能使实测转速超过上限。关闭睡眠恢复之前的设置。每天按上海时间 02:00 自动开启，沿用下一个中午 12:00 自动关闭。开启时段内唤醒会补开，当天手动关闭后，下一次自动开启为次日 02:00。登录项在加载和两个日历时刻检查，成功后退出，失败时由 launchd 按 60 秒节流重试。Mac 睡眠或关机错过中午时，在唤醒或重新登录后补办。面板显示本次截止时间。

[睡眠控制](sleep_mode.py)支持 `python3 sleep_mode.py status`、`on`、`off`。本机需要已运行的 Stats、已启用的风扇控制服务和 Swift。切换记录在 live/sleep.json，恢复成功后移除。面板关闭后仍生效。睡眠时 Host 从 90°C 开始逐路减载，正常模式仍为 100°C。实际风扇控制由 Stats 自身完成，Codex 窗口不需要保持活跃。

### 本地模型与独立审核参数

[本地请求](discovery/local.py)使用 Qwen4-35B-A3B-oQ6e-mtp 的 xhigh 档。思考预算 32768 token，总输出上限含思考为 40960 token，上轮截断时可增至 45056。该模型在 oMLX 中的上下文设置为 65536，发送前核实服务端有效值。优先缩短任务历史，空间不足时不提交。模型可提前结束或返回无发现。采样温度 0.35、Top-p 0.95、Top-k 20、Min-p 0、重复惩罚 1、出现与频率惩罚均为 0。请求超时为 1200 秒。实际思考量和耗时取自 oMLX 的 usage。tuning 单独记录 thinking_budget_hits，只有结束原因 length 计入 truncated 并触发输出余量调整。

状态命令的 local_profile 给出派发参数。交接签名绑定请求配置和布居对照，配置变化由审核端重签。中控选题和独立审核通过 [Codex CLI](discovery/review.py) 调用 gpt-6.2-astra，思考档位为 high。每批依据温度、内存与独立裁决调整派发数，复盘写入 tuning 事件。日志保存在 live/queue.sqlite。

### 隔离并发测试

明确要求测试 2 路和 4 路时运行 `python3 -m discovery.benchmark`。该入口与后台共用 worker.lock 和 host.lock，运行期间后台暂缓派发。四道固定的初始斜率计算题先分两批，再一次派完。复用 Host 的请求参数，通过 oMLX 的 generating 实测并发，按成对展开独立核对分数。仅当服务空闲、没有本地待核对请求、最高读数低于 70°C 且内存余量至少 20% 时启动。测试时达到 90°C、内存余量不足 12%、传感器失效或用户暂停时，断开本次测试请求，不提高正式并发。前一批中断时停止后续批次。运行记录保存在[隔离开发集](../../process/host/calibration/benchmarks/)，中断时未返回的用量和正确率均视为未知。短题结果无法代表长时间双组推导的持续负载。

后台以签名缓存复用图谱摘录，核对快照版本、压缩内容摘要和查询代码指纹。原件校验记录绑定文件身份、大小和修改时间，后台命中不续期。原件元数据变化时重新读取并校验。文献盘访问受限时，后台核对当前已发布快照、原式及课题版本和三小时内的本机签名原件校验记录。每次桌面审核和中控接续均直接复核外接盘原件。缺少有效记录则等待桌面复核。正式入库另须当场读原件核验。

登录项已安装时，桌面 audit 或 controller 入口在未暂停时检查原件核对进程，进程缺失时启动一份。该进程每 5 秒检查快照版本和签名校验记录，即使没有待入库结果，快照切换、校验记录缺失、签名失效或距上次核验满两小时也会重新读取原件。读取失败时保留原有校验期限，30 秒后重试。该进程同时查找已签名待入库结果，取得同一调度锁和审核锁后当场核对原件、回执和版本。只发布已有批准的结果，不请求模型、不作裁决。成功后唤醒派发登录项。暂停时不处理，卸载登录项后退出。桌面退出或重启后，下一次桌面审核或中控调用可重新启动该进程。host.py status 中 originals_running 表示进程持锁，originals_ready 表示成功读取原件，originals_blocked 表示原件或发布检查受阻。签名仅提供同一账户内的防误写保护。

正式审核只外发所引用的必要公式和变量、定位、候选、既有结论摘要、验算及版本标识。未批准的内容不进入研究图谱。发布以签名、内容及证据为准。已签名但未发布时自动接续，每个候选有独立审核锁。host.py status 的 reviewing 列出在审任务，unconfirmed_reviews 列出中断后仍缺回执的任务。两者都从自动送审中排除。自动化按上海日期补发上一日最终报告至 `~/ai/`，原件见 [正式日报目录](../../process/host/live/reports/)。[自动化集成测试](host_tests/test_discovery_cycle.py)覆盖并发、暂停、审批中断、开放问题、自动发布、撤销和对照。

启用验收手动触发两轮正式派发，四次真实生成均被验算推翻，其中一项重复。一次真实 Codex CLI 独立驳回递增探测效率的三态实例，斜率为 0、20000/49 meV/µs，未形成严格异号。其余结果按队列继续处理。首条通过并自动发布的路径仅在隔离测试中验收，不承诺一定产生可入库的结果。

## 2026-12-11 审计与试点（正式启用前）

源码在本仓库。运行目录是 [process/fomula](../../process/fomula/)，其中激子课题通过相对符号链接指向 [reasoning 研究记录](../../process/reasoning/research/exciton-energy-statistics/)。已检查 questions、report、checks、protocol、decision、literature、verification、运行索引和现行科研流程。旧批次按小时交接 CLI 研究任务，未接管该批次或上游转录队列。

- [build.py](../fomula/build.py) 按逐篇导出构建不可变 JSON 快照，[atlas_release.py](../fomula/atlas_release.py) 同步发布页面和索引。试点快照为 `348eba624b9bf9d19f3bfff47787e2405700e65396044832a438108b59d31a16`，含 2,754 份导出、10,506 条原式、3 个项目模型、10,374 个组、35 个知识点和 36 条路线。研究索引在试点前登记 69 个课题目录。已检查图谱结构、三张引理卡的选题和四个派生回执的可用状态，未逐篇重新审核转录。
- [trust.py](../fomula/trust.py) 与 [inference_graph.py](../fomula/inference_graph.py) 分开处理词面线索和执行前提。快照有 11 份物理签名，执行层有 8 条原式，激子词面查询未命中执行层。激子路线 4 步、6 个来源均可定位。当前用 discovery 检索 Jankus 论文 `30ae3dfe-446c-4869-91b4-c932d3ac25d0` 的 /27（PDF 48 页 3.16）、/44 和 /46（109 页 7.7、7.8），核对邻式和页码。这三式未经原页绑定复核，仅作线索。忽略二次损失和态间转移、按态加和及光子计数均写为模型假设，不假定热平衡。每次取数检查压缩快照内容、逐篇导出和 PDF 的 SHA-256。
- 既有基线包括有限寿命混合界、选择性消失界、热化谱峰序和四位点反例。从 [原验证器](../reasoning/theory_lab/exciton_energy_statistics.py) 复算存活率 0.8 时的高斯选择界 0.3499524 个标准差和光谱峰序。新问题取 Q2 和 Q7 的交叉部分。没有把峰位当光子能量重心。
- [首轮日报](../../process/host/pilot/reports/fomula-pilot-2026-12-11.md)记录两次真实生成。v1 输出截断，v2 断言两态斜率异号。两项精确结果均负，模拟驳回。该分支停止，没有新引理。可用下方 replay 回查。四个不同条件的任务仍在队列中。
- [校准回执](../../process/host/calibration/receipt.json)仅供验收。三态人工例在初始时刻为 −100/3、75/8 meV/µs。独立差分分别约 −33.333722、9.374742。模拟导入一个研究节点与三条原式边，双向查验、重复导入、撤销后均为零。拒绝从构造推出真实材料迁移。下轮可改变探测效率，有限谱宽和态间转移需另建响应模型。
- 早期隔离试点使用测试替身检查 CLI 参数与输出协议。正式阶段采用上文的登录项及独立审批。测试覆盖断点恢复和日报跨日交付函数，未做跨日常驻或真机休眠压力测试。

## 试点控制

在本仓库运行，使用 Python 3.9 以上和系统时区数据库，无新增运行依赖。本机 oMLX 地址固定为 `http://127.0.0.1:8000/v1`。凭据优先读 OMLX_API_KEY，其次读取该用户的 oMLX 本地设置。不通过代理、重定向或其他生成服务。启动时保持 oMLX 未配置可用的外接工具。

```sh
python3 -m discovery probe
python3 -m discovery status
python3 -m discovery replay 65108ad6f75e7c55e4a7
python3 -m discovery calibrate
python3 -m discovery report 2026-12-11
python3 -m unittest discover
```

默认使用隔离区 pilot，已暂停。calibrate 使用独立 calibration 空间，重复运行读取已保存回执。单步用 resume 再 once。持续运行时用另一终端控制，所有命令都在同一仓库目录执行。

```sh
python3 -m discovery resume
python3 -m discovery serve --interval 900
```

```sh
python3 -m discovery pause
python3 -m discovery status
python3 -m discovery resume
python3 -m discovery stop
```

pause 阻止新派发。stop 同时请求当前进程退出，已发送请求先收回，Ctrl+C 或 SIGTERM 也可正常退出。停止后先 resume 再启动 serve。默认每 900 秒最多派一题，待审 20 条暂停生成，试点最多累计 10 次发送尝试。任务耗尽后休眠。跨上海日期时生成上一日最终报告并复制到 `~/ai/`，进程重启后按 last-day 补齐，保留已有不同内容。手动 report 只刷新本地日报。

## 审批和发布

`review` 默认仅显示最多五份待审包。模拟命令需要一个实际待审 ID，已裁决的 ID 不可重审。以下示例中的 ID 用当前队列返回值替换。

```sh
python3 -m discovery review
python3 -m discovery review ID --mock reject --reason '写明反例' --next '补充条件'
python3 -m discovery review ID --mock approve --layer derived --reason '仅限已核实实例' --next '检查响应'
python3 -m discovery import ID
python3 -m discovery import ID --apply
python3 -m discovery graph
python3 -m discovery graph 原式ID
python3 -m discovery rollback ID
python3 -m discovery rollback ID --apply
```

模拟裁决不能进入 live。revise 派发最小修订任务，reject 留下反例或重复原因，cannot_evaluate 记录缺口挂起。approve 需要选层，derived 只可接收已证明的结构化模型命题，open 仅保留问题。被推翻和材料外推均不准导入。预览不改图，写入和撤销分别需要 --apply。撤销会比对回执、节点和双向边，修改过的记录保留待核对。

正式自动化已按上文启用。下列命令仅供暂停定时任务后的手动维护。live 的 pause、resume、stop、status、report、replay 也都要加 --live。单独使用 import 和 rollback 时默认预览。handoff 只供审核完成后恢复交接，不会重新审核。正式队列关闭 once 和 serve 直派入口。

```sh
python3 -m discovery handoff --live
python3 -m discovery review --live
python3 -m discovery review ID --live --allow-cloud
python3 -m discovery import ID --live
python3 -m discovery import ID --live --apply
python3 ../fomula/study.py research
python3 ../fomula/study.py research 原式ID
python3 ../fomula/study.py research 节点ID
python3 -m discovery rollback ID --live --apply
```

首次外发前确认项目数据策略和预览内容。只有显式 --allow-cloud 才调用 Codex，省略 ID 最多处理五条。若要定时审核，使用同一 CLI 入口且仅在该数据范围获准后调度。不要同时开启两套审批调度。输入含命题、必要原式、变量、旧结论摘要、验证结果与哈希，不包含整库或 PDF。Codex 以临时目录、只读沙箱、禁用 shell 和插件、结构化输出运行。返回值由外层校验并签署，不接受生成端提供的裁决。

## 证据和故障处理

- 本地请求未知时保留现场并等待核对。查看 `python3 host.py status` 的 pending_local 获取任务号、发送事件和输入指纹。仅当人工核实该次请求已结束且没有可用回执，才执行 `python3 -m discovery reconcile ID --live --no-receipt-event ROWID --reason '核对依据'`。ROWID 取 send_event。结案状态为 no_receipt，保留发送记录和输入，不重投、不作为成果。仍在运行或结果尚未核实时不可结案。
- version_holds 显示验算器或审核规则版本不匹配的记录。原回执和图谱保留，暂停复用、派生和入库，依赖题记为 waiting_version。恢复原版本并通过复算验签后可以解除，使用新版本仍需重审。已撤销或无法判定的依赖题记为 blocked_dependency。两类等待都不占待派目标。签名伪造仍拒绝通过。
- failures 按角色和错误类型累计次数及首次、最近时间。host_error 在第 1、2、4、8 等次记录摘要，次数从启用统计后开始。审核锁文件只作互斥和在审进程标记，状态查询不占锁。

- 中控选题返回无效结构时记为 `planner_invalid`，本轮不再发送。超时或非零退出保留原发送记录，相同批次或相同输入不自动重发，其他批次的新输入仍可选题。`python3 host.py status` 的 `pending_plans` 列出尚无结果的选题，包括在途请求。仅在核对日志和摘要确认未发送后，使用 `python3 -m discovery reconcile ID --live --planner-event ROWID --not-sent --reason '核对依据'`，其中 ID 和 ROWID 分别取该记录的 `id` 和 `send_event`。核对命令与选题共用互斥锁。
- 签名缓存仅替代暂时无权读取的文献原件。快照索引、图谱或课题基线无法读取时，等待恢复访问。

- [队列](discovery/queue.py) 使用文件锁和 SQLite 即时事务。任务按证据、分支和父版本识别，最多两轮无增量。轮换平坦探测、递增响应、可变产率、两态和等速退化问题。平坦探测下若有异号见证，自动生成固定 E、k、n、q 仅改变 D 的对照。候选按尺度、能量平移等价去重，并提示相近文字。队列耗尽不会无限重问。改变来源或问题池后重取证据，相关旧审批失效。
- [数学验证](discovery/physics.py) 仅接收有界正整数数组和固定单位，禁止求值模型表达式。成对展开和独立归一化矩均用精确分数。短时差分用于对照。全称判断使用固定种子找反例，在两态或等速条件下可作一般证明，其余有限搜索无反例仍是待验证。自由文字和完整推导由审批者核对。研究层只写结构化命题和证据。study.py research 查询叠加图，snapshot_matches 标明是否为同一快照。未扩充网页、文献原式、教学路线或可执行物理签名。
- [本地客户端](discovery/local.py) 只发送冻结的 JSON 上下文并接收文本。生成模型无文件、命令、签发或入库接口。可信控制程序维护 queue.sqlite、reviews.sqlite、research.sqlite 和本机私钥 review.key。HMAC 绑定版本、提示输入、原始回执、候选、证据和审核规则。同一 macOS 账户下的恶意进程仍可能访问密钥和数据库，需要更强隔离时用独立系统账户运行 oMLX。不要复制密钥给生成端。
- 预检失败和明确未受理请求退避 30 秒至 1 小时，同时遵守派发间隔。重启时回收未发送任务，已缓存回答直接复核，发送结果未知记 uncertain。核对服务日志和输入指纹，只有证据确认未发送时使用 `python3 -m discovery reconcile ID --not-sent --reason '核对依据'`。云审批中断同样需核对并加 --live。不能确认时保留原事件和缓存答案。用户明确授权单次重试时，核对该任务最近一次 codex_sent 的 events.rowid 及输入摘要，再执行 `python3 -m discovery review ID --live --allow-cloud --retry-event ROWID --reason "授权依据"`。重试与常规审核可同时进行。同一发送记录只接受一次重试，正式签名与入库规则照常执行。原式版本漂移、验算器变更或回执校验失败时停止导入，须核对来源并重审。
- [审批与导入](discovery/review.py) 的节点和边用同一事务写入。研究库、队列、审批和密钥一起做离线备份，恢复前停止进程，恢复后先 replay 再预览。原始快照和研究基线副本保存在各隔离区的 copies 内。报告按 [日报实现](discovery/report.py) 汇总，测试见 [test_discovery.py](host_tests/test_discovery.py)。
