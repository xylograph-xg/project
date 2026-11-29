"""Reading progress and optimistic note updates in the existing catalog."""
import json
from core.api import catalog__now as now


class ReadingConflict(ValueError):
    pass


def install(catalog):
    with catalog.connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS paper_reading_state(
          paper_id TEXT PRIMARY KEY REFERENCES papers(id),
          is_read INTEGER NOT NULL DEFAULT 0 CHECK(is_read IN (0,1)),read_at TEXT,
          note TEXT NOT NULL DEFAULT '',note_version INTEGER NOT NULL DEFAULT 0,updated TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS reading_status ON paper_reading_state(is_read,paper_id);
        """)
        for operation in ('INSERT', 'UPDATE', 'DELETE'):
            db.execute(f'CREATE TRIGGER IF NOT EXISTS revision_paper_reading_state_{operation.lower()} '
                       f'AFTER {operation} ON paper_reading_state '
                       'BEGIN UPDATE catalog_revision SET value=value+1 WHERE id=1; END')


def ensure_installed(catalog):
    # Core can create catalogs independently of the optional reading tool.
    with catalog.connect() as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_reading_state'").fetchone():
            return
    install(catalog)


def reading(catalog,pid):
    ensure_installed(catalog)
    with catalog.connect() as db:
        if not db.execute('SELECT 1 FROM papers WHERE id=?',(pid,)).fetchone():raise KeyError('论文不存在')
        row=db.execute('SELECT * FROM paper_reading_state WHERE paper_id=?',(pid,)).fetchone()
    result=dict(row) if row else {'paper_id':pid,'is_read':False,'read_at':None,'note':'','note_version':0,'updated':None}
    result['is_read']=bool(result['is_read']);return result


def update(catalog,pid,patch):
    ensure_installed(catalog)
    if not isinstance(patch,dict) or not set(patch)<={'is_read','note','note_version'} or not {'is_read','note'}&patch.keys():
        raise ValueError('请提交已读状态或备注')
    if 'is_read' in patch and type(patch['is_read']) is not bool:raise ValueError('已读状态必须为布尔值')
    if 'note' in patch:
        if not isinstance(patch['note'],str) or len(patch['note'])>20000:raise ValueError('备注须为文本，最多20000字')
        if type(patch.get('note_version')) is not int or patch['note_version']<0:raise ValueError('保存备注需要当前版本')
    with catalog.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM papers WHERE id=?',(pid,)).fetchone():raise KeyError('论文不存在')
        row=db.execute('SELECT * FROM paper_reading_state WHERE paper_id=?',(pid,)).fetchone()
        current=dict(row) if row else {'paper_id':pid,'is_read':0,'read_at':None,'note':'','note_version':0,'updated':None}
        if 'note' in patch and patch['note_version']!=current['note_version']:
            raise ReadingConflict('另一窗口已修改备注；当前草稿已保留，请重新打开备注核对后保存。')
        changes={};stamp=now()
        if 'is_read' in patch and bool(current['is_read'])!=patch['is_read']:
            changes.update(is_read=int(patch['is_read']),read_at=stamp if patch['is_read'] else None)
        if 'note' in patch and current['note']!=patch['note']:
            changes.update(note=patch['note'],note_version=current['note_version']+1)
        if changes:
            value={**current,**changes}
            db.execute('INSERT INTO paper_reading_state(paper_id,is_read,read_at,note,note_version,updated) VALUES(?,?,?,?,?,?) '
                       'ON CONFLICT(paper_id) DO UPDATE SET '
                       'is_read=excluded.is_read,read_at=excluded.read_at,note=excluded.note,note_version=excluded.note_version,updated=excluded.updated',
                       (pid,value['is_read'],value['read_at'],value['note'],value['note_version'],stamp))
            db.execute('INSERT INTO events(paper_id,kind,payload,created) VALUES(?,?,?,?)',
                       (pid,'human_reading_update',json.dumps({'fields':sorted(changes),'note_version':value['note_version']}),stamp))
            current.update(changes, updated=stamp)
        current['is_read'] = bool(current['is_read'])
        return current
