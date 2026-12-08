"""Observe Codex Web GPT task tabs using its local launcher register and events."""
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


LOG_TAIL = 1024 * 1024
FRESH_SECONDS = 60
STAGES = {'browser_page': '打开任务页', 'new_chat_preparation': '准备临时聊天',
          'effort_selection': '设置模型强度', 'prompt_attachment': '准备提示',
          'file_attachment': '上传附件中', 'send': '发送中'}
CHECKPOINTS = {'file-attachment-complete': '附件已就绪，等待发送', 'send-ready': '等待发送',
               'send-accepted': '已发送，等待回答', 'response-visible': '回答已出现，读取中',
               'response-stalled-60s': '等待回答',
               'turn-completed': '已提取最终回答'}
ISSUES = {'tab_renderer_gone': '页面进程已退出', 'tab_navigation_failed': '页面导航失败',
          'turn_authentication_blocked': '等待登录', 'tab_unresponsive': '页面无响应',
          'orphan_turn_expired': '任务心跳超时'}
REMOVED = {'tab_closed', 'tab_closed_externally', 'tab_released', 'retained_tab_expired',
           'failed_tab_expired', 'manual_orphan_turn_reaped'}
PHASE = re.compile(r'browser turn ([\w-]+) stage=(\w+) started$')
CHECK = re.compile(r'browser diagnostic trace=([\w-]+) checkpoint=\d+-([\w-]+) ')
GENERATING = re.compile(r'browser turn ([\w-]+) submission accepted evidence=generation_running$')
BROKER = re.compile(r'broker trace=([\w-]+) (queued|delivered|completed) call=([\w-]+)\b')


class LogCursor:
    """Read complete new lines; rebuild from the bounded tail on rotation or truncation."""
    def __init__(self):
        self.file_id = None
        self.offset = 0
        self.partial = b''

    def read(self, path):
        try:
            with path.open('rb') as stream:
                stat = os.fstat(stream.fileno())
                identity = (stat.st_dev, stat.st_ino)
                size = stat.st_size
                reset = identity != self.file_id or not 0 <= size - self.offset <= LOG_TAIL
                start = max(0, size - LOG_TAIL) if reset else self.offset
                stream.seek(start)
                data = stream.read(size - start)
        except FileNotFoundError:
            reset = self.file_id is not None
            self.__init__()
            return b'', reset
        self.file_id, self.offset = identity, start + len(data)
        if not data and not reset:
            return b'', False
        if reset:
            self.partial = b''
            if start:
                data = data.partition(b'\n')[2]
            elif len(data) < LOG_TAIL:
                try:
                    with path.with_suffix('.jsonl.1').open('rb') as previous:
                        end = previous.seek(0, 2)
                        pos = max(0, end - (LOG_TAIL - len(data)))
                        previous.seek(pos)
                        prefix = previous.read(end - pos)
                    if pos:
                        prefix = prefix.partition(b'\n')[2]
                    data = prefix.rpartition(b'\n')[0] + b'\n' + data
                except FileNotFoundError:
                    pass
        complete, _, self.partial = (self.partial + data).rpartition(b'\n')
        return complete, reset


def log_records(block):
    for line in block.splitlines():
        try:
            value = json.loads(line)
        except (UnicodeDecodeError, ValueError):
            continue
        if isinstance(value, dict):
            yield value


def log_tail(path):
    block, _ = LogCursor().read(path)
    return log_records(block)


