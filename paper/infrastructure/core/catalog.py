"""Stable identities, human decisions and durable jobs. No network or model calls."""
from __future__ import annotations
from .paths import workspace_root as _workspace_root

import json
import os
import re
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from .paths import WorkspacePath as Path

ROOT = _workspace_root()
FETCH_KINDS = ('discover', 'acquire', 'acquire_fallback', 'import')


def now():
    return datetime.now(timezone.utc).isoformat()


def doi(value):
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", str(value or "").strip(), flags=re.I).lower()


def title_key(value):
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", value).casefold()).strip()


def load_config(path=None):
    path = Path(path or ROOT / "config/first_round.json").resolve()
    c = json.loads(path.read_text())
    c["_config_path"] = str(path)
    def config_path(value):
        return str((path.parent / Path(value).expanduser()).resolve())

    for section, names in (
        (c.get("manual_literature", {}), ("directory", "failed_directory", "seed_directory", "completed_directory", "storage_directory", "seed_storage_directory")),
        (c.get("pdf_retrieval", {}), ("python",)),
    ):
        for name in names:
            value = section.get(name)
            if isinstance(value, str) and "/" in value:
                section[name] = os.path.normpath(path.parent / Path(value).expanduser()) if name in {"python", "pdf_python"} else config_path(value)
    for key in ("archive_root", "archive_volume", "studio_library_root", "catalog_path", "seed_input_dir"):
        if key in c:
            c[key] = config_path(c[key])
    n = c["first_round"]["candidate_limit_total"]
    if type(n) is not int or not 1 <= n <= 100:
        raise ValueError("候选数量必须为 1–100")
    for section,key,default,maximum in (('fetch_pipeline','target_retry_limit',6,100),('fetch_pipeline','url_retry_limit',3,20)):
        value=c.get(section,{}).get(key,default)
        if type(value) is not int or not 1<=value<=maximum:raise ValueError(key+' 必须为合法的正整数')
    channels=c.get('discovery_channels',[])
    if not isinstance(channels,list) or any(x not in ('oled_topic','seed_related','arxiv','chemrxiv') for x in channels):raise ValueError('检索通道配置不合法')
    policy=c.get('fetch_pipeline',{})
    validate_fetch_capacity(policy)
    if policy.get('fast_task_timeout_seconds',65)<20 or policy.get('fallback_task_timeout_seconds',110)<20:raise ValueError('拉取任务总预算须至少 20 秒，预留验证与落盘时间')
    return c


def validate_fetch_capacity(policy):
    """Static and applied runtime limits share the authorized total of 150."""
    for field,minimum,maximum in [('download_workers',1,150),('fallback_workers',0,149),
                                  ('source_workers',1,8),('seed_workers',1,10),('topic_workers',1,4)]:
        value=policy.get(field,1)
        if type(value) is not int or not minimum<=value<=maximum:
            raise ValueError('拉取并发超出范围：'+field)
    if policy.get('download_workers',1)+policy.get('fallback_workers',1)>150:
        raise ValueError('直链与回退总并发不能超过150')


