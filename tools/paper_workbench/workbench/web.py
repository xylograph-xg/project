"""Authenticated workbench on loopback or through the configured tailnet proxy."""
from __future__ import annotations
import json
import re
import csv
import io
import hashlib
import mimetypes
import os
import secrets
import sqlite3
import subprocess
import sys
import traceback
import threading
import socket
import select
import time
import urllib.parse
import webbrowser
from http.cookies import SimpleCookie,CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from core.api import paths__WorkspacePath as Path

from core.api import catalog__Catalog as Catalog
from pathlib import Path as PackagePath
from reading.api import library_page__page as page
from reading.api import manual_literature__install as install_intake
from core.api import services__validate_pdf as validate_pdf


def csv_text(value):
    value=str(value)
    return "'"+value if value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')) else value


def original_path(catalog, paper):
    """Resolve the original; old catalogs may retain a verified copy beside the reading materials."""
    canonical = Path(paper['asset_path'] or '')
    if canonical.is_file():
        return canonical
    expected = paper.get('asset_hash')
    if not expected:
        return None
    candidates = []
    with catalog.connect() as db:
        candidates.extend(Path(row[0]) for row in db.execute(
            'SELECT source_path FROM manual_seed_roots WHERE paper_id=? AND input_hash=?',
            (paper['id'], expected)))
    if paper.get('card_path'):
        candidates.append(Path(paper['card_path']).parent / 'source.pdf')
    for path in candidates:
        if path.suffix.lower() == '.pdf' and path.is_file():
            with path.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() == expected:
                    return path
    return None


class WorkbenchHTTPServer(ThreadingHTTPServer):
    daemon_threads=True

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.request_slots=threading.BoundedSemaphore(16)
        self.handshake_slots=threading.BoundedSemaphore(64)

    def process_request(self,request,address):
        if not self.handshake_slots.acquire(blocking=False):
            self.shutdown_request(request);return
        try:threading.Thread(target=self._handshake,args=(request,address),daemon=True).start()
        except BaseException:self.handshake_slots.release();self.shutdown_request(request);raise

    def _handshake(self,request,address):
        try:
            deadline=time.monotonic()+2
            while time.monotonic()<deadline:
                if not select.select([request],[],[],max(0,deadline-time.monotonic()))[0]:break
                data=request.recv(16385,socket.MSG_PEEK)
                if not data:break
                if b'\r\n\r\n' in data and data.index(b'\r\n\r\n')+4<=16384:
                    self._dispatch(request,address);return
                if len(data)>16384:break
                time.sleep(.01)
            self.shutdown_request(request)
        except OSError:self.shutdown_request(request)
        finally:self.handshake_slots.release()

    def _dispatch(self,request,address):
        if not self.request_slots.acquire(blocking=False):
            body=json.dumps({'error':'工作台正忙，请稍后重试。'},ensure_ascii=False).encode()
            headers=('HTTP/1.0 503 Service Unavailable\r\nContent-Type: application/json; charset=utf-8\r\n'
                     f'Content-Length: {len(body)}\r\nRetry-After: 2\r\nCache-Control: no-store\r\n'
                     'X-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n').encode('ascii')
            try:request.sendall(headers+body)
            except OSError:pass
            finally:self.shutdown_request(request)
            return
        try:super().process_request(request,address)
        except Exception:self.request_slots.release();raise

    def process_request_thread(self,*args):
        try:super().process_request_thread(*args)
        finally:self.request_slots.release()


