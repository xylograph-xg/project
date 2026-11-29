"""Original PDF acquisition, identity checks and literature discovery."""
from __future__ import annotations
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import difflib
from datetime import datetime
from zoneinfo import ZoneInfo
from .paths import WorkspacePath as Path

from .catalog import ROOT, doi, now, title_key
from fetch.api import network__DeferredRequest as DeferredRequest


class StorageUnavailable(RuntimeError):
    pass


# Local TUN proxies (Clash/Surge/mihomo) answer DNS with addresses from the
# IANA benchmarking range 198.18.0.0/15. Those addresses are not routed to the
# public Internet; the local proxy terminates the connection and TLS still
# verifies the requested hostname. They are therefore a proxy transport, not a
# private destination. Literal addresses remain rejected so a URL cannot use
# the fake-IP range to bypass the private-network guard.
PROXY_FAKE_IP_NET=ipaddress.ip_network('198.18.0.0/15')


def _is_ip_literal(host):
    try:ipaddress.ip_address(host)
    except ValueError:return False
    return True


def is_public_address(host,address):
    """Accept public unicast and DNS-resolved local-proxy fake addresses only."""
    ip=ipaddress.ip_address(address)
    if ip.is_global:return True
    return bool(ip in PROXY_FAKE_IP_NET and not _is_ip_literal(host))


def archive_root(config):
    volume=Path(config['archive_volume'])
    target=Path(config['archive_root'])
    if not target.is_relative_to(volume):
        raise ValueError('归档目录必须位于配置的外置盘内')
    if not volume.is_dir() or (config.get('require_mounted_volume',True) and not volume.is_mount()):
        raise StorageUnavailable('外置 SSD 未挂载；不回退到 Studio')
    info=os.statvfs(volume)
    if info.f_bavail*info.f_frsize<config.get("storage_min_free_bytes",256*1024*1024):raise StorageUnavailable("SSD剩余空间不足；等待存储恢复")
    target.mkdir(parents=True,exist_ok=True)
    return target


def maybe_daily(catalog,config,at=None):
    if not config.get('automatic_schedule_enabled'):return None
    if config.get('fetch_pipeline',{}).get('enabled'):
        from fetch.api import fetching__schedule_discovery as schedule_discovery
        return schedule_discovery(catalog,config)
    schedule=config.get('daily_schedule',{})
    at=at or datetime.now(ZoneInfo(schedule.get('timezone','Asia/Shanghai')))
    if schedule.get('mode')=='on_completion':
        with catalog.connect() as db:
            if db.execute("SELECT 1 FROM jobs WHERE kind IN ('discover','acquire','import') AND state IN ('queued','running','waiting_storage') LIMIT 1").fetchone():return None
            latest=db.execute("SELECT state,updated FROM jobs WHERE kind='discover' ORDER BY created DESC LIMIT 1").fetchone()
            result=db.execute('SELECT result FROM runs ORDER BY created DESC LIMIT 1').fetchone()
        productive=latest and latest['state']=='done' and result and bool(json.loads(result[0]).get('selected'))
        if latest and not productive:
            elapsed=(at-datetime.fromisoformat(latest['updated'])).total_seconds()
            if elapsed<schedule.get('idle_backoff_minutes',30)*60:return None
        archive_root(config)
        return {'job_id':catalog.enqueue('discover',payload={'trigger':'previous_queue_completed'})}
    if schedule.get('interval_minutes'):
        with catalog.connect() as db:
            if db.execute("SELECT 1 FROM jobs WHERE kind IN ('discover','acquire','acquire_fallback','import') AND state IN ('queued','running') LIMIT 1").fetchone():return None
        slot=int(at.timestamp())//(schedule['interval_minutes']*60)
        archive_root(config)
        return catalog.enqueue_daily('continuous:'+str(slot))
    if (at.hour,at.minute)<(schedule.get('hour',9),schedule.get('minute',0)):return None
    archive_root(config)
    return catalog.enqueue_daily(at.date().isoformat())


def atomic_json(path,data,*,durable=True):
    from read.api import atomic_io__atomic_json as write
    return write(path,data,durable)


