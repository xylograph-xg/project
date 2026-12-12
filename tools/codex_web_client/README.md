# Codex Web GPT 的 Python 客户端

工具编号为 `codex_web_client`，维护方为 paper，采用唯一源码引用。版本 1.3.0+proprobe.2 提供持久提交、默认串行和定向并行派发、原回执查询和可选结果核对。[权威使用说明](codex_web_client/README.md)　[接口清单](codex_web_client/interface.json)

在 macOS 使用 Python 3.9+，运行时只依赖标准库。实际网页任务由 PATH 中的 Codex CLI 和已登录、Full 模式且已接入 Codex Native2 的桌面应用执行。默认本机端口 17841，可设置状态目录、端口、超时。状态目录由当前用户独占。

```sh
python3 -m pip install codex_web_client
python3 -m codex_web_client status
python3 -m codex_web_client submit probe-001 --prompt 'Return exactly OK' --expected OK
python3 -m codex_web_client work --once
python3 -m codex_web_client get probe-001
```

Python 使用 `from codex_web_client.api import Client`。重复编号与相同参数返回原回执。默认工作进程串行。待复核后的新派发跨重启冷却 30 秒，连续故障最长延至 300 秒。空队列返回 idle，服务离线返回 unavailable 并保留队列，证据缺失的请求进入 review。常驻循环由调用者显式运行。输入和证据保存于本机，派发会在真实网页产生任务。

2026-11-27 实测桌面 6.2.0。核对了随机文件读取和 JSON 预期字段，实测错误字段被保留待复核。12 项离线回归通过，覆盖短时单机运行，未做全天耐久测试。上游为 MIT 许可证，本包通过正常客户端入口调用。[上游源码](https://github.com/miuuyy/codex-chatgpt-web/tree/232cddd)

OLED 客户端逐批传递冻结图页并指定任务编号，`before_send` 在实际发送前检查账户、原文、临时聊天和暂停状态。

受保护的分档派发使用 pro_first=True。allow_pro=False 只在 GPT-6.2 Sol Extra High、High 中按额度选择；allow_pro=True 保留 GPT-6 Pro 优先。明确未发送的模型专属额度错误允许原批继续，其他不确定提交存入复核。
App 返回明确的账户或附件额度错误时，整个公式 App 队列至少冷却 15 分钟，保留原批回执。

OLED 公式队列在同一 App 所有者下使用五个并行位置。run_once(key=..., before_send=..., pro_first=True, parallel_slot=0..4) 分别锁定批号和位置，默认串行工作进程与并行模式互斥。各批独立收取，所有者依次发布单篇结果，并在空位补入待办。实际 App 活动数读取 /healthz 的 active_browser_turns。


受保护的并行请求遇到明确的 HTTP 400 会话检查占用，且没有任务执行进展时，原批按已确认失败进入队尾。本位置冷却 30 秒，累计三次升至 300 秒，本位置成功后清零。账户额度和其他不确定失败继续使用共享退避。

[手选制卡](../../paper/manual_cards/README.md)调用 Client.document_turn，通过本机 Responses 接口提交单个原生 PDF 或全文综合提示词，支持独立 Pro、Sol Extra High 及 Sol High，成功回执记录模型和请求档位。每轮带有手选文献标记，桌面端对正文、补件和纯文本综合均允许 30 分钟无新进展，公式为 10 分钟。接收端需公布 pdf_attachments 能力。返回原始回答或模型选择前的额度提示，发送不明的请求由调用方保留待核对。

macOS 桌面端渐进退出时，排队的请求等下次启动。客户端以进程锁覆盖整次 Codex 执行，已接任务的后续回合可以完成。

探测收到完整回答但缺少成功命令时，解除对话冷却，保留该批复核状态和常规失败退避。

Client.retry_guarded(key, updated=..., rejected_sha256=...) 仅供获授权的所有者按原版本重开有明确失败证据的受保护请求。已执行但下游拒收的回答还须匹配 SHA-256。保留 retry_history 与各次 attempt 目录，重投继续使用受保护的 pro_first 派发。普通 submit 和 work 不自动重发。

OLED 已有尝试的并行页图任务要求先用本地命令读取 layouts.json。保留原请求，在尝试目录 execution-instruction.json 另存执行提示与本次实际输入 SHA-256，继续核验成功命令和回执。