def serve(config,config_path,port,open_browser,*,background=False,access_token=None):
    url=f'http://127.0.0.1:{port}'
    from .workbench_service import announce, probe
    existing = probe(config,port)
    if existing:
        announce(existing,port,open_browser)
        return
    passwordless=config.get('workbench_passwordless') is True
    remote_url=None
    if config.get('tailscale_enabled'):
        from .tailscale_access import setup
        remote_url=setup(config,port)
    allowed_hosts={f'127.0.0.1:{port}',f'localhost:{port}'}
    allowed_origins={f'http://127.0.0.1:{port}',f'http://localhost:{port}'}
    if remote_url:
        allowed_hosts.add(urllib.parse.urlsplit(remote_url).netloc)
        allowed_origins.add(remote_url)
    token=access_token or secrets.token_urlsafe(32)
    access_suffix='/' if passwordless else '/#access='+token
    access_url=url+access_suffix
    catalog=Catalog(config['catalog_path'])

    try:
        server=create_http_server(config,catalog,port,token,allowed_hosts,allowed_origins)
    except OSError as exc:
        raise RuntimeError(f'端口 {port} 被其他服务占用；请使用 --port 指定其他端口。') from exc
    from core.api import services__atomic_json as atomic_json
    server.background=background
    atomic_json(Path(config['catalog_path']).parent/'workbench-access.json',{'pid':os.getpid(),'port':port,'token':token,'background':background,'remote_url':remote_url,'passwordless':passwordless})
    url=f'http://127.0.0.1:{port}'
    print('文献工作台：'+access_url+('；后台运行，可关闭启动器终端。' if background else '；关闭终端停止网页服务。'),flush=True)
    if remote_url:print('Tailscale 工作台访问链接：'+remote_url+access_suffix,flush=True)
    if open_browser:
        webbrowser.open(access_url)
    try:
        server.serve_forever()
    finally:
        server.server_close()