def validate_pdf(path):
    import pymupdf
    with Path(path).open('rb') as f:
        if b'%PDF-' not in f.read(1024):
            raise ValueError('下载内容不是 PDF，可能是登录页或网页')
    try:
        with pymupdf.open(path) as doc:
            if doc.needs_pass or not len(doc):
                raise ValueError('PDF 加密或无页面')
            first='\n'.join(doc[i].get_text() for i in range(min(2,len(doc))))
            if not first.strip():
                raise ValueError('扫描 PDF 需要 OCR，本轮不自动生成卡片')
    except pymupdf.FileDataError as exc:
        raise ValueError('PDF 损坏或无法解析，请重新下载后导入') from exc
    return first


def pdf_dois(path, text):
    pattern = r'10\.\d{4,9}/[^\s<>"\[\]]+'
    found = {doi(x.rstrip('.,;)')) for x in re.findall(pattern,text)}
    wrapped = [(doi(m[1]), doi(m[1]+m[2].rstrip('.,;)')))
               for m in re.finditer(r'(' + pattern + r')\r?\n[ \t]*([a-zA-Z0-9][a-zA-Z0-9._;()/:-]*)', text)
               if m[1].endswith('-')]
    if wrapped:
        import pymupdf
        with pymupdf.open(path) as doc:
            linked = {doi(link['uri']) for link in doc[0].get_links()
                      if link.get('uri','').startswith(('https://doi.org/','http://doi.org/'))}
        for fragment, full in wrapped:
            found.discard(fragment)
            if full in linked:
                found.add(full)
    return found


def verify_identity(path,metadata,manual=False):
    text=validate_pdf(path)
    if manual:
        return text
    wanted=doi(metadata.get('doi'))
    found=pdf_dois(path,text) if wanted else set()
    # Some metadata sources serialize formula typography as spaced HTML
    # fragments (e.g. <i>S</i> <sub>1</sub>). Match their printed tokens.
    metadata_title = re.sub(r'\s*<(sub|sup)>\s*([0-9]+)\s*</\1>',r'\2',metadata['title'],flags=re.I)
    metadata_title = re.sub(r'</?(?:i|b|em|strong|sub|sup)>','',metadata_title,flags=re.I)
    target=title_key(metadata_title)
    lines=[title_key(re.split(r'\bDOI\s*:',x,flags=re.I)[0]) for x in text.splitlines()[:45] if x.strip()]
    match=False
    for start in range(len(lines)):
        for width in range(1,6):
            candidate=' '.join(lines[start:start+width])
            if difflib.SequenceMatcher(None,target,candidate).ratio()>=0.92:
                match=True;break
        if match:break
    # A DOI cited in body text or a collection of common title words is not identity.
    if not match:
        raise ValueError('PDF 与目标题名/DOI 未匹配，请人工核对后导入')
    if len(target.split())<5 and wanted and wanted not in found:
        raise ValueError('短题名缺少匹配 DOI，需人工核对')
    return text


def store_asset(source,config):
    root=archive_root(config)
    h=hashlib.sha256()
    with Path(source).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
    digest=h.hexdigest();target=root/'assets'/digest/'source.pdf'
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest()!=digest:
            raise ValueError('已有资产校验失败，停止覆盖')
    else:
        fd,name=tempfile.mkstemp(prefix='asset-',suffix='.part',dir=target.parent)
        os.close(fd);temp=Path(name)
        try:
            shutil.copyfile(source,temp)
            if hashlib.sha256(temp.read_bytes()).hexdigest()!=digest:
                raise ValueError('复制校验失败')
            os.replace(temp,target)
        finally:
            temp.unlink(missing_ok=True)
    return str(target),digest


