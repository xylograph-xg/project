"""Read the registered host workflows and observe the live App once per snapshot."""
from core.api import paths__workspace_root as _workspace_root
import fcntl
import json
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo
from core.api import paths__WorkspacePath as Path
from pathlib import Path as NativePath
from desktop_widget.panel_config import panel_config
from urllib.parse import quote
ROOT=_workspace_root()


def read(path):
    try:return json.loads(Path(path).read_text())
    except (OSError,ValueError):return {}


def alive(pid):
    if type(pid) is not int or pid<=0:return False
    try:os.kill(pid,0);return True
    except PermissionError:return True
    except OSError:return False


def projects(root, config=None):
    config_path = Path(root) / 'config/task_panel_projects.json'
    configured = (config if config is not None else read(config_path)).get('projects')
    if configured:
        entries = [dict(p, root=str((config_path.parent / p['root']).resolve())) for p in configured]
        return [p for p in entries if Path(p['root']).is_dir()]
    return [{'name':'paper','root':str(root),'adapter':'paper'}]


def formula_new_count(script):
    try:
        reply = subprocess.run([sys.executable, '-B', str(script), 'new-count'],
                               capture_output=True, check=True, timeout=5)
        count = json.loads(reply.stdout)['newCount']
        return count if type(count) is int and count >= 0 else None
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        return None


def command_files(root, *, paper=True):
    root = NativePath(root).resolve()
    if paper:
        candidates = [root / 'workbench/commands/启动文献工作台.command']
    else:
        candidates = []
        ignored = {'data', 'studies', 'history', 'build', 'node_modules', '__pycache__', 'venv',
                   'dist', 'workflow_versions', 'vendor', 'archive', 'archives', 'backups',
                   'environments', 'dependencies', 'cache'}
        for directory, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d not in ignored
                             and not (NativePath(directory) / d).is_symlink())
            candidates.extend(NativePath(directory) / name for name in sorted(files)
                              if name.endswith('.command') and name != '启动任务面板.command')
    return [dict(id=str(path), name=path.stem, path=str(path), relativePath=str(path.relative_to(root)))
            for path in candidates if path.resolve() == path and path.is_file()]


def row(id,group,label,title,state,detail='',**kw):
    value=dict(id=str(id),group=group,label=label,title=title,state=state,detail=detail,issue='',icon='doc.text',elapsed=None,progress=None,resultPath=None,endedAt=None)
    value.update(kw);return value


def db_rows(path,sql,params=()):
    if not Path(path).is_file():return []
    try:
        with closing(sqlite3.connect('file:'+quote(str(Path(path).resolve()))+'?mode=ro',uri=True,timeout=.3)) as db:
            db.row_factory=sqlite3.Row;return [dict(r) for r in db.execute(sql,params)]
    except (OSError,sqlite3.Error):return []


def active_workflows(data, active_turns):
    """Match the two producers' in-flight counts to the live browser sample."""
    if active_turns is None:
        return None, None
    if active_turns == 0:
        return 0, 0
    request = read(data / 'formula-only-control.json')
    folder = request.get('folder') if isinstance(request, dict) else None
    if not isinstance(folder, str) or not NativePath(folder).is_absolute():
        return None, None
    from oled_formulas.api import desktop_queue_directory
    formula_db = desktop_queue_directory(folder) / 'jobs.sqlite3'
    formulas = db_rows(formula_db, "SELECT count(*) AS n FROM jobs WHERE state='sending' AND id GLOB 'oled-[0-9]*'")
    readings = db_rows(data / 'manual-cards/queue.sqlite3', "SELECT count(*) AS n FROM jobs WHERE state='sending'")
    if readings and formulas and readings[0]['n'] + formulas[0]['n'] == active_turns:
        return readings[0]['n'], formulas[0]['n']
    return None, None