def observed_tabs(events, launched, now, *, tabs=None):
    if tabs is None:
        tabs = {}
    by_trace = {tab['trace']: key for key, tab in tabs.items()}
    for record in events:
        try:
            stamp = datetime.fromisoformat(record['at'].replace('Z', '+00:00')).timestamp()
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            continue
        if not launched <= stamp <= now:
            continue
        event = str(record.get('event', '')).removeprefix('browser.')
        info = record.get('detail')
        if not isinstance(info, dict):
            continue
        tab_id, trace = info.get('tabId'), info.get('traceId')
        if event in ('tab_created', 'tab_reused') and isinstance(tab_id, str) and isinstance(trace, str):
            # At capacity a new tab can silently evict a terminal page. Keep only
            # terminal identities confirmed after the most recent such allocation.
            if event == 'tab_created' and info.get('tabCount') == 5:
                for key in [key for key, tab in tabs.items() if tab['terminal']]:
                    del tabs[key]
            tabs[tab_id] = dict(id=tab_id, trace=trace, at=stamp, phase='准备任务页',
                                issue='', terminal=False, approval=False, calls={}, phase_at=stamp)
            by_trace[trace] = tab_id
            continue
        sent = False
        phase = None
        broker = None
        if event == 'runtime.daemon_stdout':
            line = info.get('line')
            if not isinstance(line, str):
                continue
            match = PHASE.search(line)
            checkpoint = CHECK.search(line)
            broker = BROKER.search(line)
            if match:
                trace, stage = match.groups()
                phase = STAGES.get(stage)
            elif checkpoint:
                trace, name = checkpoint.groups()
                phase = CHECKPOINTS.get(name)
                sent = name == 'send-accepted'
            elif broker:
                trace = broker[1]
            else:
                generating = GENERATING.search(line)
                if generating:
                    trace, phase = generating[1], '已观测到生成'
            if not (phase or broker):
                continue
        if not isinstance(trace, str):
            continue
        tab = tabs.get(tab_id or by_trace.get(trace))
        if not tab or tab['trace'] != trace:
            continue
        if event in REMOVED:
            del tabs[tab['id']]
            continue
        if event in ('tab_completed', 'tab_retained', 'failed_tab_preserved', 'turn_ended'):
            status = info.get('status')
            failed = event == 'failed_tab_preserved' or status == 'failed'
            if failed:
                tab['phase'] = '任务失败'
            elif status == 'aborted':
                tab['phase'] = '任务已中止'
            elif status == 'completed' or not tab['terminal']:
                tab['phase'] = ('已提取最终回答' if tab['phase'] == '已提取最终回答'
                                else '任务已完成')
            if tab['phase'] != '任务失败':
                tab['issue'] = ''
            tab['terminal'] = True
            tab['calls'].clear()
        elif tab['terminal']:
            # The launcher may report the cause after retaining a failed tab.
            if tab['phase'] != '任务失败' or event not in ISSUES:
                continue
            tab['issue'] = ISSUES[event]
        elif event in ISSUES:
            tab['issue'] = ISSUES[event]
        elif event == 'tab_responsive' and tab['issue'] == ISSUES['tab_unresponsive']:
            tab['issue'] = ''
        elif event == 'tool_approval' and type(info.get('pending')) is bool:
            tab['approval'] = info['pending']
        elif broker:
            if broker[2] == 'completed':
                tab['calls'].pop(broker[3], None)
            else:
                tab['calls'][broker[3]] = broker[2]
            # Tool execution can interleave with reading the answer. Restore the
            # last observed browser stage when the final outstanding call ends.
            if tab['phase'] in ('准备任务页', *STAGES.values(), '等待发送', '附件已就绪，等待发送'):
                tab['phase'] = '等待回答'
        elif phase:
            tab['phase'], tab['phase_at'] = phase, stamp
            if sent:
                tab.setdefault('sent_at', stamp)
        elif event != 'turn_heartbeat':
            continue
        tab['at'] = stamp

    result = []
    for tab in sorted(tabs.values(), key=lambda t: t['id']):
        state = tab['phase']
        if state == '已观测到生成' and now - tab['phase_at'] > 20:
            state = '已发送，等待回答'
        if tab['calls']:
            state = '执行工具' if 'delivered' in tab['calls'].values() else '等待执行工具'
        if tab['approval'] and not tab['terminal']:
            state = '等待工具批准'
        if tab['terminal'] and tab['issue']:
            cause = '登录受阻' if tab['issue'] == '等待登录' else tab['issue']
            state = f"{state} · {cause}"
        else:
            state = tab['issue'] or state
        if now - tab['at'] > FRESH_SECONDS and not tab['terminal']:
            state = '待观测'
        healthy = not (tab['terminal'] or tab['issue'] or tab['approval']) and now - tab['at'] <= FRESH_SECONDS
        result.append(dict(id=tab['id'], state=state, healthy=healthy, terminal=tab['terminal'], sentAt=tab.get('sent_at'),
                           checked=datetime.fromtimestamp(tab['at'], ZoneInfo('Asia/Shanghai')).strftime('%H:%M:%S')))
    return result


def app_windows(history=None):
    home = Path.home()
    register = home / '.codex-chatgpt-web/runtime/launcher-browser.json'
    logs = home / 'Library/Application Support/Codex Web GPT/logs/launcher.jsonl'
    try:
        descriptor = json.loads(register.read_bytes())
        if descriptor.get('kind') != 'codex-web-gpt-launcher' or type(descriptor.get('pid')) is not int:
            return {}
        targets = descriptor['surfaceTargets']
        if not isinstance(targets, dict) or descriptor['surfaceId'] not in targets:
            return {}
        count = descriptor.get("taskTabCount",len(targets)-1)
        idle = descriptor.get("idleTabCount",0)
        if type(count) is not int or type(idle) is not int or not 0 <= idle <= count:
            return {}
        if not 0 <= count <= 5:
            return {}
        # Use the launcher process lifetime to exclude a previous login/session.
        proc = subprocess.run(['/bin/ps', '-p', str(descriptor['pid']), '-o', 'lstart=,comm='],
                              capture_output=True, text=True, timeout=1, env={'LC_ALL': 'C', 'TZ': 'UTC'})
        started, marker, _ = proc.stdout.strip().partition(' /')
        if not marker or '/Codex Web GPT.app/Contents/MacOS/' not in proc.stdout:
            return {}
        launched = datetime.strptime(started.strip(), '%a %b %d %H:%M:%S %Y').replace(tzinfo=timezone.utc).timestamp()
        now = time.time()
        if history is None:
            tabs = observed_tabs(log_tail(logs), launched, now)
        else:
            tabs = history.snapshot(logs, launched, now)
        # Registration may change during sampling, e.g. as one turn replaces another.
        after = json.loads(register.read_bytes())
        if after.get('pid') != descriptor['pid'] or after.get('surfaceTargets') != targets or after.get('idleTabCount',0) != idle:
            return {}
        if len(tabs) > count-idle:
            tabs = [tab for tab in tabs if not tab['terminal']]
        if len(tabs) > count-idle:
            tabs = []
        result = dict(tabs=tabs, registered=count)
        if 'idleTabCount' in descriptor:
            result['idle'] = idle
        return result
    except (AttributeError, KeyError, OSError, TypeError, ValueError, subprocess.TimeoutExpired):
        return {}
