"""Fetch pause decisions and durable shared control records."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import base64
import fcntl
import json
import os
from .paths import WorkspacePath as Path
import time


class InvalidControl(ValueError):
    pass


@dataclass(frozen=True)
class Decision:
    scope: str
    state: str
    reason: str
    source: str = ''
    expires_at: str | None = None
    requires_user_action: bool = False

    @property
    def allowed(self):
        return self.state == 'ready'

    def as_dict(self):
        return {**asdict(self), 'allowed': self.allowed}


def read_record(path):
    path = Path(path)
    try:
        value = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise InvalidControl(f'{path.name}: {exc}') from exc
    if not isinstance(value, dict):
        raise InvalidControl(f'{path.name}: 控制记录必须为对象')
    return value


def pause_decision(config, scope, *, enabled=True):
    if scope != 'fetch':
        raise ValueError('未知拉取控制范围')
    path = Path(config['catalog_path']).parent / 'fetch-control.json'
    try:
        control = read_record(path)
        paused = control.get('paused_by_user', False)
        if type(paused) is not bool or type(enabled) is not bool:
            return Decision(scope, 'invalid', '控制开关必须为布尔值', str(path), requires_user_action=True)
        if paused:
            return Decision(scope, 'paused', str(control.get('reason') or '用户已暂停'), str(path))
        if not enabled:
            return Decision(scope, 'disabled', '拉取未启用', str(path))
        from .seed_focus import active
        if active(config):
            return Decision(scope,'paused','仅手选种子模式暂停文献发现与拉取',str(path.parent/'seed-focus-control.json'))
        return Decision(scope, 'ready', '允许拉取', str(path))
    except InvalidControl as exc:
        return Decision(scope, 'invalid', str(exc), str(path), requires_user_action=True)


def _finish_control_event(journal, entry):
    """Complete only the event bytes reserved under control-write.lock."""
    raw = (json.dumps(entry['record'], ensure_ascii=False, sort_keys=True) + '\n').encode()
    with (journal.parent/'control-events.jsonl').open('a+b') as log:
        log.seek(entry['offset'])
        existing = log.read(len(raw))
        if not raw.startswith(existing):
            raise InvalidControl('控制事件日志与待写回执不一致')
        if existing != raw:
            log.seek(0, os.SEEK_END)
            if log.tell() != entry['offset'] + len(existing):
                raise InvalidControl('控制事件日志长度已变化')
            log.write(raw[len(existing):])
        log.flush()
        os.fsync(log.fileno())
    journal.unlink()


def _recover_control_event(journal):
    if not journal.exists():
        return
    try:
        entry = read_record(journal)
        record = entry['record']
        source = record['source']
        if not isinstance(source, str) or not source or Path(source).name != source:
            raise InvalidControl('控制回执来源无效')
        if type(entry['offset']) is not int or entry['offset'] < 0:
            raise InvalidControl('控制回执日志位置无效')
        target = journal.parent/source
        if target.is_file() and read_record(target) == record['after']:
            _finish_control_event(journal, entry)
            return
    except (InvalidControl, KeyError, TypeError):
        pass
    # Old owners may have written since the interruption. Keep evidence of
    # the unresolved intent and allow subsequent user pauses to proceed.
    journal.rename(journal.with_name(f'control-event-unconfirmed-{time.time_ns()}.json'))


def mutate_record(path, changes, *, replace=False, event='control_changed', validate=None):
    """Serialize control writers and preserve an append-only local change history."""
    from .services import atomic_json
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / 'control-write.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        journal = path.parent/'control-event-pending.json'
        _recover_control_event(journal)
        try:
            before = read_record(path)
        except InvalidControl as exc:
            if event != 'user_pause' or changes.get('paused_by_user') is not True or isinstance(exc.__cause__, OSError):
                raise
            # Preserve the unreadable bytes together with the durable stop intent.
            before = {'damaged_record_base64': base64.b64encode(path.read_bytes()).decode('ascii')}
        after = dict(changes) if replace else {**before, **changes}
        # Cross-field decisions use the current record under the same lock as
        # publication. A rejected edit leaves both the record and history intact.
        if validate is not None:
            validate(after)
        if after == before:
            return after
        record = {'schema_version': 1, 'at': datetime.now(timezone.utc).isoformat(),
                  'event': event, 'source': path.name, 'before': before, 'after': after}
        log = path.parent/'control-events.jsonl'
        with log.open('ab') as stream:
            entry = {'offset': stream.tell(), 'record': record}
        atomic_json(journal, entry)
        atomic_json(path, after)
        _finish_control_event(journal, entry)
        return after
