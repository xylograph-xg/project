"""Real PDFs, the launcher, authenticated HTTP, and a reopened SQLite catalog."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

import pymupdf
from core.api import catalog__Catalog as Catalog, catalog__ROOT as ROOT
from reading.api import manual_literature__run_once as scan
from workbench.web import create_http_server


def pdf_bytes(title, doi):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40,60), title, fontsize=18)
        page.insert_text((40,100), 'DOI: ' + doi)
        page.insert_text((40,140), 'Abstract: independent reading fixture.')
        doc.set_metadata({'title':title})
        return doc.tobytes()


class ManualIntake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.catalog = Catalog(self.root/'catalog.db')
        self.config = {
            'catalog_path':str(self.catalog.path),'archive_volume':str(self.root),
            'archive_root':str(self.root/'archive'),'require_mounted_volume':False,
            'first_round':{'candidate_limit_total':10},'tailscale_enabled':False,
            'manual_literature':{'enabled':True,'keep_seed_originals':True,
                'directory':str(self.root/'inbox'),'seed_directory':str(self.root/'seeds'),
                'storage_directory':str(self.root/'stored'),'seed_storage_directory':str(self.root/'seed-storage')},
        }
        self.path = self.root/'config.json'
        self.path.write_text(json.dumps(self.config))
        self.body = pdf_bytes('Synthetic original on stable reading records','10.1234/p7-fixture')

    def server(self):
        from contextlib import contextmanager
        @contextmanager
        def running():
            hosts=set();origins=set()
            with create_http_server(self.config,self.catalog,0,'test-token',hosts,origins) as server:
                host=f'127.0.0.1:{server.server_port}'; url='http://'+host
                hosts.add(host);origins.add(url)
                worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
                def request(path,body=None):
                    headers={'X-Paper-Token':'test-token','Origin':url}
                    if isinstance(body,dict):body=json.dumps(body).encode()
                    try:response=build_opener(ProxyHandler({})).open(Request(url+path,data=body,headers=headers),timeout=15)
                    except HTTPError as exc:response=exc
                    with response:
                        payload=response.read()
                        if response.headers.get_content_type()=='application/json':payload=json.loads(payload)
                        return response.status,payload
                try:yield request
                finally:server.shutdown();worker.join()
        return running()

    def test_upload_restart_legacy_marks_and_retired_routes(self):
        old=self.catalog.upsert({'title':'Existing manual root','doi':'10.1234/old'})
        with self.catalog.connect() as db:
            db.execute('INSERT INTO manual_seed_roots VALUES(?,?,?,?)',(old,'/old/root.pdf','old-hash',1))
            db.execute('CREATE TABLE IF NOT EXISTS paper_reading_state(paper_id TEXT PRIMARY KEY,'
                       'is_read INTEGER,read_at TEXT,note TEXT,note_version INTEGER,updated TEXT)')
            db.execute('INSERT INTO paper_reading_state VALUES(?,1,?,?,7,?)',(old,'old','原有备注','old'))
        with self.server() as request:
            status,item=request('/api/import-selected',self.body)
            self.assertEqual(status,200,item)
            pid=item['id']
            self.assertEqual(request('/api/import-selected',self.body)[1]['id'],pid)
            self.assertEqual(request('/api/reading',{'id':pid,'is_read':True,'note':'持久备注','note_version':0})[0],200)
            self.assertEqual(request('/api/import-selected',b'invalid')[0],400)
        self.catalog=Catalog(self.config['catalog_path'])
        with self.server() as request:
            status,rows=request('/api/state?tab=manual')
            self.assertEqual(status,200,rows)
            self.assertEqual({r['id'] for r in rows['papers']},{pid,old})
            self.assertTrue(all(r['manual_selected'] and r['is_read'] for r in rows['papers']))
            self.assertEqual(request('/api/reading?id='+old)[1]['note_version'],7)
            self.assertEqual(request('/api/reading?id='+pid)[1]['note'],'持久备注')
            self.assertEqual(request('/asset?id='+pid),(200,self.body))
            self.assertEqual(request('/api/reading',{'id':old,'note':'stale','note_version':0})[0],409)
            for path in ('/api/card','/literature','/vendor/runtime-status.json'):
                self.assertEqual(request(path)[0],404)
            for path in ('/api/card-review/control','/api/card-correction/control','/api/workflow/control',
                         '/api/literature-level1/control','/api/literature-level2/control','/api/model-schedule'):
                self.assertEqual(request(path,{})[0],404)
        with self.catalog.connect() as db:
            root=db.execute('SELECT * FROM manual_seed_roots WHERE paper_id=?',(pid,)).fetchone()
            self.assertEqual(root['input_hash'],hashlib.sha256(self.body).hexdigest())
            self.assertEqual(Path(root['source_path']).read_bytes(),self.body)
            self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0],0)

    def test_scan_launcher_and_index_keep_seed_and_ordinary_intake_separate(self):
        seeds=self.root/'seeds';seeds.mkdir()
        inbox=self.root/'inbox';inbox.mkdir()
        (seeds/'chosen.pdf').write_bytes(self.body)
        other=pdf_bytes('Second synthetic paper for ordinary intake','10.1234/ordinary')
        (inbox/'ordinary.pdf').write_bytes(other)
        result=subprocess.run([str(Path(ROOT)/'workbench/commands/启动文献工作台.command'),
                               '--config',str(self.path),'--scan'],env={**os.environ,'PAPER_PYTHON':sys.executable},
                              capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        report=json.loads(result.stdout)
        self.assertEqual([i['state'] for i in report['items']],['seed_stored','stored'])
        self.assertEqual((seeds/'chosen.pdf').read_bytes(),self.body)
        self.assertEqual((self.root/'stored/ordinary.pdf').read_bytes(),other)
        self.assertFalse((inbox/'ordinary.pdf').exists())
        from read.api import atomic_io__atomic_text as atomic_text
        with patch('read.api.atomic_io__atomic_text',wraps=atomic_text) as write:
            scan(self.catalog,self.config)
            index = (self.root/'library-reader/index.html').resolve()
            self.assertIn(index, [Path(call.args[0]).resolve() for call in write.call_args_list])
        self.assertIn('chosen.pdf',(self.root/'library-reader/index.html').read_text())
        receipt=json.loads((self.root/'manual-literature-status.json').read_text())
        self.assertEqual(receipt['lineage']['manual_seeds'],1)
        self.assertFalse((self.root/'workbench-access.json').exists())
        with self.catalog.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM papers').fetchone()[0],2)
            self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0],0)
