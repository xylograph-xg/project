"""Dedicated App owner. Only handoff operations touch the retired owner's lock."""
from contextlib import closing, contextmanager
import fcntl
import hashlib
import os
import sqlite3
import subprocess
from pathlib import Path
import time
from threading import Event
import uuid

from core.api import control__mutate_record as mutate, control__read_record as read
from core.api import services__atomic_json as write

from .formula_only import app_route, _pauses_match

LABEL = 'local.paper.oled-formulas'
CONTROL = 'formula-only-control.json'
LOCK = 'formula-app-owner.lock'
STATE = 'formula-app-owner-status.json'


def client_directory(output):
    tag = hashlib.sha256(str(output.resolve()).encode()).hexdigest()[:16]
    return Path.home()/'.local/state/codex-web-client-oled'/tag


def binding(request):
    from .display_equations import OUTPUT
    folder = Path(request['folder'])
    if not folder.is_absolute():
        raise ValueError('公式材料目录须为原绝对路径')
    output = folder/OUTPUT
    paths = (folder/'jobs.sqlite3', output/'queue.sqlite3', client_directory(output)/'jobs.sqlite3')
    result = {}
    for name, path in zip(('materials', 'queue', 'client'), paths):
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f'原数据库缺失或为空：{path}')
        result[name] = [str(path.resolve()), path.stat().st_ino]
    return result


