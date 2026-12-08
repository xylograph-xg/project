"""Loopback-only reading editor. The LAN reader remains static and read-only."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from urllib.parse import parse_qs, urlsplit

from . import api, edition, materials
from .library import library_root, edited_markdown, render, with_summary

PORT = 8771
HOSTS = {f'{h}:{PORT}' for h in ('localhost','127.0.0.1')}
ORIGINS = {f'http://{h}:8770' for h in ('localhost','127.0.0.1')}


def original_path(relative):
    library = library_root()
    path = library/relative
    file = path.resolve()
    if (not file.is_relative_to(library) or path.is_symlink() or not file.is_file()
            or file.suffix.lower()!='.pdf' or any(s.startswith('.') or s in ('手选精读','补充材料')
                for s in file.relative_to(library).parts)
            or (file.parent!=library and file.name==file.parent.name+'1.pdf')):
        raise ValueError('原文已移动，请刷新列表')
    return file


def lookup(relative):
    library = library_root()
    file = original_path(relative)
    sha = materials.digest(file)
    with closing(sqlite3.connect(api.CATALOG.as_uri()+'?mode=ro',uri=True)) as db:
        paper = db.execute('SELECT paper_id FROM manual_seed_roots WHERE input_hash=?',(sha,)).fetchone()
    key = api.plan(paper[0])[0] if paper else sha
    folder = api.ROOT/key
    record = edition.state(folder)
    ready = (folder/'library-result').is_file()
    markdown = edited_markdown(folder,record,record.get('published_parts',0))
    if ready and markdown is None:
        markdown = (folder/'report.md').read_text()
    name=record.get('name',file.stem)
    summary = record.get('summary','')
    preview=with_summary(render(folder,name,markdown), summary) if ready else None
    if preview and record['notes']:
        preview=edition.annotated(preview,record['notes'])
    return dict(key=key,source=file.relative_to(library).as_posix(),name=name,summary=summary,preview=preview,revision=record['revision'],notes=record['notes'],
                markdown=markdown if ready else None)


def save(data):
    key = data['key']
    if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{64}',key):
        raise ValueError('文献编号无效')
    with api.database(api.ROOT) as db:
        job = db.execute('SELECT title,parts FROM jobs WHERE key=?',(key,)).fetchone()
    if not job:
        # Originals without a catalog identity can be renamed and annotated locally.
        # Intake adopts the same edition if the document is registered later.
        with edition.lock(api.ROOT/'intake.lock'):
            original = original_path(data['source'])
            if materials.digest(original)!=key:
                raise ValueError('原文已变化，请刷新列表')
            with closing(sqlite3.connect(api.CATALOG.as_uri()+'?mode=ro',uri=True)) as catalog:
                if catalog.execute('SELECT 1 FROM manual_seed_roots WHERE input_hash=?',(key,)).fetchone():
                    raise ValueError('原文已完成登记，请刷新列表')
            folder = api.ROOT/key
            if not folder.is_dir():
                with tempfile.TemporaryDirectory(dir=api.ROOT) as tmp:
                    stage = Path(tmp)/'draft'
                    stage.mkdir()
                    shutil.copyfile(original,stage/'source.pdf')
                    if materials.digest(stage/'source.pdf')!=key:
                        raise ValueError('保存期间原文发生变化')
                    materials.write(stage/'edition.json',json.dumps(dict(original=original.relative_to(library_root()).as_posix(),
                                    revision=0,notes=[]),ensure_ascii=False))
                    stage.rename(folder)
            return save_edition(folder,original.stem,[],data)
    return save_edition(api.ROOT/key,job['title'],json.loads(job['parts']),data)


def save_edition(folder,title,parts,data):
    current=edition.state(folder)
    published=current.get('published_parts',len(parts))
    parts=parts[:published]
    name = edition.valid_name(data['name'])
    changes = {'name':name} if name!=current.get('name') else {}
    if 'summary' in data:
        summary = data['summary']
        if not isinstance(summary,str):
            raise ValueError('小结须为文本')
        changes['summary'] = summary.strip()
    if 'markdown' in data:
        if not (folder/'library-result').is_file() or not isinstance(data['markdown'],str) or not data['markdown'].strip():
            raise ValueError('精读正文不能为空')
        changes['markdown'] = data['markdown']
        changes['edited_parts'] = len(parts)
    notes = data.get('notes',[])
    if not isinstance(notes,list) or not all(isinstance(n,dict) and all(isinstance(n.get(k),str) for k in ('quote','text'))
                   and n['text'].strip() for n in notes):
        raise ValueError('请填写批注内容')
    changes['notes'] = notes
    if type(data['revision']) is not int:
        raise ValueError('缺少当前版本')
    library = library_root()
    edition.publish(folder,title,parts,library,changes,data['revision'])
    saved = edition.state(folder)
    return dict(source=saved['original'],revision=saved['revision'])


class Editor(BaseHTTPRequestHandler):
    def handle_request(self):
        origin = self.headers.get('Origin')
        if self.headers.get('Host') not in HOSTS or origin not in ORIGINS:
            self.send_error(403)
            return
        url = urlsplit(self.path)
        if url.path!='/edition':
            self.send_error(404)
            return
        try:
            if self.command=='OPTIONS':
                data = {}
            elif self.command=='GET':
                data = lookup(parse_qs(url.query)['source'][0])
            else:
                size = int(self.headers.get('Content-Length','0'))
                if self.headers.get_content_type()!='application/json' or not 0<size<=4*1024*1024:
                    raise ValueError('保存请求格式或大小不正确')
                data = save(json.loads(self.rfile.read(size)))
            status = 200
        except (ValueError,KeyError,OSError,RuntimeError,sqlite3.Error) as exc:
            status,data = 409,dict(error=str(exc))
        except Exception as exc:
            status,data = 500,dict(error='本地发布未完成：'+str(exc))
        body = json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Access-Control-Allow-Origin',origin)
        self.send_header('Vary','Origin')
        self.send_header('Access-Control-Allow-Headers','Content-Type')
        self.send_header('Access-Control-Allow-Methods','GET, POST, OPTIONS')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_OPTIONS = do_GET = do_POST = handle_request

    def log_message(self, format, *args):
        pass


if __name__=='__main__':
    ThreadingHTTPServer(('127.0.0.1',PORT),Editor).serve_forever()
