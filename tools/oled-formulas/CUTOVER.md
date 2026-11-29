# OLED App 所有者切换与回滚

操作人在原登录用户的 macOS GUI 会话分段执行。每段核对输出再继续。线上服务使用项目源码和原 web 解释器。四份暂停记录、原卷、Codex Web GPT 账户、客户端状态目录及运行用户必须与旧服务一致。操作者负责联合版本的代码部署。

## 1. 核对旧版并保留回滚入口

在同一 shell 中，先将 `PAPER_CUTOVER_CANDIDATE` 设置为本次已验证候选的绝对路径，目录下须并列包含 `paper` 和 `tools`。

```sh
set -eu
candidate=${PAPER_CUTOVER_CANDIDATE:?请指定包含 paper 和 tools 的候选根目录}
case "$candidate" in /*) ;; *) echo '候选目录须为绝对路径' >&2; exit 1 ;; esac
test -x "$candidate/paper/infrastructure/oled-formulas.command"
paper_root=${PAPER_CUTOVER_TARGET:-"$HOME/project/paper"}
tools_root="$(dirname "$paper_root")/tools"
gui="gui/$(id -u)"
old=local.paper.web-cards
new=local.paper.oled-formulas
agents="$HOME/Library/LaunchAgents"
cfg="$paper_root/infrastructure/config/first_round.json"
python_web="$paper_root/infrastructure/environments/web/bin/python"
staged() { PAPER_FORMULA_PYTHON="$python_web" "$candidate/paper/infrastructure/oled-formulas.command" "$@" --config "$cfg"; }
app() { "$paper_root/infrastructure/oled-formulas.command" "$@"; }

launchctl print "$gui/$old"
staged status
```

记下 `legacy_enabled`、`pauses_match`、材料目录、最近队列批次及观测时间。若有既有用户暂停，交接后保持暂停。现场需要核对结果时，查同批次的 `app-job.json` 和原客户端任务键。历史观测的批次数不能用作排空证明。

代码部署前留存当前联合版本的可恢复副本，包括旧卡服务、配置、Python 包及命令。下列命令复制本机现用的相关受控文件，保留工作树字节及符号链接。请核对额外的本地定制代码和已有改动并随相应版本保存。版本副本置于本机私有目录。运行中的数据库、回答与账户目录继续原位使用。

```sh
umask 077
mkdir -p "$HOME/process/paper"
rollback=$(mktemp -d "$HOME/process/paper/formula-cutover-code.XXXXXXXX")
printf '%s\n' "$rollback"
cp -p "$agents/$old.plist" "$rollback/"
(cd "$paper_root" && git ls-files -z -- ':!reports/**' ':!audit_reports/**' | tar -cf "$rollback/paper.tar" --null -T -)
(cd "$tools_root" && git ls-files -z -- oled-formulas codex_web_client codex_desktop_chat read desktop_widget paper_workbench literature_explorer | tar -cf "$rollback/tools.tar" --null -T -)
tar -tf "$rollback/paper.tar" | rg '^cards/web_card_service.py$'
tar -tf "$rollback/tools.tar" | rg '^oled-formulas/oled_formulas/formula_only.py$'
staged status > "$rollback/before.json"
```

## 2. 先停领取，等待旧 App 回合排空

```sh
staged pause
staged check-legacy-drained
```

遇到“锁仍在使用”时，已在途的客户端操作仍可能写原回执。稍后重复第二条命令，直到成功。暂停只写公式控制文件，四份旧任务暂停证据保留原字节。保持旧任务面板停用，避免另一操作人在交接时启动任务。

```sh
launchctl disable "$gui/$old"
launchctl bootout "$gui/$old"
launchctl print-disabled "$gui"
staged adopt
```

旧服务已经卸载时可直接继续到 `adopt`。它验证旧标签已禁用、已卸载、旧服务锁和 T3 客户端 worker 锁均已释放、原 App 路由和四项暂停哈希匹配、原队列和客户端账本存在；取得专属锁后才登记接管。成功输出应为 `adopted=true`、`requested=false`、`legacy_enabled=false`。重复接管须与已登记数据库身份吻合。中断后从 `status`、`launchctl print-disabled` 和标签装载状态判定已完成步骤。

## 3. 安装联合源码与服务模板