def check_original_queue(identity):
    # Existing deployments have a planned queue. Never bootstrap an empty replacement.
    queue = Path(identity['queue'][0])
    with closing(sqlite3.connect(queue.as_uri()+'?mode=ro', uri=True)) as db:
        if not db.execute('select id, state from batches limit 1').fetchone():
            raise ValueError('原公式批次计划为空')
    ledger = Path(identity['client'][0])
    with closing(sqlite3.connect(ledger.as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('select id, state from jobs limit 1').fetchone()


def eligible(base, request):
    return (request.get('app_owner') == LABEL and request.get('enabled') is False
            and request.get('app_enabled') is True and app_route(request)
            and _pauses_match(base, request) and binding(request) == request.get('app_binding'))


@contextmanager
def exclusive(path, *, existing=False):
    with path.open('rb' if existing else 'a+') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f'锁仍在使用：{path.name}') from exc
        yield stream


@contextmanager
def drained_client(request):
    # T3 passes its shared worker flock into the actual CLI subprocess.
    # A child can still own it after the Python owner has exited.
    identity = binding(request)
    ledger = Path(identity['client'][0])
    if request.get('app_owner') == LABEL and identity != request.get('app_binding'):
        raise ValueError('原 App 数据库身份变化')
    worker_lock = ledger.parent/'worker.lock'
    if worker_lock.exists():
        with exclusive(worker_lock, existing=True):
            yield
        return
    with closing(sqlite3.connect(ledger.as_uri()+'?mode=ro', uri=True)) as db:
        if db.execute("select 1 from jobs where state='sending' limit 1").fetchone():
            raise ValueError('在途回执缺少原客户端锁，须人工核对')
    yield


def check_app_drained(config):
    state = status(config)
    if (state['requested'] is not False or state['legacy_enabled'] is not False
            or state['state'] not in ('paused', 'offline')):
        raise ValueError('专属公式所有者尚未排空')
    with drained_client(read(Path(config['catalog_path']).parent/CONTROL)):
        return


def check_legacy_drained(config):
    base = Path(config['catalog_path']).parent
    with exclusive(base/'web-card-service.lock', existing=True):
        request = read(base/CONTROL)
        if request.get('enabled') is not False:
            raise ValueError('旧公式入口尚未暂停')
        with drained_client(request):
            return


def verify_legacy_unloaded():
    domain = f'gui/{os.getuid()}'
    label = 'local.paper.web-cards'
    def inspect(*args):
        return subprocess.run(['/bin/launchctl', *args], text=True, capture_output=True, timeout=10)
    settings = inspect('print-disabled', domain)
    job = inspect('print', domain + '/' + label)
    if (settings.returncode or f'"{label}" => disabled' not in settings.stdout
            or job.returncode == 0 or f'Could not find service "{label}"' not in job.stderr):
        raise ValueError('须先禁用并卸载旧 LaunchAgent，再执行接管')


def change(config, action):
    base = Path(config['catalog_path']).parent
    path = base/CONTROL
    # Serialize the read and CAS across panel, CLI and migration callers.
    with exclusive(base/'formula-app-command.lock'):
        before = read(path)
        if not before:
            raise ValueError('原公式控制记录缺失')
        def update(changes):
            def validate(after):
                if read(path) != before:
                    raise RuntimeError('控制记录同时发生变化，请重新核对')
                if action == 'start':
                    if not eligible(base, after):
                        raise ValueError('接管标识、原队列或四项暂停记录不匹配')
                    if not live_pid(base):
                        raise ValueError('公式所有者离线，请先装载专属服务')
            return mutate(path, changes, validate=validate, event='formula_app_' + action)

        if action == 'pause':
            return update({'enabled': False, 'app_enabled': False})
        if action == 'start':
            epoch = before.get('app_epoch') if before.get('app_enabled') is True else None
            changes = {'app_enabled': True, 'app_epoch': epoch or uuid.uuid4().hex}
            if not eligible(base, {**before, **changes}):
                raise ValueError('接管标识、原队列或四项暂停记录不匹配')
            ledger = Path(before['app_binding']['client'][0])
            with closing(sqlite3.connect(ledger.as_uri() + '?mode=rw', uri=True)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                # Older ledgers gain the cooldown table on first client startup.
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='conversation_wait'").fetchone():
                    released = db.execute("""
                        UPDATE conversation_wait SET next_at=0, probe=NULL
                        WHERE singleton=1 AND next_at>?
                          AND NOT EXISTS (SELECT 1 FROM jobs WHERE state='sending')
                    """, (time.time(),))
                    if released.rowcount:
                        # Wake the resident queue's in-memory timer. The client
                        # still claims a single probe under its dispatch lock.
                        changes['app_epoch'] = uuid.uuid4().hex
                return update(changes)
        if action not in ('adopt', 'release'):
            raise ValueError(action)
        if before.get('enabled') is not False or before.get('app_enabled', False) is not False:
            raise ValueError('须先暂停公式并等待原所有者排空')
        with exclusive(base/LOCK):
            if action == 'release':
                if before.get('app_owner') not in (LABEL, 'legacy'):
                    raise ValueError('没有已登记的专属所有者')
                with drained_client(before):
                    return update({'app_owner': 'legacy', 'app_enabled': False})
            verify_legacy_unloaded()
            with exclusive(base/'web-card-service.lock', existing=True), drained_client(before):
                if not app_route(before) or not _pauses_match(base, before):
                    raise ValueError('原 App 路由或暂停凭据不匹配')
                identity = binding(before)
                check_original_queue(identity)
                if before.get('app_owner') == LABEL and before.get('app_binding') != identity:
                    raise ValueError('已登记的原数据库身份变化')
                return update({'app_owner': LABEL, 'app_enabled': False, 'app_binding': identity})


def live_pid(base):
    # No creation, PID guessing, signal or launchctl call on a status read.
    try:
        with (base/LOCK).open('r') as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                value = stream.read().strip()
                return int(value) if value.isdecimal() else None
    except FileNotFoundError:
        pass
    return None


def status(config):
    base = Path(config['catalog_path']).parent
    request = read(base/CONTROL)
    last = read(base/STATE)
    pid = live_pid(base)
    observation = {}
    if request.get('folder') and app_route(request):
        from .display_equations import OUTPUT
        record = read(Path(request['folder'])/OUTPUT/'app-status.json')
        observation = {key: record[key] for key in ('time', 'pid', 'state', 'batches', 'counts', 'reason', 'retry_waiting', 'retry_blocked')
                       if key in record}
    state = 'offline'
    if pid:
        state = last.get('state') if last.get('pid') == pid else 'starting'
        if state == 'running' and request.get('app_enabled') is False:
            state = 'draining'
    return dict(label=LABEL, adopted=request.get('app_owner') == LABEL,
                legacy_enabled=request.get('enabled'), requested=request.get('app_enabled', False),
                pauses_match=_pauses_match(base, request), pid=pid,
                state=state,
                last_observation=last, last_queue_observation=observation, folder=request.get('folder'))


def serve(config, stopping=None):
    from . import formula_queue
    base = Path(config['catalog_path']).parent
    stopping = stopping or Event()
    with exclusive(base/LOCK) as lease:
        lease.seek(0)
        lease.truncate()
        lease.write(str(os.getpid()))
        lease.flush()
        previous = None
        finished = None

        def report(state, **details):
            nonlocal previous
            record = dict(pid=os.getpid(), state=state, **details)
            if previous != record:
                write(base/STATE, dict(record, time=time.time()))
                previous = record

        while not stopping.is_set():
            try:
                choice = read(base/CONTROL)
                if not eligible(base, choice):
                    finished = None
                    state = 'blocked' if choice.get('app_enabled') is True else 'paused'
                    report(state)
                elif finished != choice:
                    report('running', epoch=choice.get('app_epoch'))
                    formula_queue.run(config, choice, stopping=stopping.is_set)
                    if not stopping.is_set() and read(base/CONTROL) == choice and eligible(base, choice):
                        finished = choice
                        report('finished', epoch=choice.get('app_epoch'))
                    continue
            except Exception as exc:
                report('error', reason=f'{type(exc).__name__}: {exc}'[:800])
                raise
            stopping.wait(2)
        report('stopped')
