"""Loopback-only reading editor. The LAN reader remains static and read-only."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit

from . import api, edition, materials
from .library import library_root, edited_markdown, render

PORT = 8771
HOSTS = {f'{h}:{PORT}' for h in ('localhost','127.0.0.1')}
ORIGINS = {f'http://{h}:8770' for h in ('localhost','127.0.0.1')}


def lookup(relative):
    library = library_root()
    file = (library/relative).resolve()
    if (not file.is_relative_to(library) or library/'手选精读' in file.parents
            or file.suffix.lower()!='.pdf' or not file.is_file()):
        raise ValueError('原文已移动，请刷新列表')
    sha = materials.digest(file)
    with sqlite3.connect(api.CATALOG.as_uri()+'?mode=ro',uri=True) as db:
        paper = db.execute('SELECT paper_id FROM manual_seed_roots WHERE input_hash=?',(sha,)).fetchone()
    if not paper:
        raise ValueError('原文尚未登记为手选，请先导入')
    key,_ = api.plan(paper[0])
    folder = api.ROOT/key
    record = edition.state(folder)
    ready = (folder/'library-result').is_file()
    markdown = edited_markdown(folder,record,record.get('published_parts',0))
    if ready and markdown is None:
        markdown = (folder/'report.md').read_text()
    name=record.get('name',file.stem)
    preview=render(folder,name,markdown) if ready else None
    if preview and record['notes']:
        preview=edition.annotated(preview,record['notes'])
    return dict(key=key,name=name,preview=preview,revision=record['revision'],notes=record['notes'],
                markdown=markdown if ready else None)


def save(data):
    key = data['key']
    if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{64}',key):
        raise ValueError('文献编号无效')
    with api.database(api.ROOT) as db:
        job = db.execute('SELECT title,parts FROM jobs WHERE key=?',(key,)).fetchone()
    if not job:
        raise ValueError('找不到此篇文献')
    folder = api.ROOT/key
    current=edition.state(folder)
    parts=json.loads(job['parts'])
    published=current.get('published_parts',len(parts))
    parts=parts[:published]
    changes = dict(name=edition.valid_name(data['name']))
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
    edition.publish(folder,job['title'],parts,library,changes,data['revision'])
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
