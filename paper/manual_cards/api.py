"""Local queue for explicitly selected library originals."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from zoneinfo import ZoneInfo

from . import library, materials

CATALOG = (Path(__file__).resolve().parents[1] / 'infrastructure/data/catalog.sqlite3').resolve()
ROOT = CATALOG.parent / 'manual-cards'
LABELS = dict(awaiting_si='已排队 · 核对补充材料', prepared='已备料', ready='等待制卡', queued='等待制卡', sending='正在制卡', done='已完成', review='等待自动续投')
ZONE = ZoneInfo('Asia/Shanghai')


@contextlib.contextmanager
def database(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(root/'queue.sqlite3', timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (key TEXT PRIMARY KEY, paper TEXT, title TEXT, parts TEXT,
                      step INTEGER DEFAULT 0, state TEXT, ticket INTEGER, detail TEXT DEFAULT '')""")
        db.execute("CREATE TABLE IF NOT EXISTS quota (id INTEGER PRIMARY KEY CHECK(id=1), reset REAL, detail TEXT)")
        db.execute("""CREATE TABLE IF NOT EXISTS retries (
                      key TEXT PRIMARY KEY, failures INTEGER NOT NULL, retry_at REAL NOT NULL)""")
        with db:
            yield db


def plan(paper, catalog=CATALOG, root=ROOT):
    with contextlib.closing(sqlite3.connect(catalog.as_uri()+'?mode=ro', uri=True)) as db:
        row = db.execute("""SELECT p.title,m.source_path,m.input_hash,p.asset_path FROM manual_seed_roots m
                         JOIN papers p ON p.id=m.paper_id WHERE m.paper_id=?""", (paper,)).fetchone()
    if not row:
        raise ValueError('这篇文献未登记为手选原件')
    title, source, fingerprint, asset = row
    key = hashlib.sha256((paper+'|'+fingerprint).encode()).hexdigest()
    with database(root) as db:
        # Retain the editable local edition of a previously unregistered original.
        if (root/fingerprint/'edition.json').is_file() and not (root/key).exists():
            key = fingerprint
        folder = root/key
        item = db.execute('SELECT parts FROM jobs WHERE key=?',(key,)).fetchone()
        if item:
            return key,json.loads(item[0])
    path = next((Path(p).expanduser() for p in (source,asset) if p and Path(p).expanduser().is_file()
                 and materials.digest(Path(p).expanduser()) == fingerprint), None)
    if path is None:
        raise ValueError('缺少指纹匹配的手选原文，请检查原件所在磁盘')
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)/'input'
        stage.mkdir()
        parts = materials.prepare(path, stage, fingerprint)
        with database(root) as db:
            db.execute('BEGIN IMMEDIATE')
            if not folder.exists():
                stage.rename(folder)
            elif key == fingerprint:
                # A reader-only edition already has the original; add its prepared segments.
                for part in parts:
                    target = folder/part['file']
                    if not target.exists():
                        (stage/part['file']).rename(target)
                    elif materials.digest(target)!=part['sha256']:
                        raise ValueError('已有分段与本次原文不一致')
            db.execute("INSERT OR IGNORE INTO jobs(key,paper,title,parts,state) VALUES(?,?,?,?,'prepared')",
                       (key,paper,title or paper,json.dumps(parts)))
    return key,parts


def enqueue(key, root=ROOT, *, wait_for_si=False):
    with database(root) as db:
        db.execute("""UPDATE jobs SET state=?,ticket=(SELECT coalesce(max(ticket),0)+1 FROM jobs)
                      WHERE key=? AND state='prepared'""",('awaiting_si' if wait_for_si else 'queued',key,))


