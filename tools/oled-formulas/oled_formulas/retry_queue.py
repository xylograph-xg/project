"""Persistent FIFO for failed display batches. Only the exclusive App owner writes."""
import time

from core.api import control__read_record as read, services__atomic_json as write
from .formula_only import digest
from .legacy_receipts import historical_slot_receipt


def init(db):
    with db:
        db.execute("""create table if not exists retry_queue(
            ticket integer primary key autoincrement, batch integer unique not null,
            ready real not null, blocked text, failure text)""")
        db.execute("""delete from retry_queue where batch in
                      (select id from batches where state not in ('review','held'))""")


def enqueue(db, output, traces, *, batch=None):
    """Reconcile missed transitions after restart. Never rotate a waiting ticket."""
    rows = db.execute("""select id,state,reason from batches b
        where state in ('review','held') and (? is null or id=?)
        and not exists(select 1 from retry_queue where batch=b.id)
        order by id""", (batch,batch)).fetchall()
    if not rows:
        return
    try:
        complete = traces.refresh()
    except (OSError,ValueError):
        complete = False
    ready = time.time() + (60 if batch is not None else 0)
    with db:
        for n,state,reason in rows:
            folder = output/'batches'/f'{n:06d}'
            try:
                block = check(db,output,folder,n,state,reason,traces if complete else None)
            except (KeyError,TypeError,ValueError,OSError) as exc:
                block = str(exc)[:250]
            db.execute('insert into retry_queue(batch,ready,blocked,failure) values(?,?,?,?)',
                       (n,ready,block,reason))


def check(db,output,folder,n,state,reason,traces):
    if 'OLED 范围' in (reason or ''):
        return 'OLED 范围排除'
    if not (folder/'packet.json').is_file() or not (folder/'batch.zip').is_file():
        return '冻结材料缺失'
    if db.execute('select 1 from outputs where batch=?',(n,)).fetchone():
        return '已有发布记录'
    rec = read(folder/'attempt.json')
    job = read(folder/'app-job.json')
    if rec.get('state')=='raw_saved':
        if (rec.get('job_id')==f'formula-display-{n}' and rec.get('temporary') is True
                and rec.get('zip_sha256')==read(folder/'packet.json')['sha256']
                and rec.get('raw_sha256')==digest(folder/'response.txt')
                and rec.get('app_job')==job.get('key')):
            return None
        return '原始回执不匹配'
    if db.execute('select 1 from pending_collections where batch=?',(n,)).fetchone():
        return '仍在收件'
    if not job and rec.get('state')=='submitted' and state=='review':
        status = read(folder/'status.json')
        obs = status.get('observation') or {}
        if (rec.get('job_id')==f'formula-display-{n}' and rec.get('temporary') is True
                and rec.get('zip_sha256')==read(folder/'packet.json')['sha256']
                and status.get('target') and status['target']==rec.get('window_target')
                and (folder/'terminal-answer-dom.json').is_file()):
            if (status.get('state')=='terminal_without_text' and obs.get('terminal_complete')
                    and obs.get('streaming') is False and obs.get('answer_characters')==[]):
                return None
            if status.get('state')=='stopped_answer_review' and read(folder/'stopped-answer.json').get('text'):
                return None
    if job and not rec and state=='review':
        if any((folder/p).exists() for p in ('response.txt','records.jsonl','attempt.json')):
            return '原始回执不完整'
        if (reason or '').startswith('App 回执待核对：'):
            code = reason.split('：',1)[1]
            if code in ('missing_successful_command','incomplete_or_inconsistent_answer','session_inspection_busy','app_account_or_attachment_quota',
                        'FileNotFoundError','PermissionError','OSError') or code.startswith('cli_exit_'):
                return None
        return '无确定失败终态'
    if state=='held' and not job and traces and not any(
            (folder/p).exists() for p in ('response.txt','records.jsonl','app-job.json')):
        events = traces.events.get(f'formula-display-{n}',[])
        if rec and historical_slot_receipt({},output,n,state,rec.get('window_target'),rec):
            # A finished attachment upload is not a prompt submission. Require
            # the archived pre-click release AND exactly one matching upload.
            if not events:
                return None
            if len(events)==2:
                first,last = events
                binding = dict(job_id=rec['job_id'],target_id=rec['window_target'],
                               zip_sha256=rec['zip_sha256'],owner_pid=read(folder/'status.json')['pid'])
                if (first.get('event')=='upload_started' and last.get('event')=='upload_finished'
                        and first.get('upload_attempt_id') and first['upload_attempt_id']==last.get('upload_attempt_id')
                        and last.get('result') in ('ok','failed') and last.get('zip_identity_mismatch') is False
                        and all(e.get(k)==v for e in events for k,v in binding.items())):
                    return None
        status = read(folder/'status.json')
        if (not events and not (folder/'attempt.json').exists() and status.get('state')=='blocked'
                and status.get('reason')==reason and status.get('pid') and
                (status.get('last') or {}).get('state') in ('checking_account','checking_model')):
            return None
    return '未证实可重投'