部署经过验收的联合源码，保留同一 `infrastructure/data`、原挂载路径和原 web 环境。离线发行包的安装位置见[工具说明](README.md)。此服务从源码启动。核对实际路径和原来源后，在生产源码路径执行以下命令。模板通过 plist 解析器替换路径，避免 shell/XML 转义造成破损。

```sh
app status
test -x "$paper_root/infrastructure/oled-formulas.command"
test -x "$python_web"
test -d "$paper_root/infrastructure/data/logs"
"$python_web" -BS - "$paper_root" "$agents/$new.plist" <<'PY'
from pathlib import Path
import plistlib, sys
root, destination = map(Path, sys.argv[1:])
with (root/'infrastructure/local.paper.oled-formulas.plist.in').open('rb') as f:
    plist = plistlib.load(f)
for key in ('StandardErrorPath','StandardOutPath'):
    plist[key] = plist[key].replace('__PAPER_ROOT__',str(root))
plist['ProgramArguments'][0] = str(root/'infrastructure/oled-formulas.command')
content = plistlib.dumps(plist)
if destination.exists():
    assert destination.read_bytes() == content, '现有同名服务不同，先核对'
else:
    with destination.open('xb') as f:
        f.write(content)
PY
plutil -lint "$agents/$new.plist"
launchctl enable "$gui/$new"
launchctl bootstrap "$gui" "$agents/$new.plist"
launchctl print "$gui/$new"
app status
```

待 `state=paused`，比对专属 owner 的 PID 与 launchd PID。控制文件仍使用原 `folder`、`pause_hashes` 和 `owner_revision`。仅在本次确实要恢复公式时执行下一段。

```sh
app start
app status
```

`start` 在 owner 在线时才接受，并保留同次启动的 epoch。服务每两秒检查意图。核对 `requested=true`、`state=running` 或 `finished`。查 `last_queue_observation.time/pid` 与批次号，再核对原回执键、发布结果。原 `review`、历史网页在途和未知提交按原归属留存。完成数以原队列和按篇结果为准。原 App 客户端将缺退出凭据的 `sending` 移至 `review`；有完整原回执时沿原键收取。常规暂停使用 `app pause`，排空可用 `app check-app-drained` 核对。

## 4. 回滚到旧 LaunchAgent

```sh
app pause
app check-app-drained
```

若返回“尚未排空”，等该命令成功再继续。新服务离线时另查 `last_observation`、原账本和最后批次，核对意外退出留下的子进程及回执。遇到任何提交边界未知，保留原键和状态。回滚沿用切换后积累的队列、冻结包、客户端数据库和回答。

```sh
launchctl disable "$gui/$new"
launchctl bootout "$gui/$new"
app release
```

核对 `adopted=false`、`requested=false`、`legacy_enabled=false` 和无专属 PID；原客户端 worker 锁仍被子进程占用时，交回会被拒绝。已卸载时跳过重复的 bootout。恢复本次联合发布改动的原源码、原配置和原 plist。下列命令适用于专门的维护窗口，先用 `tar -tf` 核对两份清单；有部署后并发代码改动时先合并受影响文件，再启旧服务。若发布时将旧符号链接改成了实际目录，先将新增目录移至本次发布存放位置，再还原链接。

```sh
tar -tf "$rollback/paper.tar" >/dev/null
tar -tf "$rollback/tools.tar" >/dev/null
tar -xf "$rollback/paper.tar" -C "$paper_root"
tar -xf "$rollback/tools.tar" -C "$tools_root"
cp -p "$rollback/$old.plist" "$agents/$old.plist"
plutil -lint "$agents/$old.plist"
staged status
```

确认四项暂停匹配、双开关为假，再装载原服务。原公式暂停时停在这一步。只有操作者明确恢复旧公式时，执行最后的旧版 `start`。

```sh
launchctl enable "$gui/$old"
launchctl bootstrap "$gui" "$agents/$old.plist"
launchctl print "$gui/$old"
(cd "$paper_root" && PYTHONPATH="$paper_root/infrastructure:$paper_root" "$python_web" -B -m oled_formulas start)
```

原版控制读取 `enabled`；回滚恢复的旧版会忽略专属字段。复核原 owner PID、同一批次的原任务键和原上传日志。任何一处身份不符均停在暂停状态查证。后续再接管从步骤 1 开始。