def reset_time(detail, now):
    iso = re.search(r'\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)', detail)
    today = dt.datetime.fromtimestamp(now, ZONE)
    if iso:
        when = dt.datetime.fromisoformat(iso[0].replace('Z','+00:00'))
    else:
        # Localized wall-clock times refer to the Mac's configured UI timezone.
        relative = re.search(r'(?:in\s+(\d+)\s+(minutes?|hours?)|(?:(\d+)\s*(分钟|小时)后))',detail,re.I)
        if relative:
            count = int(relative[1] or relative[3])
            unit = (relative[2] or relative[4]).lower()
            return now+count*(3600 if unit.startswith('hour') or unit=='小时' else 60) if count>0 else None
        english = re.search(r'\b(today|tomorrow|[A-Za-z]{3,9}\s+\d{1,2}(?:,?\s+20\d{2})?)\s*,?\s*(?:at\s+)?(\d{1,2}:\d{2})\s*(am|pm)?\b',detail,re.I)
        if english:
            day,clock,period = english.groups()
            date = today
            if day.lower() in ('today','tomorrow'):
                date = today+dt.timedelta(days=int(day.lower()=='tomorrow'))
            else:
                for fmt in ('%B %d %Y','%b %d %Y','%B %d','%b %d'):
                    try:
                        parsed = dt.datetime.strptime(day.replace(',',''),fmt)
                        date = today.replace(year=parsed.year if '%Y' in fmt else today.year,month=parsed.month,day=parsed.day)
                        break
                    except ValueError:
                        continue
                else:
                    return None
            h,m = map(int,clock.split(':'))
            if h>23 or m>59 or (period and not 1<=h<=12):
                return None
            when = date.replace(hour=h if not period else h%12+12*int(period.lower()=='pm'),minute=m,second=0,microsecond=0)
            return when.timestamp() if when.timestamp()>now else None
        after_date = re.search(r'\bafter ([A-Za-z]{3,9} \d{1,2}, \d{4})(?:[.]|$)',detail,re.I)
        if after_date:
            for fmt in ('%b %d, %Y','%B %d, %Y'):
                try:
                    day = dt.datetime.strptime(after_date[1],fmt).date()+dt.timedelta(days=1)
                except ValueError:
                    continue
                probe = dt.datetime.combine(day,dt.time(),ZONE).timestamp()
                return probe if probe>now else None
        m = re.search(r'(?:(今天|今日|明天|明日)|(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日)\s*(?:的|于)?\s*(上午|下午|晚上)?\s*(\d{1,2}):(\d{2})',detail)
        if not m:
            return None
        day,year,month,date,period,hour,minute = m.groups()
        try:
            when = today+dt.timedelta(days=int(day in ('明天','明日'))) if day else today.replace(year=int(year or today.year),month=int(month),day=int(date))
            h = int(hour)
            when = when.replace(hour=h if not period else h%12+12*int(period!='上午'),minute=int(minute),second=0,microsecond=0)
        except ValueError:
            return None
    return when.timestamp() if when.timestamp()>now else None


def pending_quota(db):
    q = db.execute('SELECT reset,detail FROM quota WHERE id=1').fetchone()
    return q if q and (q[0] is None or q[0]>time.time()) else None