def candidates(db, limit):
    return db.execute("""select b.id,b.state,r.ticket from batches b
        join formula_paper_order p on p.batch=b.id
        left join retry_queue r on r.batch=b.id
        where b.state in ('app_queued','app_prepared') or
        (b.state in ('held','review') and r.blocked is null and r.ready<=?)
        order by case b.state when 'app_prepared' then 0 when 'app_queued' then 1 else 2 end,
        r.ticket,p.first_batch,b.id limit ?""",(time.time(),limit)).fetchall()


def reopen(client,db,folder,batch,ticket):
    """Journal before moving files. An interrupted move resumes with the same ticket."""
    if db.execute('select 1 from outputs where batch=?',(batch,)).fetchone():
        raise ValueError('已有发布记录')
    row = db.execute('''select r.failure from retry_queue r join batches b on b.id=r.batch
        where r.batch=? and r.ticket=? and r.blocked is null and b.state in ('held','review')
        and b.reason is r.failure''',(batch,ticket)).fetchone()
    if not row:
        raise ValueError('批次或重试顺序变化')
    packet = read(folder/'packet.json')
    if packet.get('batch')!=batch or packet.get('sha256')!=digest(folder/'batch.zip'):
        raise ValueError('冻结材料变化')
    archive = folder/'prior-results'/f'retry-{ticket}'
    archive.mkdir(parents=True,exist_ok=True)
    marker = archive/'retry.json'
    job = read(folder/'app-job.json')
    plan = read(marker)
    if not plan:
        rec = read(folder/'attempt.json')
        if not rec and any((folder/n).exists() for n in ('attempt.json','response.txt','records.jsonl')):
            raise ValueError('新回执尚未收齐')
        if rec and rec.get('app_job')!=job.get('key'):
            raise ValueError('历史请求归属变化')
        if rec and rec.get('zip_sha256')!=read(folder/'packet.json')['sha256']:
            raise ValueError('冻结批次变化')
        if rec.get('state')=='raw_saved' and rec['raw_sha256']!=digest(folder/'response.txt'):
            raise ValueError('历史回答变化')
        files = {p:digest(folder/p) for p in ('response.txt','records.jsonl','formulas.jsonl','attempt.json')
                 if (folder/p).is_file()}
        plan = dict(files=files,key=job.get('key'),raw=rec.get('raw_sha256'),
                    failure=row[0])
        if job:
            plan['updated'] = client.get(job['key'])['updated']
        write(marker,plan)
    if not plan['raw'] and db.execute('select 1 from pending_collections where batch=?',(batch,)).fetchone():
        raise ValueError('仍在收件')
    if plan['key']:
        key = plan['key']
        if key!=job['key'] or key!=f"oled-{batch}-{read(folder/'packet.json')['sha256']}":
            raise ValueError('重试键与冻结批次不一致')
        if client.get(key)['state']!='queued':
            client.retry_guarded(key,updated=plan['updated'],rejected_sha256=plan['raw'])
    for name,sha in plan['files'].items():
        if name not in ('response.txt','records.jsonl','formulas.jsonl','attempt.json'):
            raise ValueError('归档文件名异常')
        src,dest = folder/name,archive/name
        if dest.exists():
            if src.exists() or digest(dest)!=sha:
                raise ValueError('历史归档冲突')
        elif digest(src)==sha:
            src.rename(dest)
        else:
            raise ValueError('历史记录变化')
    with db:
        if plan['raw']:
            db.execute('delete from pending_collections where batch=?',(batch,))
