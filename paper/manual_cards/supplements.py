"""Collect DOI-linked publisher supplements and keep receipts outside the library."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlencode, urljoin, urlparse, unquote
from urllib.request import urlopen
import zipfile

from bs4 import BeautifulSoup
from . import materials


def request_json(url):
    with urlopen(url,timeout=18) as response:
        return json.load(response)


def discover(doi):
    if not doi:
        return [], '未登记 DOI，检查原文内附录'
    if doi.startswith('10.1038/'):
        page = 'https://www.nature.com/articles/'+doi.split('/')[1]
        with urlopen(page,timeout=22) as response:
            soup = BeautifulSoup(response.read(),'html.parser')
        entries = {}
        for link in soup.select('a[href]'):
            href = urljoin(page,link['href'])
            title = link.get_text(' ',strip=True)
            if ('/MediaObjects/' in href and doi.lower() in unquote(href).lower()
                    and re.search(r'supplement|source data',title,re.I)):
                entries[href]=dict(url=href,name=Path(urlparse(href).path).name,source=page,label=title)
        return list(entries.values()),'出版社补充材料栏目'
    query='https://api.figshare.com/v2/articles?'+urlencode({'resource_doi':doi,'page_size':100})
    entries=[]
    for item in request_json(query):
        if str(item.get('resource_doi')).casefold()!=doi.casefold():
            continue
        record=request_json('https://api.figshare.com/v2/articles/'+str(item['id']))
        if str(record.get('resource_doi')).casefold()!=doi.casefold():
            continue
        for f in record['files']:
            entries.append(dict(url=f['download_url'],name=f['name'],md5=f.get('computed_md5'),
                                size=f['size'],source=record['url_public_html'],label=record.get('title','')))
    return entries,'Figshare 按主文 DOI 反查'


def collect(folder,library,doi):
    from .edition import lock,state
    receipt=folder/'supplements.json'
    try:
        entries,source=discover(doi)
    except Exception as exc:
        materials.write(receipt,json.dumps(dict(doi=doi,status='查询未完成',error=str(exc)),ensure_ascii=False))
        return
    downloaded=[]
    for entry in entries:
        row=dict(entry)
        try:
            name=Path(entry['name']).name
            cache=folder/'supplements'/name
            cache.parent.mkdir(exist_ok=True)
            if not cache.is_file():
                with tempfile.NamedTemporaryFile(dir=cache.parent) as tmp:
                    with urlopen(entry['url'],timeout=35) as response:
                        shutil.copyfileobj(response,tmp)
                    tmp.flush()
                    file=Path(tmp.name)
                    if entry.get('size') and file.stat().st_size!=entry['size']:
                        raise ValueError('文件长度不符')
                    if entry.get('md5'):
                        with file.open('rb') as stream:
                            if hashlib.file_digest(stream,'md5').hexdigest()!=entry['md5']:
                                raise ValueError('出版方校验和不符')
                    with file.open('rb') as stream:head=stream.read(256).lstrip()
                    if name.lower().endswith('.pdf') and not head.startswith(b'%PDF-'):
                        raise ValueError('响应并非 PDF')
                    if name.lower().endswith(('.docx','.xlsx','.zip')) and not zipfile.is_zipfile(file):
                        raise ValueError('响应并非声明的文档格式')
                    if head.lower().startswith((b'<html',b'<!doctype html')):
                        raise ValueError('下载返回网页')
                    os.link(file,cache)
            row.update(sha256=materials.digest(cache),bytes=cache.stat().st_size)
            with lock(folder.parent/'edition.lock'):
                target=(library/state(folder)['original']).parent/'补充材料'
                target.mkdir(exist_ok=True)
                dest=target/name
                if dest.exists() and materials.digest(dest)!=row['sha256']:
                    raise ValueError('库内已有不同版本的同名附件')
                if not dest.exists():
                    with tempfile.NamedTemporaryFile(dir=target) as t:
                        shutil.copyfile(cache,t.name)
                        os.link(t.name,dest)
            row['status']='已保存'
        except Exception as exc:
            row.update(status='待补取',error=str(exc))
        downloaded.append(row)
    materials.write(receipt,json.dumps(dict(doi=doi,source=source,files=downloaded,
                    status='有附件记录' if entries else '未查到独立附件'),ensure_ascii=False,indent=2))


def plan(folder,parts):
    """Freeze readable supplements once; data archives stay intact in the data package."""
    import subprocess
    from . import materials
    receipt=folder/'supplements.json'
    entries=json.loads(receipt.read_text()).get('files',[]) if receipt.is_file() else []
    planned=list(parts)
    names = {p.get('supplement') for p in parts}
    frozen_hashes = {e.get('sha256') for e in entries if e['name'] in names}
    for e in entries:
        if e.get('status')!='已保存' or e['sha256'] in frozen_hashes:
            continue
        raw=folder/'supplements'/e['name']
        if raw.suffix.lower() not in ('.pdf','.docx'):
            continue
        frozen_hashes.add(e['sha256'])
        target=folder/'si-parts'/e['sha256']
        target.mkdir(parents=True,exist_ok=True)
        cached=target/'parts.json'
        if cached.exists():
            planned.extend(json.loads(cached.read_text()))
            continue
        source=raw
        if raw.suffix.lower()=='.docx':
            office=shutil.which('soffice')
            if not office:
                raise ValueError('需要 LibreOffice 将补充文档保真转换为 PDF')
            subprocess.run([office,'--headless','--convert-to','pdf','--outdir',str(target),str(raw)],
                           check=True,capture_output=True,timeout=180)
            source=target/(raw.stem+'.pdf')
        frozen=materials.prepare(source,target,materials.digest(source))
        for part in frozen:
            part.update(supplement=raw.name,document=str((target/'source.pdf').relative_to(folder)),
                        file=str((target/part['file']).relative_to(folder)))
        materials.write(cached,json.dumps(frozen,ensure_ascii=False))
        planned.extend(frozen)
    return planned


def local_files(folder,library):
    from .edition import state
    original=state(folder).get('original')
    if not original:
        return []
    target=(library/original).parent/'补充材料'
    return sorted(p for p in target.glob('*') if not p.is_symlink() and p.is_file()
                  and not p.name.startswith('.') and p.suffix.lower() in ('.pdf','.docx','.xlsx','.csv','.zip')
                  and not p.name.lower().endswith('.docx.pdf'))


def has_new_files(folder,library):
    saved=folder/'supplements.json'
    listed={r['name'] for r in json.loads(saved.read_text()).get('files',[]) if r.get('status')=='已保存'} if saved.is_file() else set()
    return any(p.name not in listed for p in local_files(folder,library))


def prepare_job(paper):
    from . import api,edition
    key,old=api.plan(paper)
    folder=api.ROOT/key
    with edition.lock(folder/'prepare.lock'):
        return _prepare_job(key,old,folder,paper)


def _prepare_job(key,old,folder,paper):
    import sqlite3
    from . import api,edition,library
    root=library.library_root()
    with api.database(api.ROOT) as db:
        job=db.execute('SELECT state,title,step FROM jobs WHERE key=?',(key,)).fetchone()
    if job['state'] not in ('prepared','awaiting_si','done'):
        return key,old,job['step']
    if not edition.state(folder).get('original'):
        edition.publish(folder,job['title'],old,root)
    path=folder/'supplements.json'
    if not path.exists():
        with sqlite3.connect(api.CATALOG.as_uri()+'?mode=ro',uri=True) as catalog:
            doi=catalog.execute("SELECT json_extract(metadata,'$.doi') FROM papers WHERE id=?",(paper,)).fetchone()[0]
        collect(folder,root,doi)
    receipt=json.loads(path.read_text())
    rows=receipt.setdefault('files',[])
    for f in local_files(folder,root):
        if any(r.get('name')==f.name and r.get('status')=='已保存' for r in rows):
            continue
        cache=folder/'supplements'/f.name
        cache.parent.mkdir(exist_ok=True)
        if cache.exists() and materials.digest(cache)!=materials.digest(f):
            raise ValueError('同名附件的版本不同，请给新文件改名')
        if not cache.exists():
            with tempfile.NamedTemporaryFile(dir=cache.parent) as t:
                shutil.copyfile(f,t.name)
                os.link(t.name,cache)
        rows.append(dict(name=f.name,sha256=materials.digest(cache),bytes=cache.stat().st_size,
                         source='用户放入本篇补充材料目录',status='已保存'))
        receipt['status']='已收到手动补充材料'
    materials.write(path,json.dumps(receipt,ensure_ascii=False,indent=2))
    return key,plan(folder,old),min(job['step'],len(old))


def enqueue_plan(key,parts):
    from . import api
    with api.database(api.ROOT) as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT parts,step,state FROM jobs WHERE key=?',(key,)).fetchone()
        old=json.loads(row['parts'])
        if row['state'] not in ('prepared','awaiting_si','done') or (row['state']=='done' and old==parts):
            return False
        if parts[:len(old)]!=old:
            raise ValueError('任务材料已变化，请重新准备')
        if row['step']>len(old):
            # Retain the completed standalone summary before reusing its step for the new attachment.
            for prefix in ('receipt','result'):
                f=api.ROOT/key/f'{prefix}-{len(old)+1}.json'
                if f.is_file():
                    shutil.copyfile(f,f.with_name(f'{prefix}-summary-after-{len(old)}.json'))
        db.execute("""UPDATE jobs SET parts=?,step=?,state='queued',detail='',
                   ticket=(SELECT coalesce(max(ticket),0)+1 FROM jobs) WHERE key=?""",
                   (json.dumps(parts,ensure_ascii=False),min(row['step'],len(old)),key))
        return True