def snapshot(catalog=CATALOG):
    root = catalog.resolve().parent/'manual-cards'
    with contextlib.closing(sqlite3.connect(catalog.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        papers = db.execute('SELECT p.id,p.title FROM manual_seed_roots m JOIN papers p ON p.id=m.paper_id ORDER BY m.registered DESC').fetchall()
    jobs = {}
    q = None
    if (root/'queue.sqlite3').is_file():
        with database(root) as db:
            q = pending_quota(db)
            jobs = {r['paper']:r for r in db.execute('SELECT * FROM jobs ORDER BY rowid')}
    for paper,title in papers:
        r = jobs.get(paper)
        state = LABELS[r['state']] if r else '可制卡'
        detail = r['detail'] if r else ''
        action = 'plan' if not r or r['state']=='prepared' else None
        if r and r['state'] in ('done','awaiting_si'):
            from .supplements import has_new_files
            if has_new_files(root/r['key'],library.library_root()):
                state,action = '已收到新补件','plan'
        if r and r['state'] in ('ready','queued') and q and not detail.startswith('自动续投'):
            state = '等待 Extra High 制卡'
            detail = '下次检查 Pro '+dt.datetime.fromtimestamp(q[0],ZONE).strftime('%m-%d %H:%M 上海时间') if q[0] else q[1]
            action = None if q[0] else 'recheck'
        if r and r['state'] in ('ready','queued','sending'):
            parts = len(json.loads(r['parts']))
            detail = f"第 {r['step']+1}/{parts+int(parts>=4)} 轮 · "+detail
        folder = root/r['key'] if r else None
        if folder and (folder/'library-result').exists():
            folder = (folder/'library-result').resolve()
        yield dict(paper=paper,title=title or paper,state=state,detail=detail,action=action,
                   resultPath=str(folder) if folder else None)


@contextlib.contextmanager
def slot(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory/'worker.lock').open('a') as shared:
        try:
            fcntl.flock(shared,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        for i in range(5):
            with (directory/f'worker-{i}.lock').open('a') as stream:
                try:
                    fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield True
                return
        yield False


def run(root=ROOT):
    if not (root/'queue.sqlite3').is_file():
        return
    from codex_web_client.api import Client
    from oled_formulas.api import desktop_queue_directory
    with (root/'pool.lock').open('a') as owner, database(root) as db:
        try:
            fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        # A previous single-worker installation can finish its current document
        # alongside the new pool. Adopt its remaining rows only after it exits.
        with (root/'worker.lock').open('a') as legacy:
            try:
                fcntl.flock(legacy,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                db.execute("UPDATE jobs SET state='queued' WHERE state='ready'")
                db.execute("UPDATE jobs SET state='queued' WHERE state IN ('sending','review')")
                db.commit()
        binding = root.parent/'formula-only-control.json'
        directory = desktop_queue_directory(Path(json.loads(binding.read_text())['folder'])) if binding.exists() else root/'client'
        # Non-streaming HTTP also covers upload, active generation and result delivery.
        client = Client(directory, timeout=3600)
        marker = directory/'priority-document.wait'
        with ThreadPoolExecutor(max_workers=5) as pool:
            running = set()
            while True:
                ready = db.execute("SELECT count(*) " + ELIGIBLE, (time.time(),)).fetchone()[0]
                if not ready and not running:
                    marker.unlink(missing_ok=True)
                    return
                if ready and len(running)<5:
                    health = client.health()
                    available = health.get('active_browser_turns')
                    if health['ready'] and health.get('pdf_attachments') and type(available) is int:
                        marker.touch()
                        count = min(ready, 5-len(running), 5-available)
                        for _ in range(max(0,count)):
                            running.add(pool.submit(dispatch_next,root,client,directory))
                    elif not running:
                        marker.unlink(missing_ok=True)
                        return
                if not ready:
                    marker.unlink(missing_ok=True)
                if running:
                    done,_ = wait(running,timeout=1,return_when=FIRST_COMPLETED)
                    busy = False
                    for future in done:
                        running.remove(future)
                        if future.result() in ('busy','unavailable'):
                            busy = True
                    if busy:
                        time.sleep(1)
                else:
                    time.sleep(1)


ELIGIBLE = """FROM jobs LEFT JOIN retries USING(key)
              WHERE jobs.state='queued' AND coalesce(retries.retry_at, 0) <= ?"""


def dispatch_next(root, client, directory):
    with slot(directory) as acquired:
        if not acquired:
            return 'busy'
        with database(root) as db:
            db.execute('BEGIN IMMEDIATE')
            item = db.execute("SELECT jobs.* " + ELIGIBLE + " ORDER BY ticket LIMIT 1", (time.time(),)).fetchone()
            if not item:
                return
            db.execute("UPDATE jobs SET state='sending' WHERE key=?",(item['key'],))
            db.commit()
            return execute(db,item,root,client)


def recovered_receipt(path, fingerprint, summary):
    """Replay a validated answer after interruption or a failed local publication."""
    if not path.is_file():
        return None
    try:
        receipt = json.loads(path.read_text())
        if receipt.get('input_sha256', fingerprint) != fingerprint:
            raise ValueError('冻结输入已更换')
        # Older queues retained the previous synthesis in this numbered slot
        # when a new supplement was appended. It belongs to the old plan.
        archived = path.with_name(f'receipt-summary-after-{int(path.stem.split("-")[1])-1}.json')
        if not summary and archived.is_file() and archived.read_bytes() == path.read_bytes():
            raise ValueError('旧综合轮')
        if receipt['state'] != 'answered':
            raise ValueError('回答未收齐')
        materials.validate(receipt['answer'], summary)
        return receipt
    except (ValueError, TypeError, KeyError, AttributeError):
        # Keep incomplete or displaced originals for provenance.
        path.rename(path.with_name(f'{path.stem}-previous-{time.time_ns()}.json'))
        return None


def execute(db, item, root, client, *, output_library=None):
    key, step = item['key'], item['step']
    parts = json.loads(item['parts'])
    folder = root/key
    summary = step == len(parts)
    outcome = None
    try:
        pdf = None if summary else folder/parts[step]['file']
        if pdf and materials.digest(pdf)!=parts[step]['sha256']:
            raise ValueError('待发送 PDF 指纹已变化')
        prompt = materials.prompt(parts,step,folder)
        fingerprint = hashlib.sha256(json.dumps(
            [prompt, None if summary else parts[step]['sha256']], ensure_ascii=False).encode()).hexdigest()
        saved = folder/f'receipt-{step+1}.json'
        receipt = recovered_receipt(saved, fingerprint, summary)
        if receipt is None:
            profile = 'xhigh' if pending_quota(db) else 'pro'
            label = 'Sol Extra High' if profile == 'xhigh' else 'Pro'
            db.execute("UPDATE jobs SET state='sending',detail=? WHERE key=?",(label,key))
            db.commit()
            receipt = client.document_turn(prompt,pdf,profile=profile)
            outcome = receipt['state']
            if outcome=='effort_wait' and profile=='xhigh':
                # The bridge has explicitly reported the unsent Extra High turn.
                db.execute("UPDATE jobs SET detail='Sol High' WHERE key=?",(key,))
                db.commit()
                receipt = client.document_turn(prompt,pdf,profile='high')
                outcome = receipt['state']
            if outcome == 'answered':
                receipt['input_sha256'] = fingerprint
                materials.write(saved, json.dumps(receipt, ensure_ascii=False))
        else:
            outcome = receipt['state']
        if outcome=='pro_wait':
            detail = receipt['detail']
            db.execute('INSERT OR REPLACE INTO quota VALUES(1,?,?)',(reset_time(detail,time.time()),detail))
            db.execute("UPDATE jobs SET state='queued',detail=? WHERE key=?",(detail,key))
        elif receipt['state']=='unavailable':
            db.execute("UPDATE jobs SET state='queued',detail='等待桌面接收端恢复接单' WHERE key=?",(key,))
        else:
            result = materials.validate(receipt['answer'],summary)
            materials.write(folder/f'result-{step+1}.json',json.dumps(result,ensure_ascii=False))
            done = step+1 == len(parts)+int(len(parts)>=4)
            if done:
                materials.publish(folder,item['title'],parts)
                library.deliver(folder,item['title'],parts,output_library)
            db.execute('DELETE FROM retries WHERE key=?',(key,))
            db.execute("""UPDATE jobs SET state=?,step=step+1,ticket=(SELECT max(ticket)+1 FROM jobs),detail=''
                          WHERE key=?""",('done' if done else 'queued',key))
    except Exception as exc:
        previous = db.execute('SELECT failures FROM retries WHERE key=?', (key,)).fetchone()
        failures = 1 + (previous[0] if previous else 0)
        delay = min(600, 30 * 2 ** min(failures-1, 5))
        db.execute('INSERT OR REPLACE INTO retries VALUES(?,?,?)',(key,failures,time.time()+delay))
        db.execute("""UPDATE jobs SET state='queued',detail=?,ticket=(SELECT max(ticket)+1 FROM jobs)
                      WHERE key=?""", (f'自动续投 · 第 {step+1} 轮 · {delay} 秒后重试 · {exc}'[:500],key))
    db.commit()
    return outcome