class Catalog:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        from fetch.api import fetch_timing__install as install
        from fetch.api import manual_seed_lineage__install as install_lineage
        from .schema_cache import signature,ready,record
        fingerprint,required=signature((Catalog.__init__,install,install_lineage))
        if self.path.is_file():
            with self.connect() as db:
                if ready(db,fingerprint,required):return
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript("""
            CREATE TABLE IF NOT EXISTS papers(
              id TEXT PRIMARY KEY, title TEXT NOT NULL, title_key TEXT NOT NULL,
              metadata TEXT NOT NULL, seed INTEGER NOT NULL DEFAULT 0,
              candidate_order INTEGER, decision TEXT NOT NULL DEFAULT 'unreviewed',
              acquisition TEXT NOT NULL DEFAULT 'not_attempted', asset_path TEXT,
              asset_hash TEXT, assessment TEXT, card_path TEXT, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS identifiers(
              kind TEXT NOT NULL, value TEXT NOT NULL, paper_id TEXT NOT NULL REFERENCES papers(id),
              PRIMARY KEY(kind,value));
            CREATE TABLE IF NOT EXISTS discoveries(
              paper_id TEXT REFERENCES papers(id), reason TEXT NOT NULL,
              PRIMARY KEY(paper_id,reason));
            CREATE TABLE IF NOT EXISTS jobs(
              id TEXT PRIMARY KEY, kind TEXT NOT NULL, paper_id TEXT, payload TEXT NOT NULL,
              state TEXT NOT NULL DEFAULT 'queued', error TEXT NOT NULL DEFAULT '',
              attempts INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL, updated TEXT NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS one_active_job ON jobs(kind,ifnull(paper_id,''))
              WHERE state IN ('queued','running','waiting_storage');
            CREATE TABLE IF NOT EXISTS events(
              id INTEGER PRIMARY KEY, paper_id TEXT, kind TEXT NOT NULL, payload TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs(
              id TEXT PRIMARY KEY, created TEXT NOT NULL, result TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS auto_selections(
              paper_id TEXT PRIMARY KEY REFERENCES papers(id), window INTEGER NOT NULL,
              evidence TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS auto_selection_checks(paper_id TEXT PRIMARY KEY,reason TEXT NOT NULL,updated TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS daily_runs(day TEXT PRIMARY KEY,job_id TEXT NOT NULL,created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS source_cursors(key TEXT PRIMARY KEY,position INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS source_progress(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS discovery_pending(key TEXT PRIMARY KEY,record TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'pending',retry_at REAL NOT NULL DEFAULT 0,error TEXT NOT NULL DEFAULT '');
            CREATE INDEX IF NOT EXISTS event_paper_kind ON events(paper_id,kind,id);
            CREATE INDEX IF NOT EXISTS paper_title_key ON papers(title_key);
            CREATE INDEX IF NOT EXISTS job_state_kind ON jobs(state,kind,created);
            CREATE INDEX IF NOT EXISTS pending_retry ON discovery_pending(state,retry_at);
            CREATE TRIGGER IF NOT EXISTS fetch_done_requires_asset_base AFTER UPDATE OF state ON jobs
            WHEN NEW.kind IN ('acquire','acquire_fallback') AND NEW.state='done'
              AND NOT EXISTS(SELECT 1 FROM papers p WHERE p.id=NEW.paper_id AND p.acquisition='available' AND p.asset_path IS NOT NULL)
            BEGIN
              UPDATE jobs SET state='deferred',error=CASE WHEN error='' THEN '尚无原文资产，不能标记获取成功' ELSE error END
              WHERE id=NEW.id AND state='done';
            END;
            CREATE TRIGGER IF NOT EXISTS preserve_removed_seeds AFTER UPDATE OF seed ON papers
            WHEN NEW.seed=1 AND coalesce(json_extract(NEW.metadata,'$.user_seed_disabled'),0)=1
            BEGIN
              UPDATE papers SET seed=0,metadata=json_set(metadata,'$.selected_as_seed',json('false')) WHERE id=NEW.id;
            END;
            CREATE TRIGGER IF NOT EXISTS preserve_explicit_seed_membership AFTER UPDATE OF seed ON papers
            WHEN NEW.seed=1 AND NOT coalesce(json_extract(NEW.metadata,'$.selected_as_seed'),0)
              AND NOT coalesce(json_extract(NEW.metadata,'$.is_correction'),0)
            BEGIN
              UPDATE papers SET seed=0 WHERE id=NEW.id;
            END;
            """)
            # Seed compatibility guards preserve explicit human seed intent; centralized here.
            # Migrate legacy business triggers to explicit Python transitions.
            db.execute('DROP TRIGGER IF EXISTS seed_control_compat')
            db.executescript("""
            CREATE TABLE IF NOT EXISTS catalog_revision(id INTEGER PRIMARY KEY CHECK(id=1),value INTEGER NOT NULL);
            INSERT OR IGNORE INTO catalog_revision VALUES(1,0);
            """)
            for table in ('papers','jobs','events','runs','auto_selection_checks'):
                for operation in ('INSERT','UPDATE','DELETE'):
                    name='revision_'+table+'_'+operation.lower()
                    db.execute(f'CREATE TRIGGER IF NOT EXISTS {name} AFTER {operation} ON {table} BEGIN UPDATE catalog_revision SET value=value+1 WHERE id=1; END')

        install(self)
        install_lineage(self)
        with self.connect() as db:record(db,fingerprint)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.create_function("unicode_fold",1,lambda v:__import__("unicodedata").normalize("NFKC",str(v or "")).casefold(),deterministic=True)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def upsert(self, record, reason="", seed=False, candidate=False):
        record = dict(record)
        if seed and not record.get('is_correction'):record.setdefault('selected_as_seed',True)
        for field in ('source','channels','pdf_urls'):
            if field in record:
                value=record[field]
                record[field]=[value] if isinstance(value,str) else list(value or [])
        record['doi'] = doi(record.get('doi'))
        if not str(record.get('title', '')).strip():
            raise ValueError('论文缺少题名')
        ids = [(k, str(record[k])) for k in ('doi', 'openalex_id', 'semantic_scholar_id','arxiv_id') if record.get(k)]
        family=re.sub(r'(?:-v|\.v|/v)\d+$','',record['doi']) if record['doi'].startswith('10.26434/chemrxiv') else ''
        if family:ids.append(('chemrxiv_family',family))
        key = title_key(record['title'])
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            matches = {r['paper_id'] for k,v in ids for r in db.execute('SELECT paper_id FROM identifiers WHERE kind=? AND value=?',(k,v))}
            if len(matches)>1:
                raise ValueError('来源身份冲突，需要人工合并')
            existing = db.execute('SELECT * FROM papers WHERE id=?',(next(iter(matches)),)).fetchone() if matches else None
            if existing is None:
                # Only merge title matches when known DOIs do not conflict.
                rows = db.execute('SELECT * FROM papers WHERE title_key=?',(key,)).fetchall()
                rows = [r for r in rows if not (record['doi'] and json.loads(r['metadata']).get('doi') and record['doi']!=json.loads(r['metadata'])['doi'])]
                if len(rows)>1:raise ValueError('题名对应多个身份，需人工核对，拒绝自动新建重复记录')
                if len(rows)==1:
                    existing=rows[0]
            pid = existing['id'] if existing else str(uuid.uuid4())
            data = json.loads(existing['metadata']) if existing else {}
            version_change=bool(family and re.sub(r'(?:-v|\.v|/v)\d+$','',data.get('doi',''))==family)
            if version_change:
                def version(identifier):
                    match=re.search(r'(?:-v|\.v|/v)(\d+)$',identifier)
                    return int(match[1]) if match else 0
                if version(data.get('doi',''))>version(record['doi']):
                    record={**record,**{k:v for k,v in data.items() if k not in {'channels','source','pdf_urls'}}}
                    key=title_key(record['title'])
            arxiv_publication=bool(record.get('arxiv_id') and record.get('arxiv_id')==data.get('arxiv_id') and data.get('doi','').startswith('10.48550/arxiv.'))
            if record.get('arxiv_id') and record.get('arxiv_id')==data.get('arxiv_id'):
                old=re.search(r'v(\d+)$',data.get('arxiv_version_id',''))
                incoming=re.search(r'v(\d+)$',record.get('arxiv_version_id',''))
                if old and incoming and int(old[1])>int(incoming[1]):
                    record={**record,**{k:v for k,v in data.items() if k not in {'channels','source','pdf_urls'}}}
                    key=title_key(record['title'])
            if data.get('doi') and record['doi'] and data['doi']!=record['doi'] and not (version_change or arxiv_publication):
                raise ValueError('相同来源身份对应冲突 DOI，需要人工核对')
            for k,v in record.items():
                if v not in (None,'',[]):
                    if k=='abstract' and len(data.get(k,'') or '')>len(v) and record.get('abstract_authoritative') is not True:
                        continue
                    if k in {'pdf_urls','source','channels','discovered_from_seed_dois'}:
                        old=data.get(k,[])
                        old=[old] if isinstance(old,str) else list(old or [])
                        v=list(dict.fromkeys(old+v))
                    data[k]=v
            order=existing['candidate_order'] if existing else None
            if candidate and order is None and not (seed or (existing and existing['seed'])):
                order=db.execute('SELECT coalesce(max(candidate_order),0)+1 FROM papers').fetchone()[0]
            seed_member=bool((seed or (existing and existing['seed'])) and (data.get('is_correction') or data.get('selected_as_seed')) and not data.get('user_seed_disabled'))
            if existing:
                db.execute('UPDATE papers SET title=?,title_key=?,metadata=?,seed=?,candidate_order=? WHERE id=?',
                           (data['title'],key,json.dumps(data,ensure_ascii=False),int(seed_member),order,pid))
            else:
                db.execute('INSERT INTO papers(id,title,title_key,metadata,seed,candidate_order,created) VALUES(?,?,?,?,?,?,?)',
                           (pid,data['title'],key,json.dumps(data,ensure_ascii=False),int(seed_member),order,now()))
            for k,v in ids:
                db.execute('INSERT OR IGNORE INTO identifiers VALUES(?,?,?)',(k,v,pid))
            if reason:
                db.execute('INSERT OR IGNORE INTO discoveries VALUES(?,?)',(pid,reason))
            from fetch.api import manual_seed_lineage__record_origin as record_origin
            record_origin(db,pid,record,reason)
            return pid

    def find_doi(self,value):
        key=doi(value)
        if not key:return None
        with self.connect() as db:
            row=db.execute("SELECT paper_id FROM identifiers WHERE kind='doi' AND value=?",(key,)).fetchone()
        return row['paper_id'] if row else None

    def get(self,pid):
        with self.connect() as db:
            row=db.execute('SELECT * FROM papers WHERE id=?',(pid,)).fetchone()
            if not row:
                raise KeyError('论文不存在')
            result=dict(row)
            result['metadata']=json.loads(result['metadata'])
            result['assessment']=json.loads(result['assessment']) if result['assessment'] else None
            result['reasons']=[r[0] for r in db.execute('SELECT reason FROM discoveries WHERE paper_id=?',(pid,))]
            pending=db.execute("SELECT payload FROM events WHERE paper_id=? AND kind='acquisition_pending' ORDER BY id DESC LIMIT 1",(pid,)).fetchone()
            result['acquisition_detail']=json.loads(pending[0]) if pending and result['acquisition']!='available' else None
            automatic=db.execute('SELECT evidence,window FROM auto_selections WHERE paper_id=?',(pid,)).fetchone()
            result['automatic_selection']=dict(evidence=json.loads(automatic['evidence']),window=automatic['window']) if automatic else None
            gate=db.execute('SELECT reason FROM auto_selection_checks WHERE paper_id=?',(pid,)).fetchone()
            result['automatic_gate']=gate[0] if gate else None
            return result

    def list(self):
        with self.connect() as db:
            rows=[dict(r) for r in db.execute('SELECT * FROM papers ORDER BY seed DESC,candidate_order,created')]
            reasons={};pending={};automatic={}
            for r in db.execute('SELECT paper_id,reason FROM discoveries'):reasons.setdefault(r['paper_id'],[]).append(r['reason'])
            for r in db.execute("SELECT e.paper_id,e.payload FROM events e JOIN (SELECT paper_id,max(id) id FROM events WHERE kind='acquisition_pending' GROUP BY paper_id) latest ON e.id=latest.id"):
                pending[r['paper_id']]=json.loads(r['payload'])
            for r in db.execute('SELECT * FROM auto_selections'):
                automatic[r['paper_id']]={'evidence':json.loads(r['evidence']),'window':r['window']}
            gates={r['paper_id']:r['reason'] for r in db.execute('SELECT * FROM auto_selection_checks')}
        for r in rows:
            r['metadata']=json.loads(r['metadata']);r['assessment']=json.loads(r['assessment']) if r['assessment'] else None
            r['reasons']=reasons.get(r['id'],[]);r['acquisition_detail']=pending.get(r['id']) if r['acquisition']!='available' else None
            r['automatic_selection']=automatic.get(r['id'])
            r['automatic_gate']=gates.get(r['id'])
        return rows

    def recheck_scope(self,limit=200):
        from fetch.api import preprints__relevant as relevant, preprints__RELEVANCE_POLICY as RELEVANCE_POLICY
        with self.connect() as db:
            rows=[dict(r) for r in db.execute("SELECT key,record FROM discovery_pending WHERE state='excluded' AND error!='人工忽略' AND coalesce(json_extract(record,'$.scope_policy'),'')!=? ORDER BY rowid LIMIT ?",(RELEVANCE_POLICY,limit))]
            for row in rows:
                record=json.loads(row['record']);record['scope_policy']=RELEVANCE_POLICY
                accepted=relevant(record['title']+' '+(record.get('abstract') or ''))
                db.execute('UPDATE discovery_pending SET record=?,state=?,retry_at=?,error=? WHERE key=?',(json.dumps(record,ensure_ascii=False),'pending' if accepted else 'excluded',__import__('time').time()+__import__('random').uniform(0,300),'重新核对领域政策 '+RELEVANCE_POLICY,row['key']))
        return len(rows)

    def update(self,pid,**fields):
        allowed={'acquisition','asset_path','asset_hash','assessment','card_path'}
        if not fields.keys()<=allowed:
            raise ValueError('不允许修改这些字段')
        with self.connect() as db:
            for key,value in fields.items():
                if key=='assessment':
                    value=json.dumps(value,ensure_ascii=False)
                db.execute(f'UPDATE papers SET {key}=? WHERE id=?',(value,pid))

    def event(self,pid,kind,payload):
        with self.connect() as db:
            db.execute('INSERT INTO events(paper_id,kind,payload,created) VALUES(?,?,?,?)',(pid,kind,json.dumps(payload,ensure_ascii=False),now()))

    def decide(self,pid,decision):
        if decision not in {'unreviewed','keep','later','reject','deep_read','original_read'}:
            raise ValueError('非法阅读决定')
        self.get(pid)
        with self.connect() as db:
            db.execute('UPDATE papers SET decision=? WHERE id=?',(decision,pid))
            db.execute('INSERT INTO events(paper_id,kind,payload,created) VALUES(?,?,?,?)',(pid,'human_decision',json.dumps({'decision':decision}),now()))
            if decision=='reject':
                db.execute("UPDATE jobs SET state='cancelled',updated=? WHERE paper_id=? AND kind IN ('acquire','import','discover','acquire_fallback') AND state IN ('queued','waiting_storage')",(now(),pid))

    def set_seed(self,pid,enabled):
        if type(enabled) is not bool:raise ValueError('种子状态必须为布尔值')
        paper=self.get(pid)
        if paper['metadata'].get('is_correction') or not (paper['seed'] or paper['card_path'] or paper['decision'] in {'deep_read','original_read'}):
            raise ValueError('只能从精读库选择种子，勘误不参与检索展开')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT metadata FROM papers WHERE id=?',(pid,)).fetchone()
            data=json.loads(row[0]);data.update(selected_as_seed=enabled,user_seed_disabled=not enabled)
            db.execute('UPDATE papers SET seed=?,metadata=? WHERE id=?',(int(enabled),json.dumps(data,ensure_ascii=False),pid))
            db.execute('INSERT INTO events(paper_id,kind,payload,created) VALUES(?,?,?,?)',(pid,'human_seed_change',json.dumps({'seed_id':pid,'seed_action':'add' if enabled else 'remove'}),now()))
            if not enabled:db.execute("UPDATE jobs SET state='cancelled',updated=? WHERE kind='discover' AND paper_id=? AND state='queued' AND json_extract(payload,'$.trigger')='seed_added'",(now(),pid))
            jid=str(uuid.uuid4())
            db.execute('INSERT INTO jobs(id,kind,paper_id,payload,state,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,'seed_control',pid,json.dumps({'seed_action':'add' if enabled else 'remove'}),'done',now(),now()))
            if enabled and not db.execute("SELECT 1 FROM jobs WHERE kind='discover' AND paper_id=? AND state IN ('queued','running','waiting_storage')",(pid,)).fetchone():
                db.execute('INSERT INTO jobs(id,kind,paper_id,payload,created,updated) VALUES(?,?,?,?,?,?)',(str(uuid.uuid4()),'discover',pid,json.dumps({'seed_id':pid,'trigger':'seed_added'}),now(),now()))
        return {'seed':enabled,'job_id':jid}

    def enqueue(self,kind,pid=None,payload=None):
        if kind not in FETCH_KINDS:
            raise ValueError('此类型不能进入拉取队列')
        if kind=='discover' and (payload or {}).get('seed_action') in ('add','remove'):
            result=self.set_seed(payload['seed_id'],payload['seed_action']=='add')
            return result['job_id']
        if pid:
            self.get(pid)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            existing=db.execute("SELECT id FROM jobs WHERE kind=? AND ifnull(paper_id,'')=? AND state IN ('queued','running','waiting_storage','waiting_workflow') ORDER BY created LIMIT 1",(kind,pid or '')).fetchone()
            if existing:return existing[0]
            jid=str(uuid.uuid4())
            try:
                db.execute('INSERT INTO jobs(id,kind,paper_id,payload,created,updated) VALUES(?,?,?,?,?,?)',
                           (jid,kind,pid,json.dumps(payload or {},ensure_ascii=False),now(),now()))
            except sqlite3.IntegrityError:
                row=db.execute("SELECT id FROM jobs WHERE kind=? AND ifnull(paper_id,'')=? AND state IN ('queued','running','waiting_storage')",(kind,pid or '')).fetchone()
                if not row:
                    raise
                jid=row[0]
            return jid

    def enqueue_daily(self,day):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT job_id FROM daily_runs WHERE day=?',(day,)).fetchone()
            if previous:return {'job_id':previous[0],'already_scheduled':True}
            active=db.execute("SELECT id,payload FROM jobs WHERE kind='discover' AND paper_id IS NULL AND state IN ('queued','running','waiting_storage')").fetchone()
            if active and json.loads(active['payload']).get('seed_id'):
                return {'busy':True,'message':'关联检索正在进行，本日全通道检索尚未登记'}
            jid=active['id'] if active else str(uuid.uuid4())
            if not active:
                db.execute('INSERT INTO jobs(id,kind,payload,created,updated) VALUES(?,?,?,?,?)',(jid,'discover',json.dumps({'scheduled_day':day}),now(),now()))
            db.execute('INSERT INTO daily_runs VALUES(?,?,?)',(day,jid,now()))
            return {'job_id':jid,'already_scheduled':False}

    def jobs_page(self,limit=100):
        if not 1<=limit<=200:raise ValueError("任务分页参数不合法")
        with self.connect() as db:return [dict(r) for r in db.execute("SELECT * FROM jobs ORDER BY CASE WHEN state='running' THEN 0 WHEN state='queued' THEN 1 WHEN state IN ('failed','partial') THEN 2 ELSE 3 END,created DESC LIMIT ?",(limit,))]

    def jobs(self):
        with self.connect() as db:
            jobs=[dict(r) for r in db.execute("SELECT * FROM jobs WHERE state IN ('queued','running','waiting_storage','failed','partial') OR id IN (SELECT id FROM jobs ORDER BY created DESC LIMIT 200) ORDER BY CASE WHEN state IN ('failed','partial') THEN 0 WHEN state IN ('running','waiting_storage') THEN 1 WHEN state='queued' THEN 2 ELSE 3 END,created DESC")]
            recovered={r[0]:r[1] for r in db.execute("SELECT json_extract(payload,'$.old_job_id'),json_extract(payload,'$.job_id') FROM events WHERE kind='reading_policy_job' ORDER BY id")}
            for job in jobs:
                if job['id'] in recovered:job['recovered_by']=recovered[job['id']]
            return jobs

    def claim(self,kinds=None):
        kinds = FETCH_KINDS if kinds is None else tuple(k for k in kinds if k in FETCH_KINDS)
        if not kinds:
            return None
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            where=' AND kind IN ('+','.join('?' for _ in kinds)+')'
            row=db.execute("SELECT * FROM jobs WHERE state='queued'"+where+" ORDER BY created LIMIT 1",kinds).fetchone()
            if row:
                db.execute("UPDATE jobs SET state='running',attempts=attempts+1,updated=? WHERE id=?",(now(),row['id']))
                result=dict(row);result['payload']=json.loads(result['payload']);return result

    def finish(self,jid,state,error=''):
        with self.connect() as db:
            if state == 'done':
                query = """SELECT j.paper_id, p.acquisition, p.asset_path
                           FROM jobs j LEFT JOIN papers p ON p.id=j.paper_id
                           WHERE j.id=? AND j.kind IN ('acquire','acquire_fallback')"""
                asset = db.execute(query, (jid,)).fetchone()
                if asset:
                    available = (asset['acquisition'] == 'available' and asset['asset_path']
                                 and Path(asset['asset_path']).is_file())
                    db.execute('BEGIN IMMEDIATE')
                    current = db.execute(query, (jid,)).fetchone()
                    if not available or current != asset:
                        state = 'deferred'
                        error = error or '已登记的原文文件不可用或已变更，暂缓确认获取成功'
                        if current and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fetch_targets'").fetchone():
                            if db.execute("SELECT 1 FROM fetch_targets WHERE paper_id=? AND state='terminal'", (current['paper_id'],)).fetchone():
                                state = 'needs_manual'
            changed = db.execute("UPDATE jobs SET state=?,error=?,updated=? WHERE id=? AND kind IN ('discover','acquire','acquire_fallback','import')",
                                 (state,error[:2000],now(),jid)).rowcount
            if not changed:
                return None
            row = db.execute('SELECT state FROM jobs WHERE id=?', (jid,)).fetchone()
            return row['state'] if row else None

    def recover(self,kinds=None):
        kinds = FETCH_KINDS if kinds is None else tuple(k for k in kinds if k in FETCH_KINDS)
        if not kinds:
            return
        # Called only after acquiring the exclusive worker lock; no other worker is alive.
        with self.connect() as db:
            where=' AND kind IN ('+','.join('?' for _ in kinds)+')'
            db.execute("UPDATE jobs SET state='failed',error='上次进程中断；已保存检查点，可恢复重试',updated=? WHERE state='running'"+where,(now(),*kinds))

    def cursors(self):
        with self.connect() as db:
            result={r['key']:r['position'] for r in db.execute('SELECT * FROM source_cursors')}
            result.update({r['key']:json.loads(r['value']) for r in db.execute('SELECT * FROM source_progress')})
            return result

    def retain_discovery(self,records,positions):
        """Persist the entire page before advancing each successful query cursor."""
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for record in records:
                if not isinstance(record,dict) or not isinstance(record.get('title'),str) or not record['title'].strip():continue
                record=dict(record)
                key=doi(record.get('doi')) or title_key(record['title'])
                try:
                    for field in ('pdf_urls','channels','discovery_reasons','discovered_from_seed_dois'):
                        value=record.get(field) or []
                        value=[value] if isinstance(value,str) else value
                        if not isinstance(value,list) or any(not isinstance(item,str) for item in value):raise ValueError('列表字段格式异常：'+field)
                        record[field]=value
                except ValueError as exc:
                    db.execute("INSERT INTO discovery_pending(key,record,state,error) VALUES(?,?,'quarantined',?) ON CONFLICT(key) DO NOTHING",(key,json.dumps(record,ensure_ascii=False),str(exc)))
                    continue
                old=db.execute('SELECT record FROM discovery_pending WHERE key=?',(key,)).fetchone()
                if old and not doi(record.get('doi')):
                    prior=json.loads(old[0]);conflict=any(prior.get(k) and record.get(k) and prior[k]!=record[k] for k in ('arxiv_id','openalex_id','semantic_scholar_id'))
                    if conflict:
                        import hashlib
                        quarantine=key+':conflict:'+hashlib.sha256(json.dumps(record,sort_keys=True).encode()).hexdigest()[:16]
                        db.execute("INSERT OR IGNORE INTO discovery_pending(key,record,state,error) VALUES(?,?,'quarantined','相同题名存在不兼容身份；原记录保留')",(quarantine,json.dumps(record,ensure_ascii=False)))
                        continue
                changed=False
                new_pdf=False
                if old:
                    previous=json.loads(old[0])
                    incoming=record
                    record={**previous,**{k:v for k,v in incoming.items() if v not in (None,'',[])}}
                    if len(previous.get('abstract') or '')>len(record.get('abstract') or '') and incoming.get('abstract_authoritative') is not True:record['abstract']=previous['abstract']
                    changed=bool(record.get('arxiv_version_id') and record.get('arxiv_version_id')!=previous.get('arxiv_version_id'))
                    new_pdf=bool(set(record.get('pdf_urls') or [])-set(previous.get('pdf_urls') or []))
                    for field in ('pdf_urls','channels','discovery_reasons','discovered_from_seed_dois'):
                        prior=previous.get(field) or []
                        prior=[prior] if isinstance(prior,str) else prior
                        record[field]=list(dict.fromkeys(prior+(record.get(field) or [])))
                db.execute('INSERT INTO discovery_pending(key,record) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET record=excluded.record',(key,json.dumps(record,ensure_ascii=False)))
                if changed:db.execute("UPDATE discovery_pending SET state='pending',retry_at=0 WHERE key=?",(key,))
                elif new_pdf:db.execute("UPDATE discovery_pending SET retry_at=0 WHERE key=? AND state='pending'",(key,))
            for key,position in positions.items():
                if isinstance(position,(dict,list,str)):
                    db.execute('INSERT INTO source_progress VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps(position)))
                else:
                    db.execute('INSERT INTO source_cursors VALUES(?,?) ON CONFLICT(key) DO UPDATE SET position=excluded.position',(key,position))

    def pending_discovery(self,at=None):
        import time
        with self.connect() as db:
            return [(r['key'],json.loads(r['record'])) for r in db.execute("SELECT key,record FROM discovery_pending WHERE state='pending' AND retry_at<=? ORDER BY rowid",(time.time() if at is None else at,))]

    def pending_result(self,key,state='done',error='',retry_at=0):
        with self.connect() as db:db.execute('UPDATE discovery_pending SET state=?,error=?,retry_at=? WHERE key=?',(state,error,retry_at,key))

    def retry(self,jid):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
            if not row or row['kind'] not in FETCH_KINDS or row['state'] not in {'failed','waiting_storage','partial'}:
                raise ValueError('此任务不可重试')
            active=db.execute("SELECT id FROM jobs WHERE kind=? AND paper_id IS ? AND id!=? AND state IN ('queued','running','waiting_storage','waiting_workflow')",(row['kind'],row['paper_id'],jid)).fetchone()
            if active:raise ValueError('同类型任务已经排队或正在运行，历史失败记录保留')
            db.execute("UPDATE jobs SET state='queued',error='',updated=? WHERE id=?",(now(),jid))