def public_url(url):
    p=urllib.parse.urlsplit(url)
    if p.scheme not in {'https','http'} or not p.hostname or p.username or p.password:
        raise ValueError('只接受公开 HTTP(S) 地址')
    for result in socket.getaddrinfo(p.hostname,p.port or (443 if p.scheme=='https' else 80),type=socket.SOCK_STREAM):
        if not is_public_address(p.hostname,result[4][0]):
            raise ValueError('下载地址指向本机或内网，已拒绝')
    return url


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        public_url(newurl)
        from fetch.api import net_limits__pace_arxiv as pace_arxiv
        pace_arxiv(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def download(url,path,max_bytes=60*1024*1024):
    from fetch.api import net_limits__pdf_connection as pdf_connection
    with pdf_connection(url):return _download(url,path,max_bytes)


def _download(url,path,max_bytes=60*1024*1024):
    public_url(url)
    from fetch.api import network__ready as ready, network__failed as failed, network__succeeded as succeeded
    host=urllib.parse.urlsplit(url).hostname
    provider='arxiv-pdf' if host in {'arxiv.org','export.arxiv.org'} else 'pdf:'+host
    ready(provider)
    request_started=time.time()
    from fetch.api import net_limits__pace_arxiv as pace_arxiv
    pace_arxiv(url)
    from fetch.api import public_http__opener as public_opener
    opener=public_opener(CheckedRedirect())
    req=urllib.request.Request(url,headers={'User-Agent':'PaperLibrary/0.3 (personal literature research)','Accept':'application/pdf, application/octet-stream, application/x-tar, */*;q=0.5'})
    started=time.monotonic()
    from fetch.api import acquisition_budget__remaining as remaining
    try:response=opener.open(req,timeout=min(float(os.environ.get('PAPER_PDF_SOCKET_TIMEOUT','15')),remaining(12)))
    except urllib.error.HTTPError as exc:
        if exc.code in (401,403):failed(provider,exc.code,exc.headers)
        if exc.code in (429,500,502,503,504):
            retry_at=failed(provider,exc.code,exc.headers)
            raise DeferredRequest(provider,retry_at,exc.code,request_started=True,reason='http') from None
        raise
    with response as resp,Path(path).open('wb') as out:
        if 'text/html' in resp.headers.get('Content-Type','').lower():
            raise ValueError('下载返回 HTML 网页，未取得 PDF')
        if int(resp.headers.get('Content-Length','0'))>max_bytes:
            raise ValueError('PDF 超过 60MB 限制')
        size=0
        while True:
            remaining(12)
            block=resp.read1(128*1024) if hasattr(resp,'read1') else resp.read(128*1024)
            if not block:
                break
            size+=len(block)
            if size>max_bytes or time.monotonic()-started>120:
                raise ValueError('下载超过体积或总时限')
            out.write(block)
        # A finished transport clears old host failures, but never a newer
        # concurrent cooldown. PDF identity/version checks still follow.
        succeeded(provider,started=request_started)
        return resp.geturl()


def acquisition(catalog,config,pid,source=None,manual=False,stage='all'):
    archive_root(config) # Check mount before network or copying.
    paper=catalog.get(pid)
    version=paper['metadata'].get('arxiv_version_id') or (paper['metadata'].get('doi') if paper['metadata'].get('publication_kind')=='preprint' else None)
    old_version=paper['metadata'].get('asset_preprint_version')
    refresh=bool(version and old_version and version!=old_version and not paper['card_path'])
    if paper['asset_path'] and Path(paper['asset_path']).is_file() and not source and not refresh:
        return
    def remember_version():
        if version:
            catalog.upsert({'title':paper['title'],'doi':paper['metadata'].get('doi'),'asset_preprint_version':downloaded_version or '版本未核验','asset_target_version':version,'version_review_required':not bool(downloaded_version),'asset_version_basis':version_basis})
    downloaded_version=None
    version_basis='unverified'
    def checked_version(path,final_url=None):
        nonlocal version_basis
        body=validate_pdf(path)
        if paper['metadata'].get('arxiv_id'):
            actual=re.search(re.escape(paper['metadata']['arxiv_id'])+r'v\d+',body,re.I)
            if actual and actual[0].lower()!=str(version).lower():raise ValueError('arXiv PDF 的正文版本与目标版本不一致')
            if version and version.lower() in body.lower():
                version_basis='pdf_version_marker';return version
            final=urllib.parse.urlsplit(final_url or '')
            if version and final.hostname in {'arxiv.org','export.arxiv.org'} and final.path.removesuffix('.pdf')=='/pdf/'+version:
                version_basis='versioned_arxiv_url_and_verified_identity';return version
            # Keep a verified identity PDF available without asserting its version.
            return None
        return version if version and version.lower() in body.lower() else None
    if source:
        verify_identity(source,paper['metadata'],manual)
        downloaded_version=checked_version(source) if version else None
        path,digest=store_asset(source,config)
        catalog.update(pid,asset_path=path,asset_hash=digest,acquisition='available')
        if manual:catalog.upsert({'title':paper['title'],'doi':paper['metadata'].get('doi'),'identity_review_required':False})
        remember_version()
        catalog.event(pid,'import',{'path':path,'sha256':digest,'human_bound':manual})
        return
    urls=list(paper['metadata'].get('pdf_urls',[]))
    legacy_url=paper['metadata'].get('open_access_pdf')
    if isinstance(legacy_url,str) and legacy_url:
        urls.append(legacy_url)
    urls=list(dict.fromkeys(urls))
    if paper['metadata'].get('arxiv_id') and version:
        if not re.search(r'v\d+$',version):
            raise ValueError('arXiv 元数据缺少明确版本，等待重新检索后获取')
        urls=['https://arxiv.org/pdf/'+version]
    failures=[]
    from fetch.api import fetch_policy__select_urls as select_urls, fetch_policy__record_url as record_url
    for url in (select_urls(catalog,pid,urls,config.get('fetch_pipeline',{}).get('direct_url_limit',2),config.get('fetch_pipeline',{}).get('url_retry_limit',3)) if stage!='fallback' else []):
        with tempfile.TemporaryDirectory(prefix='paper-download-') as folder:
            temp=Path(folder)/'source.pdf'
            try:
                final=download(url,temp)
                verify_identity(temp,paper['metadata'])
                downloaded_version=checked_version(temp,final) if version else None
                path,digest=store_asset(temp,config)
                catalog.update(pid,asset_path=path,asset_hash=digest,acquisition='available')
                remember_version()
                catalog.event(pid,'download',{'url':url,'final_url':final,'sha256':digest})
                return
            except urllib.error.HTTPError as exc:
                record_url(catalog,pid,url,exc,code=exc.code)
                failures.append({'url':url,'error':f'HTTP {exc.code}','code':exc.code,'kind':'access_check' if exc.code in (401,403) else 'http_error'})
            except (OSError,ValueError) as exc:
                if isinstance(exc,OSError) and exc.errno in (5,6,19,28,30):raise StorageUnavailable('SSD 无法写入：'+str(exc)) from exc
                category=record_url(catalog,pid,url,exc)
                failures.append({'url':url,'error':str(exc),'kind':category})
            except DeferredRequest as exc:
                kind='resource_wait' if not exc.request_started and exc.reason in ('pacing','host_busy') else 'deferred'
                record_url(catalog,pid,url,exc,kind=kind,code=exc.code,retry_at=exc.retry_at,request_started=exc.request_started)
                failures.append({'url':url,'error':str(exc),'kind':kind,'retry_at':exc.retry_at,'code':exc.code,
                                 'request_started':exc.request_started,'wait_reason':exc.reason})
    status='needs_access_check' if any(f['kind']=='access_check' for f in failures) else 'needs_manual_download'
    retrieval=config.get('pdf_retrieval',{})
    if stage!='fast' and retrieval.get('enabled') and retrieval.get('osti_enabled',False):
        with tempfile.TemporaryDirectory(prefix='paper-osti-') as folder:
            try:
                from fetch.api import osti_retrieval__fetch as fetch_osti, osti_retrieval__bind as bind_osti, osti_retrieval__BindingConflict as BindingConflict
                output=fetch_osti(paper,Path(config['catalog_path']).parent,Path(folder)/'source.pdf')
                if output:
                    bind_osti(catalog,config,paper,output)
                    return
                # A miss may involve an HTTP lookup or an OSTI cache hit. Its
                # request count is unknown; do not infer an all-source no-send.
                failures.append({'url':'osti:doi','kind':'not_found','aggregate':True,
                                 'error':'OSTI未返回可绑定原文；此路径请求计数未观测'})
            except BindingConflict:
                raise
            except (OSError,ValueError,DeferredRequest) as exc:
                if isinstance(exc,OSError) and exc.errno in (5,6,19,28,30):raise StorageUnavailable('SSD 无法写入：'+str(exc)) from exc
                failures.append({'url':'osti:doi','error':str(exc),'kind':'deferred' if isinstance(exc,DeferredRequest) else 'retrieval_error',
                    **({'retry_at':exc.retry_at,'code':exc.code,'request_started':exc.request_started,'wait_reason':exc.reason} if isinstance(exc,DeferredRequest) else {})})
    if stage!='fast' and retrieval.get('enabled') and doi(paper['metadata'].get('doi')):
        with tempfile.TemporaryDirectory(prefix='paper-fetchpdf-') as folder:
            temp=Path(folder)/'source.pdf'
            log=Path(config['catalog_path']).parent/'logs'/f'fetchpdf-{pid}.log'
            log.parent.mkdir(parents=True,exist_ok=True)
            email=os.environ.get(retrieval.get('email_env','UNPAYWALL_EMAIL')) or retrieval.get('contact_email')
            payload={'doi':doi(paper['metadata']['doi']),'save_path':str(temp),'email':email}
            env=os.environ.copy();env['PYTHONPATH']=str(ROOT)
            try:
                from fetch.api import acquisition_budget__remaining as remaining
                with log.open('a') as stderr:
                    from .process_runner import run as child_run
                    result=child_run([retrieval['python'],'-m','fetch.fetchpdf_bridge'],
                        input=json.dumps(payload),text=True,cwd=folder,env=env,
                        stdout=subprocess.PIPE,stderr=stderr,timeout=min(retrieval.get('timeout_seconds',180),remaining(12)))
                if result.returncode:
                    raise ValueError('多来源获取失败；详情见获取日志')
                output=json.loads(result.stdout)
                if type(output.get('requests_started')) is int and type(output.get('cache_hits')) is int:
                    catalog.event(pid,'fetch_transport_observation',{'scope':'fetchpdf','requests_started':output['requests_started'],
                                  'metadata_cache_hits':output['cache_hits'],'source':output.get('source')})
                if output.get('path'):
                    resolved=Path(output['path']).resolve()
                    if not resolved.is_relative_to(Path(folder).resolve()):
                        raise ValueError('获取器返回了临时目录之外的文件')
                    verify_identity(resolved,paper['metadata'])
                    downloaded_version=checked_version(resolved) if version else None
                    path,digest=store_asset(resolved,config)
                    catalog.update(pid,asset_path=path,asset_hash=digest,acquisition='available')
                    remember_version()
                    catalog.event(pid,'download',{'provider':'fetchpdf','source':output['source'],'sha256':digest,'log':str(log),'unpaywall_enabled':bool(email)})
                    return
                failures.extend(output.get('attempts') or [])
                failures.append({'url':'fetchpdf:multi-source','error':'公开多来源未取得可验证 PDF'+('；Unpaywall 缺邮箱未启用' if not email else ''),'kind':'not_found','log':str(log),
                                 'aggregate':True,**({'request_started':output['requests_started']>0} if 'requests_started' in output else {})})
            except subprocess.TimeoutExpired:
                failures.append({'url':'fetchpdf:multi-source','error':'多来源查找超过时限，可重试；不等于需要认证','kind':'timeout','log':str(log)})
            except (OSError,ValueError,KeyError) as exc:
                if isinstance(exc,OSError) and exc.errno in (5,6,19,28,30):raise StorageUnavailable('SSD 无法写入：'+str(exc)) from exc
                failures.append({'url':'fetchpdf:multi-source','error':str(exc),'kind':'retrieval_error','log':str(log)})
    if not failures:
        failures.append({'url':'direct:metadata','error':'书目无可用 PDF 直链；未执行下载','kind':'not_found'})
    catalog.update(pid,acquisition=status)
    reason='已尝试公开直链及多来源全文获取，暂未取得可验证 PDF；查看错误或超时详情，不能据此判定必须认证' if retrieval.get('enabled') else ('书目接口未提供公开 PDF 直链；尚未判定是否需要学生认证' if not urls else '已发现 PDF 直链，但下载或身份校验失败；错误详情见下方，不等于论文需要付费')
    catalog.event(pid,'acquisition_fast_pending' if stage=='fast' else 'acquisition_pending',{'attempts':failures,'reason':reason,'landing_url':paper['metadata'].get('url','')})
    if refresh and paper['asset_path'] and Path(paper['asset_path']).is_file():
        catalog.update(pid,acquisition='available')
        catalog.event(pid,'preprint_version_pending',{'available_version':old_version,'latest_version':version,'attempts':failures})


def bridge(module,payload,log=None,timeout=600):
    path=Path(log) if log else None
    if path:path.parent.mkdir(parents=True,exist_ok=True)
    def log_tail():
        with path.open('rb') as stream:
            stream.seek(max(0,path.stat().st_size-4000))
            return stream.read().decode('utf-8',errors='replace')
    try:
        from contextlib import nullcontext
        with (path.open('a',encoding='utf-8') if path else nullcontext()) as stderr_log:
            from .process_runner import run as child_run
            result=child_run([sys.executable,'-m',module],input=json.dumps(payload,ensure_ascii=False),
                text=True,cwd=ROOT,stdout=subprocess.PIPE,stderr=stderr_log if path else subprocess.PIPE,timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        if path:
            captured=exc.stderr or b''
            if captured and not path.stat().st_size:
                path.write_text(captured.decode('utf-8',errors='replace') if isinstance(captured,bytes) else captured,encoding='utf-8')
            stdout=exc.stdout or b''
            path.with_suffix(path.suffix+'.stdout').write_text(stdout.decode('utf-8',errors='replace') if isinstance(stdout,bytes) else stdout,encoding='utf-8')
        raise
    if result.returncode:
        raise RuntimeError((log_tail() if path else result.stderr)[-2000:] or f'{module} 失败')
    return json.loads(result.stdout)


def init_seeds(catalog,config):
    records=json.loads((ROOT/'data/seed_intake/seeds.json').read_text())
    for r in records:
        with catalog.connect() as db:
            previous=db.execute("SELECT p.metadata FROM papers p JOIN identifiers i ON i.paper_id=p.id WHERE i.kind='doi' AND i.value=?",(doi(r.get('doi')),)).fetchone()
        disabled=bool(previous and json.loads(previous[0]).get('user_seed_disabled'))
        if disabled:r={**r,'selected_as_seed':False}
        pid=catalog.upsert(r,reason='用户指定种子',seed=not disabled)
        if r.get('fulltext_available_locally') and not catalog.get(pid)['asset_path']:
            catalog.enqueue('import',pid,{'source':r['input_path'],'manual':False})
    return records


def discover(catalog,config,seed_id=None):
    if config.get('fetch_pipeline',{}).get('enabled'):
        from fetch.api import fetching__discover_and_queue as discover_and_queue
        return discover_and_queue(catalog,config,seed_id)
    seeds=[p['metadata'] for p in catalog.list() if (p['seed'] and not p['metadata'].get('is_correction')) or p['id']==seed_id]
    if seed_id:seeds=[catalog.get(seed_id)['metadata']]
    queries=config.get('topic_queries',['OLED triplet exciton confinement','triplet pair spin coherence singlet fission'])
    if seed_id:queries=[' '.join(seeds[0]['title'].split()[:8])]
    archive=archive_root(config)
    run_id=now().replace(':','-');chosen=[];attempted=[];warnings=[]
    pending=catalog.pending_discovery()
    output={'pool':[],'resolved':[],'warnings':[],'channels':{},'raw':[]}
    if seed_id or len(pending)<config.get('pdf_attempt_limit',20):
        positions=catalog.cursors()
        output=bridge('fetch.discovery_bridge',{'seeds':seeds,'queries':queries,'positions':positions,'preprints':{**config.get('preprint_channels',{}),'positions':positions}},log=catalog.path.parent/'logs'/f'discover-{run_id}.log',timeout=900)
        atomic_json(archive/'raw'/f'{run_id}.json',output)
        catalog.retain_discovery(output.get('pool') or [],output.get('positions') or {})
        catalog.event(None,'discovery_page_completed',{'positions':output.get('positions',{}),'raw_file':str(archive/'raw'/f'{run_id}.json')})
        warnings.extend(output.get('warnings') or [])
        selected_seed_dois={doi(p['metadata'].get('doi')) for p in catalog.list() if p['seed'] and not p['metadata'].get('is_correction')}
        for record in output.get('resolved') or []:
            try:
                is_seed=doi(record.get('doi')) in selected_seed_dois or bool(record.get('is_correction'))
                pid=catalog.upsert(record,reason='种子元数据补全' if not record.get('is_correction') else '种子关联勘误',seed=is_seed)
                previous=catalog.get(pid)
                if not previous['asset_path'] and acquisition_due(catalog,pid,config):catalog.enqueue('acquire',pid)
            except (ValueError,KeyError,TypeError) as exc:
                warnings.append('种子元数据异常：'+str(exc))
        pending=catalog.pending_discovery()
    seed_dois={doi(s.get('doi')) for s in seeds}
    tokens=set(re.findall(r'[a-z]{3,}', ' '.join(s['title'] for s in seeds).lower()))
    def rank(entry):
        _,p=entry
        try:return (bool(p.get('pdf_urls')),len(tokens & set(re.findall(r'[a-z]{3,}',(p['title']+' '+(p.get('abstract') or '')).lower()))),int(p.get('year') or 0))
        except (TypeError,ValueError):return (False,0,0)
    ranked=sorted(pending,key=rank,reverse=True)
    buckets={k:[entry for entry in ranked if k in (entry[1].get('channels') or ['journal'])] for k in ('journal','arxiv','chemrxiv')}
    ordered=[];seen=set()
    while any(buckets.values()):
        for bucket in buckets.values():
            while bucket:
                entry=bucket.pop(0)
                if entry[0] not in seen:ordered.append(entry);seen.add(entry[0]);break
    from fetch.api import preprints__relevant as relevant
    for key,p in ordered:
        try:
            if doi(p.get('doi')) in seed_dois or p['title'].lower().startswith(('erratum','correction','retraction')):
                catalog.pending_result(key);continue
            if not relevant(p['title']+' '+(p.get('abstract') or '')):
                catalog.pending_result(key,'excluded',error='缺少 OLED/有机激子领域上下文');continue
            pid=catalog.upsert(p)
            for reason in p.get('discovery_reasons') or []:catalog.upsert(p,reason)
            previous=catalog.get(pid)
            if previous['seed'] or previous['decision']!='unreviewed' or previous['card_path']:
                catalog.pending_result(key);continue
            version=previous['metadata'].get('arxiv_version_id') or (previous['metadata'].get('doi') if previous['metadata'].get('publication_kind')=='preprint' else None)
            have=previous['metadata'].get('asset_preprint_version')
            if previous['candidate_order'] is not None and previous['acquisition']=='available' and previous['asset_path'] and Path(previous['asset_path']).is_file() and (not version or version==have or (have=='版本未核验' and previous['metadata'].get('asset_target_version')==version)):
                catalog.pending_result(key);continue
            if not acquisition_due(catalog,pid,config):
                catalog.pending_result(key,'pending',retry_at=time.time()+config.get('pdf_retry_hours',24)*3600);continue
            attempted.append(pid)
            if config.get('pdf_only',False):
                acquisition(catalog,config,pid)
                acquired=catalog.get(pid)
                if acquired['acquisition']!='available' or not acquired['asset_path'] or not Path(acquired['asset_path']).is_file():
                    catalog.pending_result(key,'pending',retry_at=time.time()+config.get('pdf_retry_hours',24)*3600)
                    if len(attempted)>=config.get('pdf_attempt_limit',20):break
                    continue
            else:catalog.enqueue('acquire',pid)
            catalog.upsert(p,candidate=True)
            if previous['candidate_order'] is None:chosen.append(pid)
            catalog.pending_result(key)
        except StorageUnavailable:
            raise
        except Exception as exc:
            warnings.append(p.get('title','未知论文')+'：'+str(exc))
            catalog.pending_result(key,'quarantined',error=str(exc))
            catalog.event(None,'discovery_item_error',{'key':key,'error':str(exc)})
        if len(chosen)>=config['first_round']['candidate_limit_total'] or len(attempted)>=config.get('pdf_attempt_limit',20):break
    with catalog.connect() as db:
        db.execute('INSERT INTO runs VALUES(?,?,?)',(run_id,now(),json.dumps({'selected':chosen,'pdf_attempted':attempted,'pdf_only':config.get('pdf_only',False),'warnings':warnings,'channels':output.get('channels',{}),'pending_count':len(catalog.pending_discovery()),'raw_file':str(archive/'raw'/f'{run_id}.json') if output.get('raw') else None},ensure_ascii=False)))
    if warnings:catalog.event(None,'discovery_warnings',warnings)
    return chosen


def acquisition_due(catalog,pid,config):
    with catalog.connect() as db:
        last=db.execute("SELECT created FROM events WHERE paper_id=? AND kind IN ('acquisition_pending','preprint_version_pending') ORDER BY id DESC LIMIT 1",(pid,)).fetchone()
    return not last or (datetime.now(ZoneInfo('UTC'))-datetime.fromisoformat(last[0])).total_seconds()>=config.get('pdf_retry_hours',24)*3600


def maintain_jobs(catalog,config,kinds=None,audit_assets=True):
    """Bounded recovery; never erase failed evidence or bypass manual rejection."""
    if audit_assets:archive_root(config)
    with catalog.connect() as db:
        rows=[dict(r) for r in db.execute("SELECT * FROM jobs WHERE (kind IN ('acquire','import','acquire_fallback') AND state IN ('failed','partial','waiting_storage')) OR (kind='discover' AND (state='waiting_storage' OR (state='failed' AND error LIKE '上次进程中断%')))")]
    for job in rows:
        if kinds is not None and job['kind'] not in kinds:continue
        paper=catalog.get(job['paper_id']) if job['paper_id'] else None
        if paper and (paper['decision']=='reject' or paper['metadata'].get('identity_review_required') or paper['metadata'].get('out_of_scope')):continue
        if job['state'] in ('failed','partial'):
            if job['attempts']>=config.get('job_retry_limit',3):continue
            elapsed=(datetime.now(ZoneInfo('UTC'))-datetime.fromisoformat(job['updated'])).total_seconds()
            if elapsed<config.get('job_retry_delay_seconds',300)*max(1,job['attempts']):continue
        try:
            catalog.retry(job['id'])
        except ValueError:pass
    if not audit_assets:return
    for paper in catalog.list():
        if paper['asset_path']:
            audit_key='identity-v2:'+str(paper['asset_hash'])
            with catalog.connect() as db:
                audited=db.execute("SELECT 1 FROM events WHERE paper_id=? AND kind='asset_identity_audit' AND json_extract(payload,'$.key')=?",(paper['id'],audit_key)).fetchone()
            if not audited:
                issues=[];changes={}
                try:verify_identity(paper['asset_path'],paper['metadata'])
                except (ValueError,OSError) as exc:
                    issues.append(str(exc));changes['identity_review_required']=True
                version=paper['metadata'].get('arxiv_version_id')
                if version:
                    try:
                        body=validate_pdf(paper['asset_path']).lower()
                        if version.lower() not in body:
                            actual=re.search(re.escape(paper['metadata'].get('arxiv_id',''))+r'v\d+',body)
                            changes.update(asset_preprint_version=actual[0] if actual else '版本未核验',version_review_required=True)
                            issues.append('原文版本与检索版本未确认一致')
                    except (ValueError,OSError) as exc:issues.append(str(exc))
                from fetch.api import preprints__relevant as relevant
                from fetch.api import preprints__RELEVANCE_POLICY as RELEVANCE_POLICY
                classification=relevant(paper['title']+' '+(paper['metadata'].get('abstract') or ''))
                if not paper['metadata'].get('scope_manual_override') and paper['metadata'].get('scope_policy')!=RELEVANCE_POLICY:
                    changes.update(out_of_scope=not classification,scope_policy=RELEVANCE_POLICY,scope_classification_source='keyword_policy')
                if changes:catalog.upsert({'title':paper['title'],'doi':paper['metadata'].get('doi'),**changes})
                catalog.event(paper['id'],'asset_identity_audit',{'key':audit_key,'issues':issues,'files_preserved':True})
        if paper['candidate_order'] is not None and paper['decision']!='reject' and not paper['asset_path'] and acquisition_due(catalog,paper['id'],config):
            catalog.enqueue('acquire',paper['id'])
