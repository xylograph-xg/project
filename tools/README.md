# 可复用工具目录

这里统一登记从现有项目提取的工具，供后续项目查找、接入和维护。当前采用**源码引用模式**：工具的唯一维护位置仍在原项目，本目录保存工具清单、调用说明、源码指纹和接入规范。

首次整理：2026-09-18。本目录没有复制工具实现，也没有统一运行服务；`registry.json` 是登记表，不会自动安装、导入或同步代码。仅把本目录加入 `PYTHONPATH` 不能导入已登记工具。

## 已有工具

| 工具 ID | 能力 | 调用方式 | 源码位置 | 接入说明 |
| --- | --- | --- | --- | --- |
| `literature_explorer` | 按研究主题跨 OpenAlex / Semantic Scholar 发现文献、去重排序、人工筛选后引文扩展 | Python、CLI | `../paper/fetch/crawler/literature_explorer` | [调用说明](tools/literature_explorer/README.md) |
| `codex_desktop_chat` | 原生 Codex App Chat 文本提问，多窗口生成并行、完整收取 | Python、JSON CLI | `../paper/codex_desktop_chat` | [调用说明](tools/codex_desktop_chat/README.md) |
| `codex_web_client` | Codex Web GPT 持久队列、MCP 执行与结果验收 | Python、CLI | `../paper/codex_web_client` | [调用说明](tools/codex_web_client/README.md) |

## 后续项目怎么用

**只需复制 [all 文件夹](all/README.md) 到新项目根目录，再在新项目执行一次：**

```bash
python3 all/setup.py
```

它会保留项目已有规则，加入根目录 AGENTS.md 联动块，创建或保留 tool-dependencies.json，并登记到中央 projects.json。仅复制文件不会执行安装，首次需要上述一步；之后全局更新会同步公共规则。

开发时先查上表和 [registry.json](registry.json)，按工具卡配置环境、通过项目适配层调用并验证。实际导出/使用关系填写到项目 tool-dependencies.json，不能把模板示例当成已接入。全局命令根据这些声明维护 owner_project/consumers。

完整流程：[跨项目接入与联动](docs/跨项目接入与联动.md)。新增/修改工具前阅读：[工具新增与维护规范](docs/工具新增与维护规范.md)。

从 GitHub clone 的公开仓库要作为新工具接入时，可把 [生成 GitHub 工具接入命令的提示词](templates/让ChatGPT生成GitHub工具接入命令的提示词.md) 发给 ChatGPT；不需要上传本机 tools 文件。ChatGPT 审核指定 commit 后生成一个针对该仓库的可下载 `.command`；脚本在本机运行时验证当前 tools schema，按 Markdown 唯一标记/明确标题插入内容、按 JSON 主键合并登记，再执行全局检查。该文件不能通用于未经审核的新 commit；私有或未推送源码仍需提供给 ChatGPT。

## 已落地的双向链接

目前登记四个项目入口：`article`、`crawler`、`read` 和 `paper`，都位于 paper 工作区。各入口的规则与依赖清单见[双向联动状态](docs/双向联动状态.md)。

## 全局检查与更新

Mac 可直接运行或双击根目录 [全局更新.command](全局更新.command)，默认检查并同步所有已登记项目。从任意工作目录运行：

```bash
../tools/全局更新.command
```

只检查是否有变化、不写文件：

```bash
../tools/全局更新.command check
```

等价的跨平台 Python 入口是 `python3 ../tools/scripts/sync_tools.py update` 或 `check`；Windows 另提供 [全局更新.cmd](全局更新.cmd)，需安装 Python 并调整本机项目路径（本次未在 Windows 验证）。

自动更新范围：各项目 all 公共规则、AGENTS 受管理块、依赖中的当前源码指纹、工具反向登记、三份接口结构快照和 [全局更新报告](updates/latest.md)。新项目会纳入同一流程。源码、工具卡中的业务解释和适配代码仍需开发者审查修改。

**all/RULES.md 已要求：修改接口后必须运行全局 update。** 遇到源码变化，报告保留待审查状态；开发者核对实现、说明与使用方后，用 `accept --tool <id> --note "核对依据"` 登记工具审查，用 `acknowledge --project <项目名> --tool <id> --note "适配核对"` 登记使用方静态核对。完整命令见 [all 使用说明](all/README.md)。普通 update 不会悄悄更新已审查基线或验收日期。

结束前还需运行原有只读检查：

```bash
python3 ../tools/scripts/check_links.py
```

该只读命令检查源码漂移、漏登记文件、双向关系和路径；全局 check 还检查公共规则与派生文件是否需要同步。命令退出码：0 无待办，1 需更新/审查，2 配置/冲突/权限错误。


公开版包含工具说明、源代码和对应的接口索引。