def app_status(history=None):
    import http.client
    from desktop_widget.app_windows import app_windows
    conn = http.client.HTTPConnection('127.0.0.1',17841,timeout=.6)
    active_turns = None
    online = False
    try:
        conn.request('GET','/healthz')
        response = conn.getresponse()
        h = json.loads(response.read(65537))
        healthy = response.status == 200 and h.get('status') == 'ok' and h.get('mode') == 'full'
        online = healthy and h.get('accepting_turns') is True
        if healthy and type(h.get('active_browser_turns')) is int and h['active_browser_turns'] >= 0:
            active_turns = h['active_browser_turns']
    except (OSError,ValueError,AttributeError,http.client.HTTPException):
        pass
    finally:
        conn.close()
    windows = app_windows() if history is None else app_windows(history)
    config = panel_config(ROOT)
    data = Path(config.get('catalog_path') or ROOT / 'data/catalog.sqlite3').parent
    reading, formula = active_workflows(data, active_turns)
    return dict(formulaAppOnline=online, formulaAppTurns=active_turns,
                readingTurns=reading, formulaTurns=formula,
                formulaAppWindows=windows, webSampledAt=time.time())


def formula_row(config, data, observation):
    path = data / 'formula-only-control.json'
    if not path.is_file():
        return row(path, 'paper · 公式整理', 'P5', '公式整理', '尚无 App 队列登记')
    try:
        from oled_formulas.api import owner_status
        status = owner_status(config)
    except (ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        return row(path, 'paper · 公式整理', 'P5', '公式整理', '公式状态读取失败')
    if not status.get('adopted') or not status.get('folder'):
        return row(path, 'paper · 公式整理', 'P5', '公式整理', '等待 App 所有者接管')
    output = Path(status['folder']) / 'display-equations'
    enabled = status.get('requested')
    owner = status.get('state')
    receipt = status.get('last_queue_observation') or {}
    active_receipt = (owner in ('running', 'draining') and status.get('pid') and receipt.get('pid') == status['pid']
                      and receipt.get('time', 0) >= (status.get('last_observation') or {}).get('time', 0))
    states = {'offline':'所有者离线', 'starting':'所有者启动中', 'draining':'正在排空', 'running':'运行中', 'paused':'已暂停',
              'blocked':'运行受阻', 'error':'所有者错误', 'finished':'队列已处理'}
    state = states.get(owner, '所有者状态待观测')
    if enabled and owner == 'paused':
        state = '已请求启动'
    elif enabled is False and owner == 'running':
        state = '正在暂停'
    elif active_receipt and owner == 'running':
        state = {'waiting_app':'等待 App', 'waiting_channel':'等待通道',
                 'finished':'队列已处理'}.get(receipt.get('state'), state)
    counts = db_rows(output / 'queue.sqlite3', """
        SELECT count(CASE WHEN state='app_queued' THEN 1 END) AS queued,
               count(CASE WHEN state='app_prepared' THEN 1 END) AS prepared,
               count(CASE WHEN state='publishing' THEN 1 END) AS publishing,
               count(CASE WHEN state='done' THEN 1 END) AS done,
               count(CASE WHEN state IN ('review','held') THEN 1 END) AS held FROM batches""")
    detail = '队列数量待观测'
    if counts:
        detail = ('排队 {queued} 批 · 已备料 {prepared} 批（含处理中）'
                  ' · 归档中 {publishing} 批 · 已归档 {done} 批 · 待核对 {held} 批').format(**counts[0])
    retries = db_rows(output / 'queue.sqlite3', '''
        SELECT count(*) AS waiting FROM retry_queue r JOIN batches b ON b.id=r.batch
        WHERE r.blocked IS NULL AND b.state IN ('review','held')''')
    if counts and retries:
        pending = retries[0]['waiting']
        c = counts[0]
        c['queued'] += pending
        detail = (f"排队 {c['queued']} 批（含队尾重试 {pending} 批） · 已备料 {c['prepared']} 批（含处理中）"
                  f" · 归档中 {c['publishing']} 批 · 已归档 {c['done']} 批 · 暂不派发 {max(0,c['held']-pending)} 批")
        if owner=='finished' and c['held']>pending:
            state = '可派发队列已清空'
    if active_receipt and receipt.get('batches'):
        detail += ' · 处理批号 ' + '、'.join(map(str, receipt['batches']))
    if active_receipt and receipt.get('reason'):
        detail += ' · ' + str(receipt['reason'])[:120]
    if not observation['formulaAppOnline']:
        detail += ' · App 未就绪'
    return row(path, 'paper · 公式整理', 'P5', '公式整理', state, detail, formulaEnabled=enabled,
               queuedBatches=counts[0]["queued"] if counts else None, resultPath=str(output))


def manual_rows(catalog):
    group = '手动导入与标记'
    states = {'seed_stored': '已登记种子原文', 'stored': '原文已入库', 'manual_registered': '已登记',
              'manual_existing_card': '已登记', 'manual_protected': '保留已有决定', 'removed': '已移出',
              'seed_needs_inspection': '待核对', 'needs_inspection': '待核对'}
    for item in db_rows(catalog, """
            SELECT m.path, m.state, m.error, p.title FROM manual_literature_items m
            LEFT JOIN papers p ON m.paper_id=p.id ORDER BY m.updated DESC, m.path LIMIT 100"""):
        yield row('manual-' + item['path'], group, '手动导入', item['title'] or Path(item['path']).name,
                  states.get(item['state'], item['state']), issue=item['error'] or '')
    jobs = db_rows(catalog, """
            SELECT j.id,j.state,j.error,p.title FROM jobs j LEFT JOIN papers p ON p.id=j.paper_id
            WHERE j.kind='import' AND CASE WHEN json_valid(j.payload) THEN json_extract(j.payload,'$.manual') END=1
            ORDER BY j.updated DESC, j.id LIMIT 100""")
    imports = {'queued':'待导入', 'running':'导入中', 'done':'已导入', 'failed':'导入失败',
               'waiting_storage':'等待存储', 'needs_manual':'需人工处理', 'cancelled':'已取消'}
    for job in jobs:
        yield row('import-' + job['id'], group, '工作台导入', job['title'] or '原文',
                  imports.get(job['state'], job['state']), issue=job['error'] or '')
    decisions = {'keep': '保留', 'later': '稍后', 'reject': '忽略', 'deep_read': '精读', 'original_read': '原文已读'}
    for item in db_rows(catalog, """
            SELECT id,title,decision,seed FROM papers WHERE decision != 'unreviewed' OR seed=1
            ORDER BY created DESC, id LIMIT 100"""):
        labels = [] if item['decision'] == 'unreviewed' else [decisions.get(item['decision'], item['decision'])]
        if item['seed']:
            labels.append('种子')
        yield row('mark-' + item['id'], group, '文献标记', item['title'], ' · '.join(labels))


def clock(value):
    try:
        return datetime.fromisoformat(value).astimezone(ZoneInfo('Asia/Shanghai')).strftime('%m-%d %H.%M.%S')
    except (TypeError, ValueError):
        return '未记录'


def fetch_status(config):
    try:
        from fetch.api import fetch_service__panel_status
    except ImportError:
        pass
    else:
        return fetch_service__panel_status(config)
    # Older status() opens a writable Catalog when an owner receipt exists.
    # Its pause API and keeper heartbeat are independently readable.
    data = Path(config['catalog_path']).parent
    from fetch.api import fetch_service__paused
    if fetch_service__paused(config):
        return {'state': 'paused_by_user'}
    path = data / 'fetch-service.json'
    if not path.exists():
        return {'state': 'stopped'}
    owner = json.loads(path.read_text())
    if not isinstance(owner, dict) or owner.get('state') not in ('running', 'stopped'):
        return {'state': 'unknown'}
    live = (owner['state'] == 'running' and alive(owner.get('pid'))
            and 0 <= time.time() - owner['updated'] < 30)
    return {'state': 'running' if live else 'stopped', 'log': str(data / 'logs/fetch-service.log')}


def paper_rows(root, rows, ended, warnings, observation):
    config = panel_config(root)
    catalog = Path(config.get('catalog_path') or root / 'data/catalog.sqlite3')
    data = catalog.parent
    config = dict(config, catalog_path=str(catalog))
    rows.append(formula_row(config, data, observation))
    try:
        from manual_cards.api import snapshot as card_snapshot
        for card in (card_snapshot(NativePath(catalog)) if catalog.is_file() else ()):
            rows.append(row('card-'+card['paper'], '手动导入与标记', '手选文献制卡', card['title'],
                            card['state'], card['detail'], paperID=card['paper'], cardAction=card['action'],
                            resultPath=card['resultPath']))
    except (ImportError, OSError, sqlite3.Error) as exc:
        warnings.append('手选制卡暂不可用：'+str(exc))
    rows.extend(manual_rows(catalog))
    try:
        status = fetch_status(config)
    except (ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
        status = {}
        warnings.append('拉取状态暂不可用：' + str(exc))
    state = status.get('state')
    live = state == 'running'
    names = {'running': '运行中', 'paused_by_user': '已暂停', 'paused': '已暂停', 'stopped': '已停止'}
    counts = db_rows(catalog, "SELECT count(*) AS total, count(CASE WHEN acquisition='available' THEN 1 END) AS downloaded FROM papers")
    detail = '下载数量待观测'
    if counts:
        detail = '已下载 {downloaded}/{total}'.format(**counts[0])
    pending = db_rows(catalog, "SELECT count(CASE WHEN state='pending' THEN 1 END) AS pending, count(CASE WHEN state='blocked_fetch' THEN 1 END) AS blocked FROM discovery_pending")
    if pending:
        detail += ' · 候选重试 {pending} · 阻止下载 {blocked}'.format(**pending[0])
    current = db_rows(catalog, """
        SELECT j.id,j.kind,j.state,p.title,t.started_at FROM jobs j LEFT JOIN papers p ON p.id=j.paper_id
        LEFT JOIN fetch_attempt_times t ON t.job_id=j.id AND t.attempt=j.attempts
        WHERE j.kind IN ('discover','acquire','acquire_fallback','import') AND j.state IN ('running','waiting_storage')
        ORDER BY j.updated DESC LIMIT 30""")
    history = db_rows(catalog, """
        SELECT t.*,j.kind,p.title FROM fetch_attempt_times t JOIN jobs j ON j.id=t.job_id
        LEFT JOIN papers p ON p.id=j.paper_id WHERE t.ended_at IS NOT NULL ORDER BY t.ended_at DESC LIMIT 20""")
    if history:
        detail += ' · 上次结束 ' + clock(history[0]['ended_at'])
    rows.append(row(data / 'fetch-service.json', 'paper · 拉取', '常驻服务', 'P1 文献发现与原文拉取',
                    names.get(state, '待观测'), detail, fetchRunning=live if state in names else None,
                    resultPath=status.get('log')))
    for job in current:
        stage = '等待存储' if job['state'] == 'waiting_storage' else '运行中' if live else '等待确认'
        rows.append(row(job['id'], 'paper · 拉取', job['kind'], job['title'] or '主题检索',
                        stage, '开始 ' + clock(job['started_at'])))
    labels = {'done':'已结束','deferred':'延期重试','failed':'失败','needs_manual':'需人工处理','waiting_storage':'等待存储'}
    for item in history:
        ended.append(row(f"fetch-{item['job_id']}-{item['attempt']}", 'paper · 拉取', item['kind'],
                         item['title'] or '导入原文', labels.get(item['result'], item['result']),
                         '结束 ' + clock(item['ended_at']), endedAt=item['ended_at']))


def question_rows(root,rows,ended,warnings):
    for folder in sorted((Path(root)/'studies').glob('*')):
        study=read(folder/'study.json')
        if not study:continue
        tasks=read(folder/'tasks.json');tasks=tasks if isinstance(tasks,list) else []
        done=sum(t.get('status')=='completed' for t in tasks)
        files=list((folder/'dashboard-jobs').glob('*.json'))
        files=[p for p in files if not p.name.endswith('.selection.json')]
        latest=read(max(files,key=lambda p:p.stat().st_mtime)) if files else {}
        live=latest.get('status')=='running' and alive(latest.get('process_pid'))
        complete=bool(tasks) and done==len(tasks)
        state='已完成' if complete else '运行中' if live else '待处理' if latest.get('status')=='failed' else '待继续'
        item=row(folder,'question · 研究生成',study.get('id','研究'),study.get('question','研究'),state,f"完成 {done}/{len(tasks)} · {latest.get('error') or study.get('status','')}",resultPath=str(folder),endedAt=study.get('updated_at'))
        (ended if complete else rows).append(item)


def desktop_turn_running(task):
    session = task.get('session')
    turn = task.get('desktopTurn')
    if not session or not turn or NativePath(session).name != session:
        return False
    home = NativePath(os.environ.get('CODEX_HOME') or NativePath.home() / '.codex')
    latest = db_rows(home / 'thread_history_1.sqlite',
                     'SELECT turn_id, status FROM thread_turns WHERE thread_id = ? '
                     'ORDER BY rollout_ordinal DESC LIMIT 1', (session,))
    if not latest or latest[0] != {'turn_id': turn, 'status': 'inProgress'}:
        return False
    # An interrupted writer may leave an unfinished turn in history.
    try:
        with (home / 'thread-writer-locks' / (session + '.lock')).open('rb') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
    except OSError:
        pass
    return False


def cli_rows(folder, group, rows, ended, warnings):
    manifest = read(folder / 'task-status.json')
    tasks = manifest.get('tasks') if isinstance(manifest, dict) else None
    if not isinstance(tasks, list):
        warnings.append(f'{group}：无法读取任务登记')
        return
    counts = dict(running=0, delivered=0, queued=0, unknown=0)
    for task in tasks:
        try:
            result = (folder / task['result']).resolve()
            receipt = folder / task['receipt']
            delivered = (result.is_file() and result.stat().st_size > 0
                         and receipt.is_file() and result.name in receipt.read_text())
            pid = task.get('pid')
            identity = None
            if not delivered and alive(pid):
                process = subprocess.run(['ps', '-p', str(pid), '-o', 'lstart=,comm='],
                                         capture_output=True, text=True, timeout=2,
                                         env=dict(os.environ, LC_ALL='C'))
                identity = ' '.join(process.stdout.split())
            detail = task.get('detail', '')
            if delivered:
                state, key = '已交付', 'delivered'
            elif task.get('executionMode') == 'desktop-thread' and desktop_turn_running(task):
                state, key = '运行中', 'running'
                detail += ' · 桌面原会话'
            elif identity and identity == task.get('processIdentity') and task.get('executionMode') != 'desktop-thread':
                state, key = '运行中', 'running'
                detail += f' · PID {pid}'
            elif task.get('queued') is True:
                state, key = '待办', 'queued'
            else:
                state, key = '待核对', 'unknown'
            counts[key] += 1
            card = row(str(folder / str(task['id'])), group, str(task['id']), task['title'],
                       state, detail, resultPath=str(result) if delivered else None)
            (ended if delivered else rows).append(card)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            warnings.append(f'{group}：一条任务记录需要核对')
            counts['unknown'] += 1
    rows.append(row(folder, group, '本批次', '科研 CLI 任务', '总览',
                    '窗口未观测 · 运行 {running} · 待办 {queued} · 已交付 {delivered} · 待核对 {unknown}'.format(**counts),
                    cliRunning=counts['running'], cliQueued=counts['queued']))


def lock_held(path):
    # A crashed process can leave a sending row behind. The kernel drops its flock.
    with path.open("rb") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def host_row(folder):
    """Read only the queue counts. Host keeps the review key and candidate text private."""
    folder = NativePath(folder)
    key = str(folder / "queue.sqlite")
    try:
        uri = (folder / "queue.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=.25)) as db:
            db.execute("BEGIN")
            paused, earliest = db.execute("SELECT paused,next FROM control WHERE id=1").fetchone()
            counts = dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state"))
            n = counts.get("sending", 0)
            unconfirmed = db.execute("""SELECT count(*) FROM jobs j WHERE state='review'
                AND (SELECT event FROM events e WHERE e.id=j.id AND event IN ('codex_sent','codex_cleared')
                     ORDER BY e.rowid DESC LIMIT 1)='codex_sent'""").fetchone()[0]
            active = n if not n or lock_held(folder / "worker.lock") else None
            auditing = bool(unconfirmed and lock_held(folder / "review.lock"))
    except (OSError, sqlite3.Error, TypeError, ValueError):
        return row(key, "Host", "OLED", "本地模型 —", "待观测", "暂时无法读取 Host 队列",
                   hostParallel=None, icon="cpu")
    queued = counts.get("queued", 0)
    reviews = counts.get("review", 0)
    approved = counts.get("approve", 0)
    unknown = counts.get("uncertain", 0) + (0 if auditing else unconfirmed)
    if active is None or unknown:
        state = "待核对"
    elif paused:
        state = "已暂停"
    elif active:
        state = "推理中"
    elif auditing:
        state = "审核中"
    elif approved:
        state = "等待入库"
    elif reviews:
        state = "待审核"
    elif counts.get("leased") or counts.get("received"):
        state = "处理中"
    elif queued and earliest > time.time():
        state = "冷却至 " + time.strftime("%H:%M", time.localtime(earliest))
    elif queued:
        state = "待派发"
    else:
        state = "等待新题"
    number = "—" if active is None else str(active)
    detail = (f"排队 {queued} · 待审 {reviews - int(auditing)} · 审核中 {int(auditing)} · 待入库 {approved}"
              f"\n已入库 {counts.get('imported', 0)} · 驳回 {counts.get('reject', 0)} · 待核对 {unknown + (n if active is None else 0)}")
    return row(key, "Host", "OLED 探索", "本地模型 " + number, state, detail,
               hostParallel=active, icon="cpu")


def snapshot(root=ROOT,question_root=None,*,panel=False):
    root=Path(root);rows,ended,warnings,commands=[],[],[],[]
    folders = []
    observation = app_status()
    config_path = root / 'config/task_panel_projects.json'
    config = read(config_path)
    host = config.get("hostQueue")
    if isinstance(host, str) and host.strip():
        rows.append(host_row((config_path.parent / host).resolve()))
    entries = projects(root, config)
    if question_root:entries.append({'name':'question','root':str(question_root),'adapter':'question'})
    for project in entries:
        path=Path(project['root']);adapter=project.get('adapter','generic')
        if adapter=='paper':
            if project.get('formula_study'):
                script = (root / 'config/task_panel_projects.json').parent / project['formula_study']
                observation['formulaNewCount'] = formula_new_count(script.resolve())
            paper_rows(path,rows,ended,warnings,observation)
        elif adapter == 'codex_cli':
            cli_rows(path, project['name'], rows, ended, warnings)
            config_dir = (root / 'config/task_panel_projects.json').parent
            for label, relative in project.get('folders', {}).items():
                target = (config_dir / relative).resolve()
                if target.is_dir():
                    folders.append(dict(group=project['name'], label=label, path=str(target)))
                else:
                    warnings.append(f'{label}：目录不存在')
            continue
        elif adapter=='question':question_rows(path,rows,ended,warnings)
        else:
            state=read(path/'task-status.json')
            for item in state.get('tasks',[]):
                value=row(str(path)+str(item.get('id')),project['name'],item.get('label','任务'),item.get('title','任务'),item.get('state','待核对'),item.get('detail',''),resultPath=item.get('resultPath'))
                (ended if item.get('ended') else rows).append(value)
        for command in command_files(path, paper=adapter == 'paper'):
            command['relativePath']=project['name']+' / '+command['relativePath'];commands.append(command)
    ended.sort(key=lambda item: item.get('endedAt') or '', reverse=True)
    value = dict(updated=time.time(), commands=commands, rows=rows, ended=ended,
                 warnings=warnings, app=observation)
    questions = config.get('researchQuestions', {})
    if isinstance(questions, dict) and all(isinstance(questions.get(key), str) and questions[key].strip()
                                           for key in ('inbox', 'results')):
        value['researchQuestions'] = {key: str((config_path.parent / questions[key]).resolve())
                                      for key in ('inbox', 'results')}
    if folders:
        value["folders"] = folders
    return value


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--panel', action='store_true', help='读取 App 任务面板快照')
    print(json.dumps(snapshot(panel=parser.parse_args().panel), ensure_ascii=False))