def create_http_server(config,catalog,port,token,allowed_hosts,allowed_origins):
    passwordless=config.get('workbench_passwordless') is True
    from reading.api import reading_library__install as install_reading
    install_reading(catalog)
    install_intake(catalog)
    passwordless_flag='true' if passwordless else 'false'

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup();self.connection.settimeout(30)

        def log_message(self,*args):
            pass

        def reply(self,status,data,content_type='application/json; charset=utf-8',headers=None):
            if not isinstance(data,bytes):
                data=json.dumps(data,ensure_ascii=False).encode()
            self.reply_headers(status,content_type,len(data),headers)
            self.wfile.write(data)

        def reply_headers(self,status,content_type,length,headers=None):
            self.send_response(status)
            self.send_header('Content-Type',content_type)
            self.send_header('Content-Length',str(length))
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Cache-Control','no-store')
            nonce=getattr(self,'csp_nonce','')
            self.send_header('Content-Security-Policy',f"default-src 'self'; script-src 'self' 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Referrer-Policy','no-referrer')
            for name,value in (headers or {}).items():self.send_header(name,value)
            self.end_headers()

        def reply_file(self,path):
            with path.open('rb') as stream:
                self.reply_headers(200,mimetypes.guess_type(path)[0] or 'application/octet-stream',os.fstat(stream.fileno()).st_size)
                try:
                    for block in iter(lambda:stream.read(256*1024),b''):self.wfile.write(block)
                except (BrokenPipeError,ConnectionResetError,TimeoutError):pass

        def valid_host(self):
            hosts = self.headers.get_all('Host', [])
            return len(hosts) == 1 and hosts[0] in allowed_hosts

        def trusted_network(self):
            # The HTTP listener is loopback-only. Tailscale Serve supplies the
            # identity header for signed-in tailnet users and strips client copies.
            if self.client_address[0]!='127.0.0.1' or len(self.headers.get_all('Host',[]))!=1:
                return False
            host=self.headers.get('Host')
            port=self.server.server_port
            if host in (f'127.0.0.1:{port}',f'localhost:{port}'):
                return True
            identity=self.headers.get_all('Tailscale-User-Login',[])
            return len(identity)==1 and bool(identity[0].strip())

        def page_html(self,body):
            return body.replace('__CSP_NONCE__',self.csp_nonce).replace('__PAPER_PASSWORDLESS__',passwordless_flag)

        def authenticated(self):
            if self.valid_token(self.headers.get('X-Paper-Token','')):return True
            try:
                cookies=SimpleCookie();cookies.load(self.headers.get('Cookie',''))
                cookie=cookies.get('PaperSession')
                return bool(cookie and self.valid_token(cookie.value))
            except (CookieError,TypeError):return False

        def valid_token(self,value):
            return bool(value and value.isascii() and secrets.compare_digest(value,token))

        def do_GET(self):
            if not self.valid_host():
                return self.reply(403,{'error':'无效 Host'})
            if passwordless and not self.trusted_network():
                return self.reply(403,{'error':'请通过本机或已登录的 Tailscale 设备访问工作台'})
            try:
                parsed=urllib.parse.urlsplit(self.path)
                if not passwordless and parsed.path not in ('/','/reader.js') and not self.authenticated():
                    return self.reply(403,{'error':'请使用启动器显示的访问链接或口令登录'})
                if parsed.path=='/':
                    self.csp_nonce=secrets.token_urlsafe(24)
                    body=self.page_html(PackagePath(__file__).with_name('workbench.html').read_text())
                    return self.reply(200,body.encode(),'text/html; charset=utf-8')
                if parsed.path=='/reader.js':
                    return self.reply_file(PackagePath(__file__).with_name('reader.js'))
                if parsed.path=='/api/workbench-health':
                    return self.reply(200,{'service':'paper-workbench','mode':'reading','pid':os.getpid(),'port':self.server.server_port,
                                          'background':bool(getattr(self.server,'background',False))})
                if parsed.path=='/api/state':
                    args=urllib.parse.parse_qs(parsed.query)
                    result=page(catalog,limit=int(args.get('limit',['100'])[0]),offset=int(args.get('offset',['0'])[0]),
                                query=args.get('q',[''])[0],tab=args.get('tab',['all'])[0],
                                channel=args.get('channel',[''])[0])
                    etag='"'+hashlib.sha256(json.dumps([result['revision'],parsed.query,result['papers']]).encode()).hexdigest()+'"'
                    if self.headers.get('If-None-Match')==etag:return self.reply(304,b'',headers={'ETag':etag})
                    return self.reply(200,result,headers={'ETag':etag})
                if parsed.path=='/api/reading':
                    from reading.api import reading_library__reading as reading
                    args=urllib.parse.parse_qs(parsed.query)
                    return self.reply(200,reading(catalog,args['id'][0]))
                if parsed.path=='/export/manual.csv':
                    output=io.StringIO();writer=csv.writer(output)
                    writer.writerow(['题名','年份','DOI','出版社链接','获取状态'])
                    for p in catalog.list():
                        if p['acquisition'].startswith('needs'):
                            m=p['metadata'];writer.writerow([csv_text(v) for v in [p['title'],m.get('year',''),m.get('doi',''),m.get('url','') or 'https://doi.org/'+m.get('doi',''),p['acquisition']]])
                    return self.reply(200,('\ufeff'+output.getvalue()).encode(),'text/csv; charset=utf-8')
                if parsed.path=='/asset':
                    q=urllib.parse.parse_qs(parsed.query);paper=catalog.get(q['id'][0]);rel=q.get('file',['source.pdf'])[0]
                    if rel!='source.pdf':
                        return self.reply(404,{'error':'原文不存在'})
                    path=original_path(catalog,paper)
                    if path is None:
                        return self.reply(404,{'error':'原文不可用，请检查归档存储'})
                    return self.reply_file(path)
                self.reply(404,{'error':'未找到'})
            except (ValueError,KeyError) as exc:
                self.reply(400,{'error':str(exc)})
            except (OSError,RuntimeError,sqlite3.Error,subprocess.SubprocessError) as exc:
                traceback.print_exc()
                self.reply(503,{'error':'服务暂不可用：'+str(exc)})
            except Exception:
                traceback.print_exc()
                self.reply(500,{'error':'请求处理失败，请查看服务日志'})

        def do_POST(self):
            if not self.valid_host():
                return self.reply(403,{'error':'请求校验失败'})
            origin=self.headers.get('Origin')
            if passwordless:
                if not self.trusted_network():
                    return self.reply(403,{'error':'请通过本机或已登录的 Tailscale 设备访问工作台'})
                if (origin not in allowed_origins or len(self.headers.get_all('Origin',[]))!=1
                        or urllib.parse.urlsplit(origin).netloc!=self.headers.get('Host')):
                    return self.reply(403,{'error':'无效来源'})
            elif not self.valid_token(self.headers.get('X-Paper-Token','')):
                return self.reply(403,{'error':'请求校验失败'})
            elif len(self.headers.get_all('Origin', [])) > 1 or (origin and origin not in allowed_origins):
                return self.reply(403,{'error':'无效来源'})
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=60*1024*1024:
                    raise ValueError('请求体大小不合法')
                parsed=urllib.parse.urlsplit(self.path)
                body=self.rfile.read(length)
                if len(body)!=length:raise ValueError('请求体未完整接收')
                if parsed.path in ('/api/import','/api/import-batch','/api/bind-upload','/api/import-selected'):
                    from .upload_storage import upload_lock
                    with upload_lock(catalog):
                        return self.handle_post(parsed,body)
                return self.handle_post(parsed,body)
            except (ValueError,KeyError) as exc:
                self.reply(400,{'error':str(exc)})
            except (OSError,RuntimeError,sqlite3.Error,subprocess.SubprocessError) as exc:
                traceback.print_exc()
                self.reply(503,{'error':'服务暂不可用：'+str(exc)})
            except Exception:
                traceback.print_exc()
                self.reply(500,{'error':'请求处理失败，请查看服务日志'})

        def handle_post(self,parsed,body):
            if parsed.path=='/api/session':
                if passwordless:
                    return self.reply(200,{'ok':True})
                return self.reply(200,{'ok':True},headers={'Set-Cookie':f'PaperSession={token}; Path=/; HttpOnly; SameSite=Strict'})
            if parsed.path=='/api/import-selected':
                from reading.api import manual_literature__import_selected_pdf as import_selected
                from .upload_storage import prepare, write_upload
                target = write_upload(prepare(catalog,config,len(body)),body)
                try:
                    item = import_selected(catalog,config,target)
                    return self.reply(200,{'id':item['paper_id'],'state':item['state'],'detail':item['error']})
                finally:
                    target.unlink(missing_ok=True)
            if parsed.path=='/api/import-batch':
                from reading.api import batch_import__match_pdf as match_pdf
                from .upload_storage import prepare
                folder=prepare(catalog,config,len(body))
                from .upload_storage import write_upload
                target=write_upload(folder,body);name=target.name
                try:
                    papers=catalog.list()
                    digest=hashlib.sha256(body).hexdigest()
                    duplicate=next((p for p in papers if p['asset_hash']==digest and p['asset_path'] and Path(p['asset_path']).is_file()),None)
                    if duplicate:
                        target.unlink(missing_ok=True)
                        return self.reply(200,{'matched':True,'title':duplicate['title'],'reason':'相同 PDF 已归档，无需重复导入','duplicate':True})
                    pid,reason=match_pdf(target,papers)
                except Exception:
                    target.unlink(missing_ok=True);raise
                if pid:
                    jid=catalog.enqueue('import',pid,{'source':str(target),'manual':False})
                    return self.reply(200,{'matched':True,'title':catalog.get(pid)['title'],'job_id':jid,'reason':reason})
                return self.reply(200,{'matched':False,'upload_id':name,'reason':reason})
            if parsed.path=='/api/import':
                pid=urllib.parse.parse_qs(parsed.query)['id'][0];catalog.get(pid)
                from .upload_storage import prepare
                folder=prepare(catalog,config,len(body))
                from .upload_storage import write_upload
                target=write_upload(folder,body)
                try:
                    validate_pdf(target)
                except Exception:
                    target.unlink(missing_ok=True);raise
                jid=catalog.enqueue('import',pid,{'source':str(target),'manual':True})
                return self.reply(200,{'job_id':jid})
            data=json.loads(body)
            if parsed.path=='/api/reveal-local':
                if not isinstance(data,dict) or set(data)!={'id'} or not isinstance(data['id'],str):
                    raise ValueError('文献标识不正确')
                paper=catalog.get(data['id'])
                local_path=original_path(catalog,paper)
                if local_path is None:
                    return self.reply(404,{'error':'本机文件不存在'})
                if sys.platform!='darwin':
                    return self.reply(400,{'error':'此功能需要在Mac上运行工作台'})
                subprocess.run(['/usr/bin/open','-R',str(Path(local_path).resolve())],check=True,timeout=10)
                return self.reply(200,{'ok':True})
            if parsed.path=='/api/reading':
                from reading.api import reading_library__update as update, reading_library__ReadingConflict as ReadingConflict
                if not isinstance(data,dict) or not set(data)<={'id','is_read','note','note_version'}:raise ValueError('阅读记录字段不正确')
                try:result=update(catalog,data['id'],{k:v for k,v in data.items() if k!='id'})
                except ReadingConflict as exc:return self.reply(409,{'error':str(exc)})
                return self.reply(200,result)
            if parsed.path=='/api/bind-upload':
                name=data['upload_id']
                if not isinstance(name,str) or not re.fullmatch(r'[0-9a-f]{32}\.pdf',name):
                    raise ValueError('上传标识不合法')
                target=Path(config['catalog_path']).parent/'uploads'/name
                catalog.get(data['id']);validate_pdf(target)
                return self.reply(200,{'job_id':catalog.enqueue('import',data['id'],{'source':str(target),'manual':True})})
            self.reply(404,{'error':'未找到'})

    return WorkbenchHTTPServer(('127.0.0.1',port),Handler)
